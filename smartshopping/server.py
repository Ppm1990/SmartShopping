from __future__ import annotations

import json
import logging
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from . import __version__
from .database import ConflictError, Database, NotFoundError, ValidationError


STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/static/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/static/styles.css": ("styles.css", "text/css; charset=utf-8"),
}


class SmartShoppingServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self,
        address: tuple[str, int],
        database: Database,
        static_directory: Path,
    ):
        self.database = database
        self.static_directory = static_directory
        super().__init__(address, ApiHandler)


class ApiHandler(BaseHTTPRequestHandler):
    server: SmartShoppingServer
    server_version = f"SmartShopping/{__version__}"

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def do_DELETE(self) -> None:
        self._dispatch("DELETE")

    def _dispatch(self, method: str) -> None:
        try:
            self._route(method)
        except ValidationError as error:
            self._send_json({"error": str(error)}, 400)
        except ConflictError as error:
            self._send_json({"error": str(error)}, 409)
        except NotFoundError as error:
            self._send_json({"error": str(error)}, 404)
        except Exception:
            logging.exception("Unbehandelter Fehler bei %s %s", method, self.path)
            self._send_json({"error": "Interner Serverfehler."}, 500)

    def _route(self, method: str) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if method == "GET" and path == "/api/health":
            self._send_json({"status": "ok", "version": __version__})
            return
        if method == "GET" and path == "/api/state":
            query = parse_qs(parsed.query)
            list_id = self._optional_integer(query, "list_id")
            store_id = self._optional_integer(query, "store_id")
            self._send_json(self.server.database.get_state(list_id, store_id))
            return
        if method == "GET" and path in STATIC_FILES:
            self._serve_static(path)
            return
        if method == "GET" and path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return

        if method == "POST" and path == "/api/items":
            body = self._read_json()
            result = self.server.database.add_item(
                self._required_integer(body, "list_id"),
                body.get("name"),
                body.get("quantity", ""),
            )
            self._send_json(result, 201)
            return
        if method == "POST" and path == "/api/stores":
            body = self._read_json()
            result = self.server.database.add_store(
                self._required_integer(body, "list_id"), body.get("name")
            )
            self._send_json(result, 201)
            return
        if method == "POST" and path == "/api/runs":
            body = self._read_json()
            result = self.server.database.start_run(
                self._required_integer(body, "list_id"),
                self._required_integer(body, "store_id"),
            )
            self._send_json(result, 201)
            return

        match = re.fullmatch(r"/api/items/(\d+)/checked", path)
        if method == "POST" and match:
            body = self._read_json()
            self.server.database.set_checked(
                self._required_integer(body, "run_id"),
                int(match.group(1)),
                body.get("checked"),
            )
            self._send_json({"ok": True})
            return

        match = re.fullmatch(r"/api/runs/(\d+)/(finish|cancel)", path)
        if method == "POST" and match:
            run_id = int(match.group(1))
            if match.group(2) == "finish":
                self.server.database.finish_run(run_id)
            else:
                self.server.database.cancel_run(run_id)
            self._send_json({"ok": True})
            return

        match = re.fullmatch(r"/api/items/(\d+)", path)
        if method == "DELETE" and match:
            self.server.database.delete_item(int(match.group(1)))
            self._send_json({"ok": True})
            return

        match = re.fullmatch(r"/api/stores/(\d+)", path)
        if method == "DELETE" and match:
            self.server.database.delete_store(int(match.group(1)))
            self._send_json({"ok": True})
            return

        raise NotFoundError("Endpunkt nicht gefunden.")

    def _optional_integer(
        self, query: dict[str, list[str]], key: str
    ) -> int | None:
        values = query.get(key)
        if not values or not values[0]:
            return None
        try:
            return int(values[0])
        except ValueError as error:
            raise ValidationError(f"{key} muss eine ganze Zahl sein.") from error

    def _required_integer(self, body: dict[str, Any], key: str) -> int:
        value = body.get(key)
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValidationError(f"{key} muss eine ganze Zahl sein.")
        return value

    def _read_json(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as error:
            raise ValidationError("Ungültige Content-Length.") from error
        if length <= 0:
            return {}
        if length > 1_000_000:
            raise ValidationError("Die Anfrage ist zu groß.")
        try:
            body = json.loads(self.rfile.read(length))
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            raise ValidationError("Ungültiges JSON.") from error
        if not isinstance(body, dict):
            raise ValidationError("Ein JSON-Objekt wird erwartet.")
        return body

    def _serve_static(self, path: str) -> None:
        filename, content_type = STATIC_FILES[path]
        content = (self.server.static_directory / filename).read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self._send_security_headers()
        self.end_headers()
        self.wfile.write(content)

    def _send_json(self, payload: dict[str, Any], status: int = 200) -> None:
        content = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self._send_security_headers()
        self.end_headers()
        self.wfile.write(content)

    def _send_security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "connect-src 'self'; img-src 'self' data:; base-uri 'none'; "
            "form-action 'self'; frame-ancestors 'none'",
        )

    def log_message(self, message: str, *args: Any) -> None:
        logging.info("%s - %s", self.address_string(), message % args)


def main() -> None:
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(message)s",
    )
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8080"))
    database_path = os.getenv(
        "DATABASE_PATH", str(Path.cwd() / "data" / "smartshopping.db")
    )
    database = Database(database_path)
    static_directory = Path(__file__).resolve().parent / "static"
    server = SmartShoppingServer((host, port), database, static_directory)
    logging.info("SmartShopping läuft auf http://%s:%d", host, port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
