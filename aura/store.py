"""Durable local conversation, notes, checkpoints and execution records."""

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


def timestamp():
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, state_dir: Path):
        state_dir.mkdir(parents=True, exist_ok=True)
        self.path = state_dir / "aura.sqlite3"
        with self.connect() as connection:
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY, session TEXT, role TEXT, content TEXT, created TEXT
                );
                CREATE TABLE IF NOT EXISTS notes (
                    key TEXT PRIMARY KEY, content TEXT, updated TEXT
                );
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY, request TEXT, plan TEXT, status TEXT,
                    created TEXT, updated TEXT
                );
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY, run_id TEXT, step_id TEXT, tool TEXT,
                    arguments TEXT, result TEXT, status TEXT, attempt INTEGER, created TEXT
                );
                CREATE TABLE IF NOT EXISTS checkpoints (
                    id TEXT PRIMARY KEY, original TEXT, kind TEXT, restored INTEGER DEFAULT 0,
                    created TEXT
                );
                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY, title TEXT, description TEXT, priority TEXT,
                    due TEXT, due_timestamp REAL, completed INTEGER DEFAULT 0,
                    notified TEXT, created TEXT
                );
                CREATE TABLE IF NOT EXISTS calendar_events (
                    id TEXT PRIMARY KEY, title TEXT, description TEXT,
                    start TEXT, end TEXT, start_timestamp REAL, created TEXT
                );
            """)

    @contextmanager
    def connect(self):
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def add_message(self, role, content, session="default"):
        with self.connect() as connection:
            connection.execute(
                "INSERT INTO messages (session, role, content, created) VALUES (?, ?, ?, ?)",
                (session, role, content, timestamp()),
            )

    def history(self, session="default", limit=10):
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT role, content FROM messages WHERE session = ? ORDER BY id DESC LIMIT ?",
                (session, limit),
            ).fetchall()
        return [dict(row) for row in reversed(rows)]

    def search_history(self, query, limit=20):
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT session, role, content, created FROM messages "
                "WHERE instr(lower(content), lower(?)) > 0 "
                "ORDER BY id DESC LIMIT ?",
                (query, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def remember(self, key, content):
        if not key.strip() or len(key) > 100 or len(content) > 10000:
            raise ValueError(
                "Memory keys must be 1-100 characters; notes must be at most 10,000 characters."
            )
        with self.connect() as connection:
            connection.execute(
                "INSERT INTO notes VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE SET "
                "content=excluded.content, updated=excluded.updated",
                (key, content, timestamp()),
            )
        return {"message": f"Remembered {key}.", "key": key}

    def recall(self, query):
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT key, content, updated FROM notes "
                "WHERE instr(lower(key || ' ' || content), lower(?)) > 0 "
                "ORDER BY updated DESC LIMIT 20",
                (query,),
            ).fetchall()
        notes = [dict(row) for row in rows]
        return {
            "message": "\n".join(f"{row['key']}: {row['content']}" for row in notes)
            or "No matching notes.",
            "notes": notes,
        }

    def start_run(self, request, plan):
        identifier, now = uuid.uuid4().hex[:12], timestamp()
        with self.connect() as connection:
            connection.execute(
                "INSERT INTO runs VALUES (?, ?, ?, ?, ?, ?)",
                (identifier, request, json.dumps(plan), "running", now, now),
            )
        return identifier

    def finish_run(self, identifier, status):
        with self.connect() as connection:
            connection.execute(
                "UPDATE runs SET status=?, updated=? WHERE id=?", (status, timestamp(), identifier)
            )

    def event(self, run_id, step, arguments, result, status, attempt=1):
        with self.connect() as connection:
            connection.execute(
                "INSERT INTO events "
                "(run_id, step_id, tool, arguments, result, status, attempt, created) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    run_id,
                    step.id,
                    step.tool,
                    json.dumps(arguments),
                    json.dumps(result),
                    status,
                    attempt,
                    timestamp(),
                ),
            )

    def recent_runs(self, limit=10):
        with self.connect() as connection:
            return [
                dict(row)
                for row in connection.execute(
                    "SELECT id, request, status, updated FROM runs ORDER BY created DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            ]

    def run_details(self, identifier):
        with self.connect() as connection:
            row = connection.execute("SELECT * FROM runs WHERE id=?", (identifier,)).fetchone()
            if row is None:
                raise ValueError("Workflow not found.")
            events = connection.execute(
                "SELECT * FROM events WHERE run_id=? ORDER BY id", (identifier,)
            ).fetchall()
        result = dict(row)
        result["plan"] = json.loads(result["plan"])
        result["events"] = [dict(event) for event in events]
        for event in result["events"]:
            event["arguments"] = json.loads(event["arguments"])
            event["result"] = json.loads(event["result"])
        return result

    def checkpoints(self, limit=50):
        with self.connect() as connection:
            return [
                dict(row)
                for row in connection.execute(
                    "SELECT * FROM checkpoints WHERE restored=0 ORDER BY created DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            ]

    def checkpoint(self, identifier, original, kind):
        with self.connect() as connection:
            connection.execute(
                "INSERT INTO checkpoints (id, original, kind, created) VALUES (?, ?, ?, ?)",
                (identifier, original, kind, timestamp()),
            )

    def get_checkpoint(self, identifier):
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM checkpoints WHERE id=?", (identifier,)
            ).fetchone()
        if row is None or row["restored"]:
            raise ValueError("Unknown or already restored checkpoint.")
        return dict(row)

    def mark_restored(self, identifier):
        with self.connect() as connection:
            connection.execute("UPDATE checkpoints SET restored=1 WHERE id=?", (identifier,))
