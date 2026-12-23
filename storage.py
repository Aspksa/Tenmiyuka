"""Portable SQLite storage. Connections are short-lived and owned by the caller."""
from __future__ import annotations

from contextlib import closing, contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

APP_ID = 0x544D594B  # TMYK
MIGRATIONS = (
    (
        """CREATE TABLE settings (
            key TEXT PRIMARY KEY NOT NULL CHECK(length(key) BETWEEN 1 AND 128),
            value_json TEXT NOT NULL,
            updated_utc TEXT NOT NULL
        )""",
        """CREATE TABLE app_state (
            id INTEGER PRIMARY KEY CHECK(id = 1),
            created_utc TEXT NOT NULL,
            launches INTEGER NOT NULL DEFAULT 0 CHECK(launches >= 0),
            last_launch_utc TEXT
        )""",
        "INSERT INTO app_state(id,created_utc) VALUES (1,strftime('%Y-%m-%dT%H:%M:%fZ','now'))",
    ),
    (
        """CREATE TABLE conversations (
            id TEXT PRIMARY KEY NOT NULL,
            title TEXT NOT NULL,
            updated_utc TEXT NOT NULL
        )""",
        """CREATE TABLE messages (
            id INTEGER PRIMARY KEY,
            conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
            role TEXT NOT NULL CHECK(role IN ('user','assistant')),
            content TEXT NOT NULL,
            model TEXT NOT NULL,
            created_utc TEXT NOT NULL
        )""",
        "CREATE INDEX conversation_messages ON messages(conversation_id,id)",
    ),
)
VERSION = len(MIGRATIONS)


class StorageError(RuntimeError):
    """Database is not safe to use with this version of Tenmiyuka."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class Database:
    def __init__(self, root: Path):
        self.path = root.absolute() / "data" / "tenmiyuka.sqlite3"

    @contextmanager
    def _connect(self, mode="ro"):
        uri = self.path.as_uri() + "?mode=" + mode
        with closing(sqlite3.connect(uri, uri=True, timeout=5, isolation_level=None)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            if mode != "ro":
                db.execute("PRAGMA synchronous=FULL")
            yield db

    @staticmethod
    def _version(db, *, fresh=False):
        owner = db.execute("PRAGMA application_id").fetchone()[0]
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if fresh and not owner and not version and not db.execute(
            "SELECT 1 FROM sqlite_schema LIMIT 1"
        ).fetchone():
            return 0
        if owner != APP_ID or not 1 <= version <= VERSION:
            raise StorageError("Unknown or incompatible database. Keep the original file.")
        return version

    @staticmethod
    def _check(db):
        if db.execute("PRAGMA quick_check(1)").fetchone() != ("ok",):
            raise StorageError("SQLite integrity check failed.")
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise StorageError("Broken database reference.")

    @staticmethod
    def _state(db):
        db.execute("SELECT key,value_json,updated_utc FROM settings LIMIT 0")
        db.execute("SELECT conversation_id,role,content,model FROM messages LIMIT 0")
        db.execute("SELECT id,title,updated_utc FROM conversations LIMIT 0")
        row = db.execute("SELECT launches,created_utc,last_launch_utc FROM app_state WHERE id=1").fetchone()
        if row is None:
            raise StorageError("Missing application state.")
        return {"schema": VERSION, "launches": row[0], "created_utc": row[1], "last_launch_utc": row[2]}

    def initialize(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        existing = self.path.exists()
        if existing and self.path.stat().st_size == 0:
            raise StorageError("Empty database file. Inspect it before recovery.")
        with self._connect("rw" if existing else "rwc") as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                version = self._version(db, fresh=not existing)
                if existing:
                    self._check(db)
                    if version < VERSION:
                        self.backup()
                for index in range(version, VERSION):
                    for statement in MIGRATIONS[index]:
                        db.execute(statement)
                    db.execute(f"PRAGMA user_version={index + 1}")
                if not existing:
                    db.execute(f"PRAGMA application_id={APP_ID}")
                self._state(db)
                if version < VERSION:
                    self._check(db)
                db.commit()
            except BaseException:
                db.rollback()
                raise

    def inspect(self):
        with self._connect() as db:
            if self._version(db) != VERSION:
                raise StorageError("Migration required.")
            self._check(db)
            return self._state(db)

    def status(self):
        # A lightweight health probe, never return setting values or absolute paths.
        with self._connect() as db:
            if self._version(db) != VERSION:
                raise StorageError("Migration required.")
            return self._state(db)

    @contextmanager
    def _write(self):
        with self._connect("rw") as db:
            with db:
                db.execute("BEGIN IMMEDIATE")
                if self._version(db) != VERSION:
                    raise StorageError("Migration required.")
                yield db

    def record_launch(self):
        with self._write() as db:
            if db.execute("UPDATE app_state SET launches=launches+1,last_launch_utc=? WHERE id=1",
                          (utc_now(),)).rowcount != 1:
                raise StorageError("Missing application state.")

    def set_setting(self, key: str, value):
        if not isinstance(key, str) or not key.strip() or len(key) > 128:
            raise ValueError("Invalid setting key.")
        payload = json.dumps(value, ensure_ascii=False, allow_nan=False)
        with self._write() as db:
            db.execute("""INSERT INTO settings(key,value_json,updated_utc) VALUES(?,?,?)
                ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json,
                updated_utc=excluded.updated_utc""", (key, payload, utc_now()))

    def get_setting(self, key: str, default=None):
        with self._connect() as db:
            if self._version(db) != VERSION:
                raise StorageError("Migration required.")
            row = db.execute("SELECT value_json FROM settings WHERE key=?", (key,)).fetchone()
            return json.loads(row[0]) if row else default

    def backup(self) -> Path:
        directory = self.path.parent / "backups"
        directory.mkdir(exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        dest = directory / f"tenmiyuka-{stamp}-{uuid4().hex[:8]}.sqlite3"
        temp = dest.with_suffix(".tmp")
        try:
            with self._connect() as source, closing(sqlite3.connect(temp)) as target:
                self._version(source)
                source.backup(target)
                self._check(target)
                self._version(target)
            temp.replace(dest)
            return dest
        finally:
            temp.unlink(missing_ok=True)

    def conversations(self):
        with self._connect() as db:
            return [{"id": cid, "title": title} for cid, title in db.execute(
                "SELECT id,title FROM conversations ORDER BY updated_utc DESC,rowid DESC")]

    def messages(self, cid, limit=None):
        with self._connect() as db:
            if not db.execute("SELECT 1 FROM conversations WHERE id=?", (cid,)).fetchone():
                raise KeyError("Unknown conversation")
            rows = db.execute("""SELECT role,content,model FROM messages WHERE conversation_id=?
                               ORDER BY id DESC LIMIT ?""", (cid, limit or -1)).fetchall()
            return [{"role": role, "content": content, "model": model} for role,content,model in reversed(rows)]

    def append_turn(self, cid, text, answer, model):
        now = utc_now()
        with self._write() as db:
            if cid:
                if not db.execute("UPDATE conversations SET updated_utc=? WHERE id=?", (now, cid)).rowcount:
                    raise KeyError("Unknown conversation")
            else:
                cid = uuid4().hex
                db.execute("INSERT INTO conversations VALUES (?,?,?)", (cid, " ".join(text.split())[:64], now))
            db.executemany("""INSERT INTO messages(conversation_id,role,content,model,created_utc)
                              VALUES(?,?,?,?,?)""",
                           [(cid,"user",text,model,now), (cid,"assistant",answer,model,now)])
        return cid

    def delete_conversation(self, cid):
        with self._write() as db:
            db.execute("DELETE FROM conversations WHERE id=?", (cid,))
