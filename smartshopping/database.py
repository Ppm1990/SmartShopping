from __future__ import annotations

import json
import sqlite3
import unicodedata
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator


class ValidationError(ValueError):
    pass


class NotFoundError(LookupError):
    pass


class ConflictError(ValueError):
    pass


SCHEMA = """
CREATE TABLE IF NOT EXISTS lists (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    icon TEXT NOT NULL,
    sort_order INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS stores (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    list_id INTEGER NOT NULL REFERENCES lists(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(list_id, name)
);

CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    list_id INTEGER NOT NULL REFERENCES lists(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    normalized_name TEXT NOT NULL,
    quantity TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1,
    checked INTEGER NOT NULL DEFAULT 0,
    last_purchased_at TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(list_id, normalized_name)
);

CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    list_id INTEGER NOT NULL REFERENCES lists(id) ON DELETE CASCADE,
    store_id INTEGER NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    completed_at TEXT,
    cancelled INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS check_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    sequence INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(run_id, item_id),
    UNIQUE(run_id, sequence)
);

CREATE TABLE IF NOT EXISTS store_observations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    store_id INTEGER NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    item_keys TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_items_list_active ON items(list_id, active);
CREATE INDEX IF NOT EXISTS idx_runs_list_active ON runs(list_id, completed_at);
CREATE INDEX IF NOT EXISTS idx_events_run_sequence ON check_events(run_id, sequence);
CREATE INDEX IF NOT EXISTS idx_observations_store ON store_observations(store_id, id);
"""

DEFAULT_LISTS = [
    {
        "name": "Supermarkt",
        "icon": "🛒",
        "stores": ["REWE Stadt A", "ALDI Stadt B", "LIDL Stadt C"],
        "items": [
            "Kidneybohnen",
            "Milch",
            "Müsli",
            "Nüsse",
            "Brot",
            "Äpfel",
            "Käse",
            "Joghurt",
            "Nudeln",
            "Tomaten",
        ],
    },
    {
        "name": "Drogerie",
        "icon": "🧴",
        "stores": ["dm Stadt A", "Rossmann Stadt B"],
        "items": ["Zahnpasta", "Shampoo", "Duschgel", "Toilettenpapier", "Seife"],
    },
    {
        "name": "Baumarkt",
        "icon": "🔨",
        "stores": ["OBI Stadt A", "Bauhaus Stadt B"],
        "items": ["Schrauben", "Dübel", "Wasserwaage", "Farbe", "Schleifpapier"],
    },
    {
        "name": "Apotheke",
        "icon": "✚",
        "stores": ["Apotheke am Markt", "Stadt-Apotheke"],
        "items": ["Ibuprofen", "Pflaster", "Hustensaft", "Nasenspray", "Vitamine"],
    },
]


def normalize_name(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).strip().casefold()
    return " ".join(normalized.split())


def clean_text(value: Any, field: str, maximum: int, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise ValidationError(f"{field} muss Text sein.")
    cleaned = value.strip()
    if not allow_empty and not cleaned:
        raise ValidationError(f"{field} darf nicht leer sein.")
    if len(cleaned) > maximum:
        raise ValidationError(f"{field} darf höchstens {maximum} Zeichen haben.")
    return cleaned


class Database:
    def __init__(self, path: str | Path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def _connection(self, write: bool = False) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        try:
            if write:
                connection.execute("BEGIN IMMEDIATE")
            yield connection
            if write:
                connection.commit()
        except Exception:
            if write:
                connection.rollback()
            raise
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connection() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript(SCHEMA)
        with self._connection(write=True) as connection:
            item_columns = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(items)").fetchall()
            }
            if "last_purchased_at" not in item_columns:
                connection.execute("ALTER TABLE items ADD COLUMN last_purchased_at TEXT")
            if connection.execute("SELECT COUNT(*) FROM lists").fetchone()[0] == 0:
                self._seed(connection)

    def _seed(self, connection: sqlite3.Connection) -> None:
        for list_order, list_data in enumerate(DEFAULT_LISTS):
            cursor = connection.execute(
                "INSERT INTO lists(name, icon, sort_order) VALUES (?, ?, ?)",
                (list_data["name"], list_data["icon"], list_order),
            )
            list_id = cursor.lastrowid
            for store_name in list_data["stores"]:
                connection.execute(
                    "INSERT INTO stores(list_id, name) VALUES (?, ?)",
                    (list_id, store_name),
                )
            for item_name in list_data["items"]:
                connection.execute(
                    """
                    INSERT INTO items(list_id, name, normalized_name, active)
                    VALUES (?, ?, ?, 0)
                    """,
                    (list_id, item_name, normalize_name(item_name)),
                )

    def get_state(
        self, list_id: int | None = None, store_id: int | None = None
    ) -> dict[str, Any]:
        with self._connection() as connection:
            list_rows = connection.execute(
                """
                SELECT l.id, l.name, l.icon,
                    (SELECT COUNT(*) FROM items i
                     WHERE i.list_id = l.id AND i.active = 1) AS item_count
                FROM lists l
                ORDER BY l.sort_order, l.id
                """
            ).fetchall()
            lists: list[dict[str, Any]] = []
            for row in list_rows:
                store_rows = connection.execute(
                    """
                    SELECT s.id, s.name,
                        (SELECT COUNT(*) FROM store_observations o
                         WHERE o.store_id = s.id) AS learning_count
                    FROM stores s
                    WHERE s.list_id = ?
                    ORDER BY s.name, s.id
                    """,
                    (row["id"],),
                ).fetchall()
                lists.append(
                    {
                        "id": row["id"],
                        "name": row["name"],
                        "icon": row["icon"],
                        "item_count": row["item_count"],
                        "stores": [dict(store) for store in store_rows],
                    }
                )

            if not lists:
                return {
                    "lists": [],
                    "selected_list_id": None,
                    "selected_store_id": None,
                    "items": [],
                    "suggestions": [],
                    "catalog": [],
                    "active_run": None,
                }

            selected_list = next(
                (item for item in lists if item["id"] == list_id), lists[0]
            )
            selected_list_id = selected_list["id"]
            active_run_row = connection.execute(
                """
                SELECT r.id, r.list_id, r.store_id, r.started_at, s.name AS store_name
                FROM runs r
                JOIN stores s ON s.id = r.store_id
                WHERE r.list_id = ? AND r.completed_at IS NULL
                ORDER BY r.id DESC
                LIMIT 1
                """,
                (selected_list_id,),
            ).fetchone()
            active_run = dict(active_run_row) if active_run_row else None

            if active_run:
                selected_store_id = active_run["store_id"]
            else:
                selected_store = next(
                    (
                        store
                        for store in selected_list["stores"]
                        if store["id"] == store_id
                    ),
                    selected_list["stores"][0] if selected_list["stores"] else None,
                )
                selected_store_id = selected_store["id"] if selected_store else None

            item_rows = connection.execute(
                """
                SELECT id, name, quantity, checked, normalized_name, created_at,
                    last_purchased_at
                FROM items
                WHERE list_id = ? AND active = 1
                ORDER BY created_at, id
                """,
                (selected_list_id,),
            ).fetchall()
            items = [dict(row) for row in item_rows]
            sorted_items = self._sort_items(connection, selected_store_id, items)
            suggestion_rows = connection.execute(
                """
                SELECT id, name, last_purchased_at FROM items
                WHERE list_id = ?
                ORDER BY name COLLATE NOCASE, id
                LIMIT 100
                """,
                (selected_list_id,),
            ).fetchall()

            return {
                "lists": lists,
                "selected_list_id": selected_list_id,
                "selected_store_id": selected_store_id,
                "items": sorted_items,
                "suggestions": [row["name"] for row in suggestion_rows],
                "catalog": [dict(row) for row in suggestion_rows],
                "active_run": active_run,
            }

    def _sort_items(
        self,
        connection: sqlite3.Connection,
        store_id: int | None,
        items: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        stats: dict[str, dict[str, Any]] = {}
        if store_id is not None:
            observation_rows = connection.execute(
                "SELECT item_keys FROM store_observations WHERE store_id = ? ORDER BY id",
                (store_id,),
            ).fetchall()
            for row in observation_rows:
                keys = list(dict.fromkeys(json.loads(row["item_keys"])))
                for key in keys:
                    stats.setdefault(key, {"wins": 0, "losses": 0, "positions": []})
                for index, key in enumerate(keys):
                    stats[key]["positions"].append(index)
                    for later_key in keys[index + 1 :]:
                        stats[key]["wins"] += 1
                        stats[later_key]["losses"] += 1

        def sort_key(indexed_item: tuple[int, dict[str, Any]]) -> tuple[Any, ...]:
            index, item = indexed_item
            stat = stats.get(item["normalized_name"])
            if stat is None:
                return (1, 0, 0.0, index)
            score = stat["wins"] - stat["losses"]
            average_position = sum(stat["positions"]) / len(stat["positions"])
            return (0, -score, average_position, index)

        sorted_items = [
            item for _, item in sorted(enumerate(items), key=sort_key)
        ]
        result = []
        for position, item in enumerate(sorted_items, start=1):
            stat = stats.get(item["normalized_name"])
            result.append(
                {
                    "id": item["id"],
                    "name": item["name"],
                    "quantity": item["quantity"],
                    "checked": bool(item["checked"]),
                    "learned": stat is not None,
                    "last_purchased_at": item["last_purchased_at"],
                    "position": position,
                }
            )
        return result

    def add_item(self, list_id: int, name: Any, quantity: Any = "") -> dict[str, Any]:
        clean_name = clean_text(name, "Artikelname", 120)
        clean_quantity = clean_text(quantity, "Menge", 80, allow_empty=True)
        normalized_name = normalize_name(clean_name)
        with self._connection(write=True) as connection:
            if not connection.execute(
                "SELECT 1 FROM lists WHERE id = ?", (list_id,)
            ).fetchone():
                raise NotFoundError("Liste nicht gefunden.")
            existing = connection.execute(
                "SELECT id, active FROM items WHERE list_id = ? AND normalized_name = ?",
                (list_id, normalized_name),
            ).fetchone()
            if existing and existing["active"]:
                raise ConflictError("Dieser Artikel steht bereits auf der Liste.")
            if existing:
                connection.execute(
                    """
                    DELETE FROM check_events
                    WHERE item_id = ?
                      AND run_id IN (SELECT id FROM runs WHERE completed_at IS NULL)
                    """,
                    (existing["id"],),
                )
                connection.execute(
                    """
                    UPDATE items
                    SET name = ?, quantity = ?, active = 1, checked = 0
                    WHERE id = ?
                    """,
                    (clean_name, clean_quantity, existing["id"]),
                )
                item_id = existing["id"]
            else:
                cursor = connection.execute(
                    """
                    INSERT INTO items(list_id, name, normalized_name, quantity)
                    VALUES (?, ?, ?, ?)
                    """,
                    (list_id, clean_name, normalized_name, clean_quantity),
                )
                item_id = cursor.lastrowid
        return {"id": item_id, "name": clean_name, "quantity": clean_quantity}

    def delete_item(self, item_id: int) -> None:
        with self._connection(write=True) as connection:
            item = connection.execute(
                "SELECT id FROM items WHERE id = ? AND active = 1", (item_id,)
            ).fetchone()
            if not item:
                raise NotFoundError("Artikel nicht gefunden.")
            connection.execute("DELETE FROM check_events WHERE item_id = ?", (item_id,))
            connection.execute(
                "UPDATE items SET active = 0, checked = 0 WHERE id = ?", (item_id,)
            )

    def add_store(self, list_id: int, name: Any) -> dict[str, Any]:
        clean_name = clean_text(name, "Ladenname", 120)
        with self._connection(write=True) as connection:
            if not connection.execute(
                "SELECT 1 FROM lists WHERE id = ?", (list_id,)
            ).fetchone():
                raise NotFoundError("Liste nicht gefunden.")
            try:
                cursor = connection.execute(
                    "INSERT INTO stores(list_id, name) VALUES (?, ?)",
                    (list_id, clean_name),
                )
            except sqlite3.IntegrityError as error:
                raise ConflictError("Dieser Laden ist bereits angelegt.") from error
        return {"id": cursor.lastrowid, "name": clean_name}

    def delete_store(self, store_id: int) -> None:
        with self._connection(write=True) as connection:
            if not connection.execute(
                "SELECT 1 FROM stores WHERE id = ?", (store_id,)
            ).fetchone():
                raise NotFoundError("Laden nicht gefunden.")
            if connection.execute(
                "SELECT 1 FROM runs WHERE store_id = ? AND completed_at IS NULL",
                (store_id,),
            ).fetchone():
                raise ConflictError("Der Laden wird gerade für einen Einkauf verwendet.")
            connection.execute("DELETE FROM stores WHERE id = ?", (store_id,))

    def start_run(self, list_id: int, store_id: int) -> dict[str, Any]:
        with self._connection(write=True) as connection:
            store = connection.execute(
                "SELECT id FROM stores WHERE id = ? AND list_id = ?",
                (store_id, list_id),
            ).fetchone()
            if not store:
                raise ValidationError("Der Laden gehört nicht zur ausgewählten Liste.")
            if connection.execute(
                "SELECT 1 FROM runs WHERE list_id = ? AND completed_at IS NULL",
                (list_id,),
            ).fetchone():
                raise ConflictError("Für diese Liste läuft bereits ein Einkauf.")
            connection.execute(
                "UPDATE items SET checked = 0 WHERE list_id = ?", (list_id,)
            )
            cursor = connection.execute(
                "INSERT INTO runs(list_id, store_id) VALUES (?, ?)",
                (list_id, store_id),
            )
        return {"id": cursor.lastrowid}

    def set_checked(self, run_id: int, item_id: int, checked: Any) -> None:
        if not isinstance(checked, bool):
            raise ValidationError("checked muss true oder false sein.")
        with self._connection(write=True) as connection:
            run = connection.execute(
                "SELECT id, list_id FROM runs WHERE id = ? AND completed_at IS NULL",
                (run_id,),
            ).fetchone()
            if not run:
                raise NotFoundError("Aktiver Einkauf nicht gefunden.")
            item = connection.execute(
                "SELECT id FROM items WHERE id = ? AND list_id = ? AND active = 1",
                (item_id, run["list_id"]),
            ).fetchone()
            if not item:
                raise ValidationError("Der Artikel gehört nicht zum aktiven Einkauf.")
            existing = connection.execute(
                "SELECT id FROM check_events WHERE run_id = ? AND item_id = ?",
                (run_id, item_id),
            ).fetchone()
            if checked:
                connection.execute(
                    """
                    UPDATE items
                    SET checked = 1, last_purchased_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (item_id,),
                )
                if not existing:
                    sequence = connection.execute(
                        "SELECT COALESCE(MAX(sequence), 0) + 1 FROM check_events WHERE run_id = ?",
                        (run_id,),
                    ).fetchone()[0]
                    connection.execute(
                        "INSERT INTO check_events(run_id, item_id, sequence) VALUES (?, ?, ?)",
                        (run_id, item_id, sequence),
                    )
            else:
                connection.execute(
                    "UPDATE items SET checked = 0 WHERE id = ?", (item_id,)
                )
                connection.execute(
                    "DELETE FROM check_events WHERE run_id = ? AND item_id = ?",
                    (run_id, item_id),
                )

    def finish_run(self, run_id: int) -> None:
        with self._connection(write=True) as connection:
            run = connection.execute(
                "SELECT id, list_id, store_id FROM runs WHERE id = ? AND completed_at IS NULL",
                (run_id,),
            ).fetchone()
            if not run:
                raise NotFoundError("Aktiver Einkauf nicht gefunden.")
            event_rows = connection.execute(
                """
                SELECT i.normalized_name
                FROM check_events e
                JOIN items i ON i.id = e.item_id
                WHERE e.run_id = ?
                ORDER BY e.sequence, e.id
                """,
                (run_id,),
            ).fetchall()
            item_keys = [row["normalized_name"] for row in event_rows]
            if item_keys:
                connection.execute(
                    "INSERT INTO store_observations(store_id, item_keys) VALUES (?, ?)",
                    (run["store_id"], json.dumps(item_keys, ensure_ascii=False)),
                )
            connection.execute(
                "UPDATE items SET active = 0, checked = 0 WHERE list_id = ? AND checked = 1",
                (run["list_id"],),
            )
            connection.execute(
                "UPDATE items SET checked = 0 WHERE list_id = ?", (run["list_id"],)
            )
            connection.execute(
                "UPDATE runs SET completed_at = CURRENT_TIMESTAMP, cancelled = 0 WHERE id = ?",
                (run_id,),
            )

    def cancel_run(self, run_id: int) -> None:
        with self._connection(write=True) as connection:
            run = connection.execute(
                "SELECT id, list_id FROM runs WHERE id = ? AND completed_at IS NULL",
                (run_id,),
            ).fetchone()
            if not run:
                raise NotFoundError("Aktiver Einkauf nicht gefunden.")
            connection.execute(
                "UPDATE items SET checked = 0 WHERE list_id = ?", (run["list_id"],)
            )
            connection.execute(
                """
                UPDATE runs
                SET completed_at = CURRENT_TIMESTAMP, cancelled = 1
                WHERE id = ?
                """,
                (run_id,),
            )
