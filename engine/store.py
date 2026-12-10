"""Run store. Every step result is checkpointed in the same transaction that advances the run."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid


class RunStore:
    def __init__(self, path: str = ":memory:") -> None:
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute(
            """CREATE TABLE IF NOT EXISTS runs (
                id TEXT PRIMARY KEY, workflow TEXT NOT NULL, status TEXT NOT NULL,
                step_index INTEGER NOT NULL DEFAULT 0, context TEXT NOT NULL,
                history TEXT NOT NULL DEFAULT '[]', error TEXT, updated_at REAL NOT NULL)"""
        )

    def create(self, workflow: str, input_: dict) -> dict:
        run_id = uuid.uuid4().hex[:12]
        with self._lock:
            self._conn.execute(
                "INSERT INTO runs (id, workflow, status, context, updated_at) VALUES (?, ?, 'running', ?, ?)",
                (run_id, workflow, json.dumps({"input": input_}), time.time()),
            )
        return self.get(run_id)

    def get(self, run_id: str) -> dict | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        if row is None:
            return None
        d = dict(row)
        d["context"] = json.loads(d["context"])
        d["history"] = json.loads(d["history"])
        return d

    def checkpoint(self, run_id: str, *, step_index: int, context: dict, history: list, status: str,
                   error: str | None = None) -> None:
        with self._lock:
            self._conn.execute(
                """UPDATE runs SET step_index=?, context=?, history=?, status=?, error=?, updated_at=?
                   WHERE id=?""",
                (step_index, json.dumps(context), json.dumps(history), status, error, time.time(), run_id),
            )
