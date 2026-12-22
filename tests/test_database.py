import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from smartshopping.database import ConflictError, Database, ValidationError, normalize_name


class DatabaseTest(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temporary_directory.name) / "test.db"
        self.database = Database(self.database_path)

    def tearDown(self):
        self.temporary_directory.cleanup()

    def list_id(self, name="Supermarkt"):
        state = self.database.get_state()
        return next(item["id"] for item in state["lists"] if item["name"] == name)

    def store_id(self, list_name, store_name):
        state = self.database.get_state()
        list_data = next(item for item in state["lists"] if item["name"] == list_name)
        return next(item["id"] for item in list_data["stores"] if item["name"] == store_name)

    def add_items(self, names, list_id=None):
        list_id = list_id or self.list_id()
        state = self.database.get_state(list_id)
        active_names = {normalize_name(item["name"]) for item in state["items"]}
        for name in names:
            if normalize_name(name) not in active_names:
                self.database.add_item(list_id, name)
        return {item["name"]: item["id"] for item in self.database.get_state(list_id)["items"]}

    def check_in_order(self, run_id, item_ids, names):
        for name in names:
            self.database.set_checked(run_id, item_ids[name], True)

    def test_catalog_suggestions_and_normalized_items(self):
        list_id = self.list_id()
        initial = self.database.get_state(list_id)
        self.assertEqual(initial["items"], [])
        self.assertIn("Kidneybohnen", initial["suggestions"])

        added = self.database.add_item(list_id, "  Kidneybohnen  ", "2 Dosen")
        state = self.database.get_state(list_id)
        self.assertEqual(len(state["items"]), 1)
        self.assertEqual(state["items"][0]["name"], "Kidneybohnen")
        self.assertEqual(state["items"][0]["quantity"], "2 Dosen")
        self.assertNotIn("position", state["items"][0])

        with self.assertRaises(ConflictError):
            self.database.add_item(list_id, "kidneybohnen")

        self.database.delete_item(added["id"])
        self.database.add_item(list_id, "kidneybohnen", "1 Dose")
        state = self.database.get_state(list_id)
        self.assertEqual(len(state["items"]), 1)
        self.assertEqual(state["items"][0]["quantity"], "1 Dose")
        matching_suggestions = [
            name for name in state["suggestions"] if normalize_name(name) == "kidneybohnen"
        ]
        self.assertEqual(len(matching_suggestions), 1)

    def test_each_store_learns_its_own_shared_order(self):
        list_id = self.list_id()
        rewe = self.store_id("Supermarkt", "REWE Stadt A")
        aldi = self.store_id("Supermarkt", "ALDI Stadt B")
        names = ["Nüsse", "Müsli", "Kidneybohnen"]

        item_ids = self.add_items(names, list_id)
        rewe_run = self.database.start_run(list_id, rewe)["id"]
        self.check_in_order(rewe_run, item_ids, names)
        self.database.finish_run(rewe_run)

        item_ids = self.add_items(names, list_id)
        aldi_run = self.database.start_run(list_id, aldi)["id"]
        self.check_in_order(aldi_run, item_ids, ["Müsli", "Nüsse", "Kidneybohnen"])
        self.database.finish_run(aldi_run)

        self.add_items(names, list_id)
        rewe_state = self.database.get_state(list_id, rewe)
        aldi_state = self.database.get_state(list_id, aldi)
        self.assertEqual(
            [item["name"] for item in rewe_state["items"]],
            ["Nüsse", "Müsli", "Kidneybohnen"],
        )
        self.assertEqual(
            [item["name"] for item in aldi_state["items"]],
            ["Müsli", "Nüsse", "Kidneybohnen"],
        )
        self.assertTrue(all(item["learned"] for item in rewe_state["items"]))

        another_family_view = self.database.get_state(list_id, rewe)
        self.assertEqual(another_family_view, rewe_state)

    def test_new_items_follow_learned_items(self):
        list_id = self.list_id()
        store_id = self.store_id("Supermarkt", "REWE Stadt A")
        item_ids = self.add_items(["Nüsse", "Müsli"], list_id)
        run_id = self.database.start_run(list_id, store_id)["id"]
        self.check_in_order(run_id, item_ids, ["Nüsse", "Müsli"])
        self.database.finish_run(run_id)

        item_ids = self.add_items(["Nüsse", "Müsli", "Brot"], list_id)
        state = self.database.get_state(list_id, store_id)
        self.assertEqual(
            [item["name"] for item in state["items"]], ["Nüsse", "Müsli", "Brot"]
        )
        self.assertFalse(state["items"][-1]["learned"])

    def test_finish_remove_checked_items_and_keeps_unchecked_items(self):
        list_id = self.list_id()
        store_id = self.store_id("Supermarkt", "REWE Stadt A")
        item_ids = self.add_items(["Milch", "Brot", "Käse"], list_id)
        run_id = self.database.start_run(list_id, store_id)["id"]
        self.database.set_checked(run_id, item_ids["Brot"], True)
        self.database.finish_run(run_id)

        state = self.database.get_state(list_id, store_id)
        self.assertEqual(
            {item["name"] for item in state["items"]}, {"Milch", "Käse"}
        )
        self.assertTrue(all(not item["checked"] for item in state["items"]))
        self.assertIn("Brot", state["suggestions"])

    def test_unchecking_removes_item_from_learning_sequence(self):
        list_id = self.list_id()
        store_id = self.store_id("Supermarkt", "REWE Stadt A")
        item_ids = self.add_items(["Milch", "Brot"], list_id)
        run_id = self.database.start_run(list_id, store_id)["id"]
        self.database.set_checked(run_id, item_ids["Milch"], True)
        self.database.set_checked(run_id, item_ids["Brot"], True)
        self.database.set_checked(run_id, item_ids["Milch"], False)
        self.database.finish_run(run_id)

        with sqlite3.connect(self.database_path) as connection:
            keys = connection.execute(
                "SELECT item_keys FROM store_observations WHERE store_id = ?", (store_id,)
            ).fetchone()[0]
        self.assertEqual(json.loads(keys), ["brot"])

    def test_cancel_keeps_items_and_does_not_learn(self):
        list_id = self.list_id()
        store_id = self.store_id("Supermarkt", "REWE Stadt A")
        item_ids = self.add_items(["Milch"], list_id)
        run_id = self.database.start_run(list_id, store_id)["id"]
        self.database.set_checked(run_id, item_ids["Milch"], True)
        self.database.cancel_run(run_id)

        state = self.database.get_state(list_id, store_id)
        self.assertEqual(len(state["items"]), 1)
        self.assertFalse(state["items"][0]["checked"])
        self.assertIsNone(state["active_run"])
        list_data = next(item for item in state["lists"] if item["id"] == list_id)
        store = next(item for item in list_data["stores"] if item["id"] == store_id)
        self.assertEqual(store["learning_count"], 0)

    def test_last_purchased_at_is_saved_and_preserved(self):
        list_id = self.list_id()
        store_id = self.store_id("Supermarkt", "REWE Stadt A")
        item_ids = self.add_items(["Milch"], list_id)
        initial = self.database.get_state(list_id, store_id)
        self.assertIsNone(initial["items"][0]["last_purchased_at"])

        run_id = self.database.start_run(list_id, store_id)["id"]
        self.database.set_checked(run_id, item_ids["Milch"], True)
        checked = self.database.get_state(list_id, store_id)
        purchased_at = checked["items"][0]["last_purchased_at"]
        self.assertIsNotNone(purchased_at)
        catalog_entry = next(
            item for item in checked["catalog"] if item["name"] == "Milch"
        )
        self.assertEqual(catalog_entry["last_purchased_at"], purchased_at)

        self.database.finish_run(run_id)
        finished = self.database.get_state(list_id, store_id)
        self.assertEqual(finished["items"], [])
        catalog_entry = next(
            item for item in finished["catalog"] if item["name"] == "Milch"
        )
        self.assertEqual(catalog_entry["last_purchased_at"], purchased_at)

        self.database.add_item(list_id, "Milch")
        reactivated = self.database.get_state(list_id, store_id)
        self.assertEqual(reactivated["items"][0]["last_purchased_at"], purchased_at)

    def test_existing_database_is_migrated_for_last_purchased_at(self):
        with sqlite3.connect(self.database_path) as connection:
            connection.execute("ALTER TABLE items DROP COLUMN last_purchased_at")

        migrated = Database(self.database_path)
        with sqlite3.connect(self.database_path) as connection:
            columns = {
                row[1] for row in connection.execute("PRAGMA table_info(items)").fetchall()
            }
        self.assertIn("last_purchased_at", columns)
        self.assertIn("catalog", migrated.get_state())

    def test_run_validation(self):
        list_id = self.list_id()
        other_list_id = self.list_id("Drogerie")
        rewe = self.store_id("Supermarkt", "REWE Stadt A")
        aldi = self.store_id("Supermarkt", "ALDI Stadt B")

        with self.assertRaises(ValidationError):
            self.database.start_run(other_list_id, rewe)

        self.database.start_run(list_id, rewe)
        with self.assertRaises(ConflictError):
            self.database.start_run(list_id, aldi)
        with self.assertRaises(ValidationError):
            self.database.start_run(other_list_id, rewe)


if __name__ == "__main__":
    unittest.main()
