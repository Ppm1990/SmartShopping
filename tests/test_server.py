import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path

from smartshopping.database import Database
from smartshopping.server import SmartShoppingServer


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        database = Database(Path(self.temporary_directory.name) / "http.db")
        static_directory = Path(__file__).parents[1] / "smartshopping" / "static"
        self.server = SmartShoppingServer(("127.0.0.1", 0), database, static_directory)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.temporary_directory.cleanup()

    def request(self, method, path, body=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = {}
        encoded_body = None
        if body is not None:
            encoded_body = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        connection.request(method, path, body=encoded_body, headers=headers)
        response = connection.getresponse()
        content = response.read()
        response_headers = dict(response.getheaders())
        status = response.status
        connection.close()
        content_type = response_headers.get("Content-Type", "")
        payload = json.loads(content) if "application/json" in content_type else content
        return status, payload, response_headers

    def test_health_and_frontend_are_served_on_loopback(self):
        status, payload, _ = self.request("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(payload, {"status": "ok", "version": "0.3.2"})

        status, payload, headers = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"<title>SmartShopping</title>", payload)
        self.assertIn("Content-Security-Policy", headers)
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(headers["Cache-Control"], "no-store")

        status, _, headers = self.request("GET", "/static/app.js?v=0.3.2")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Cache-Control"], "no-store")

    def test_http_shopping_workflow(self):
        status, state, _ = self.request("GET", "/api/state")
        self.assertEqual(status, 200)
        list_id = state["selected_list_id"]
        store_id = state["selected_store_id"]

        status, item, _ = self.request(
            "POST",
            "/api/items",
            {"list_id": list_id, "name": "Kidn", "quantity": "2 Dosen"},
        )
        self.assertEqual(status, 201)

        status, run, _ = self.request(
            "POST", "/api/runs", {"list_id": list_id, "store_id": store_id}
        )
        self.assertEqual(status, 201)

        status, _, _ = self.request(
            "POST",
            f"/api/items/{item['id']}/checked",
            {"run_id": run["id"], "checked": True},
        )
        self.assertEqual(status, 200)

        _, active_state, _ = self.request("GET", "/api/state")
        self.assertTrue(active_state["items"][0]["checked"])
        self.assertIsNotNone(active_state["items"][0]["last_purchased_at"])
        self.assertEqual(active_state["active_run"]["id"], run["id"])

        status, _, _ = self.request("POST", f"/api/runs/{run['id']}/finish", {})
        self.assertEqual(status, 200)
        _, finished_state, _ = self.request("GET", "/api/state")
        self.assertEqual(finished_state["items"], [])
        self.assertIsNone(finished_state["active_run"])
        store = next(
            store
            for store in finished_state["lists"][0]["stores"]
            if store["id"] == store_id
        )
        self.assertEqual(store["learning_count"], 1)

    def test_invalid_request_returns_json_error(self):
        status, payload, _ = self.request("POST", "/api/items", {"list_id": "falsch"})
        self.assertEqual(status, 400)
        self.assertIn("error", payload)

        status, payload, _ = self.request("GET", "/api/does-not-exist")
        self.assertEqual(status, 404)
        self.assertIn("error", payload)


if __name__ == "__main__":
    unittest.main()
