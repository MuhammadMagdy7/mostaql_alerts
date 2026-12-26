"""What has been seen, and how far each project got."""
import json
import sqlite3
import time
from pathlib import Path


class Store:
    def __init__(self, path: Path | str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS projects (id INTEGER PRIMARY KEY, status TEXT NOT NULL, "
            "note TEXT NOT NULL DEFAULT '', attempts INTEGER NOT NULL DEFAULT 0, "
            "data TEXT NOT NULL, updated REAL NOT NULL)"
        )

    def is_empty(self) -> bool:
        return self.db.execute("SELECT 1 FROM projects LIMIT 1").fetchone() is None

    def add(self, project: dict, status: str = "pending") -> bool:
        with self.db:
            cursor = self.db.execute(
                "INSERT OR IGNORE INTO projects (id, status, data, updated) VALUES (?, ?, ?, ?)",
                (project["id"], status, json.dumps(project, ensure_ascii=False), time.time()),
            )
        return cursor.rowcount == 1

    def pending(self) -> list[tuple[dict, int]]:
        rows = self.db.execute("SELECT data, attempts FROM projects WHERE status = 'pending' ORDER BY id")
        return [(json.loads(data), attempts) for data, attempts in rows.fetchall()]

    def save(self, project: dict) -> None:
        with self.db:
            self.db.execute("UPDATE projects SET data = ?, updated = ? WHERE id = ?",
                            (json.dumps(project, ensure_ascii=False), time.time(), project["id"]))

    def finish(self, project: dict, status: str, note: str = "") -> None:
        with self.db:
            self.db.execute("UPDATE projects SET status = ?, note = ?, data = ?, updated = ? WHERE id = ?",
                            (status, note, json.dumps(project, ensure_ascii=False), time.time(), project["id"]))

    def failed(self, project: dict, note: str) -> None:
        with self.db:
            self.db.execute("UPDATE projects SET attempts = attempts + 1, note = ? WHERE id = ?",
                            (note, project["id"]))

    def recent(self, limit: int = 20) -> list[tuple]:
        rows = self.db.execute("SELECT status, note, data FROM projects ORDER BY id DESC LIMIT ?", (limit,))
        return [(status, note, json.loads(data)) for status, note, data in rows]
