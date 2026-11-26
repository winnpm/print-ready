"""SQLite: workspaces (hashed tokens), custom profiles and the job index."""
from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS workspaces (
    id TEXT PRIMARY KEY,
    token_hash TEXT NOT NULL UNIQUE,
    created REAL NOT NULL,
    last_seen REAL NOT NULL,
    currency TEXT NOT NULL DEFAULT 'USD',
    prices TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS custom_profiles (
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('printer', 'material')),
    id TEXT NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (workspace_id, kind, id)
);
CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    created REAL NOT NULL,
    updated REAL NOT NULL,
    summary TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS jobs_by_workspace ON jobs (workspace_id, updated DESC);
"""


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass
class Workspace:
    id: str
    currency: str = "USD"
    prices: dict[str, float] = field(default_factory=dict)


class Database:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.executescript(SCHEMA)

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._conn.execute("BEGIN")
            try:
                yield self._conn
                self._conn.execute("COMMIT")
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise

    # ---------------------------------------------------------- workspaces ---
    def create_workspace(self) -> tuple[Workspace, str]:
        token = secrets.token_urlsafe(32)  # 256 bits
        ws = Workspace(id=secrets.token_hex(8))
        now = time.time()
        with self._tx() as c:
            c.execute("INSERT INTO workspaces (id, token_hash, created, last_seen) VALUES (?, ?, ?, ?)",
                      (ws.id, hash_token(token), now, now))
        return ws, token

    def workspace_for_token(self, token: str) -> Workspace | None:
        with self._tx() as c:
            row = c.execute("SELECT * FROM workspaces WHERE token_hash = ?", (hash_token(token),)).fetchone()
            if row is None:
                return None
            c.execute("UPDATE workspaces SET last_seen = ? WHERE id = ?", (time.time(), row["id"]))
        return Workspace(id=row["id"], currency=row["currency"], prices=json.loads(row["prices"]))

    def update_workspace(self, ws_id: str, currency: str | None = None, prices: dict[str, float] | None = None) -> None:
        with self._tx() as c:
            if currency is not None:
                c.execute("UPDATE workspaces SET currency = ? WHERE id = ?", (currency, ws_id))
            if prices is not None:
                c.execute("UPDATE workspaces SET prices = ? WHERE id = ?", (json.dumps(prices), ws_id))

    def expired_workspaces(self, older_than_s: float) -> list[str]:
        cutoff = time.time() - older_than_s
        with self._tx() as c:
            return [r["id"] for r in c.execute("SELECT id FROM workspaces WHERE last_seen < ?", (cutoff,))]

    def delete_workspace(self, ws_id: str) -> None:
        with self._tx() as c:
            c.execute("DELETE FROM workspaces WHERE id = ?", (ws_id,))

    def touch(self, ws_id: str, when: float) -> None:
        """Set last-seen (for tests of expiry)."""
        with self._tx() as c:
            c.execute("UPDATE workspaces SET last_seen = ? WHERE id = ?", (when, ws_id))

    # ------------------------------------------------------ custom profiles ---
    def save_profile(self, ws_id: str, kind: str, profile_id: str, data: dict[str, Any]) -> None:
        with self._tx() as c:
            c.execute("INSERT OR REPLACE INTO custom_profiles (workspace_id, kind, id, data) VALUES (?, ?, ?, ?)",
                      (ws_id, kind, profile_id, json.dumps(data)))

    def profiles(self, ws_id: str, kind: str) -> list[dict[str, Any]]:
        with self._tx() as c:
            rows = c.execute("SELECT data FROM custom_profiles WHERE workspace_id = ? AND kind = ? ORDER BY id",
                             (ws_id, kind)).fetchall()
        return [json.loads(r["data"]) for r in rows]

    # ------------------------------------------------------------ job index ---
    def index_job(self, job_id: str, ws_id: str, name: str, created: float, updated: float,
                  summary: dict[str, Any]) -> None:
        with self._tx() as c:
            c.execute("INSERT OR REPLACE INTO jobs (job_id, workspace_id, name, created, updated, summary) "
                      "VALUES (?, ?, ?, ?, ?, ?)", (job_id, ws_id, name, created, updated, json.dumps(summary)))

    def unindex_job(self, job_id: str) -> None:
        with self._tx() as c:
            c.execute("DELETE FROM jobs WHERE job_id = ?", (job_id,))

    def jobs(self, ws_id: str) -> list[dict[str, Any]]:
        with self._tx() as c:
            rows = c.execute("SELECT * FROM jobs WHERE workspace_id = ? ORDER BY updated DESC", (ws_id,)).fetchall()
        return [{"job_id": r["job_id"], "name": r["name"], "created": r["created"], "updated": r["updated"],
                 **json.loads(r["summary"])} for r in rows]

    def job_owner(self, job_id: str) -> str | None:
        with self._tx() as c:
            row = c.execute("SELECT workspace_id FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
        return row["workspace_id"] if row else None

    def job_ids(self, ws_id: str) -> list[str]:
        with self._tx() as c:
            return [r["job_id"] for r in c.execute("SELECT job_id FROM jobs WHERE workspace_id = ?", (ws_id,))]
