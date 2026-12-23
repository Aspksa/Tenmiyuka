from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

PROJECT = Path(__file__).resolve().parents[1]
sys.path.append(str(PROJECT))
import storage


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "Проект #1 & 100%"
        self.db = storage.Database(self.root)

    def test_create_and_relocate(self):
        self.db.initialize()
        self.db.set_setting("тема", {"цвет": "золото", "варианты": [1, True]})
        self.db.record_launch()
        before = self.db.inspect()
        self.assertEqual(before["launches"], 1)
        self.root.rename(self.root.parent / "Рабочий стол")
        moved = storage.Database(self.root.parent / "Рабочий стол")
        moved.initialize()
        self.assertEqual(moved.inspect(), before)
        self.assertEqual(moved.get_setting("тема")["цвет"], "золото")
        moved.set_setting("тема", "светлая")
        self.assertEqual(moved.get_setting("тема"), "светлая")
        self.assertEqual(moved.get_setting("missing", 42), 42)

    def test_backup(self):
        self.db.initialize()
        self.db.set_setting("project", "Тэнмиюка")
        path = self.db.backup()
        self.db.set_setting("project", "новое значение")
        with closing(sqlite3.connect(path)) as copy:
            self.assertEqual(copy.execute("PRAGMA integrity_check").fetchone(), ("ok",))
            self.assertEqual(copy.execute("SELECT value_json FROM settings WHERE key='project'").fetchone()[0], '"Тэнмиюка"')

    def test_parallel_transactions(self):
        self.db.initialize()
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda _: self.db.record_launch(), range(16)))
        self.assertEqual(self.db.inspect()["launches"], 16)

    def test_unrelated_or_corrupt_file_preserved(self):
        self.db.path.parent.mkdir(parents=True)
        for data in (b"", b"broken file" * 50):
            self.db.path.write_bytes(data)
            with self.assertRaises((storage.StorageError, sqlite3.Error)):
                self.db.initialize()
            self.assertEqual(data, self.db.path.read_bytes())
        self.db.path.unlink()
        with closing(sqlite3.connect(self.db.path)) as db:
            db.execute("CREATE TABLE unrelated(a)")
        before = self.db.path.read_bytes()
        with self.assertRaises(storage.StorageError):
            self.db.initialize()
        self.assertEqual(before, self.db.path.read_bytes())

    def test_future_version_rejected(self):
        self.db.initialize()
        with closing(sqlite3.connect(self.db.path)) as db:
            db.execute("PRAGMA user_version=999")
        before = self.db.path.read_bytes()
        with self.assertRaises(storage.StorageError):
            self.db.initialize()
        self.assertEqual(before, self.db.path.read_bytes())

    def test_migration_rollback_and_snapshot(self):
        self.db.initialize()
        self.db.set_setting("example", "saved")
        bad = storage.MIGRATIONS + (("CREATE TABLE changes(id)", "INVALID SQL"),)
        with patch.object(storage, "MIGRATIONS", bad), patch.object(storage, "VERSION", len(bad)):
            with self.assertRaises(sqlite3.OperationalError):
                self.db.initialize()
        self.assertEqual(self.db.get_setting("example"), "saved")
        with closing(sqlite3.connect(self.db.path)) as db:
            self.assertFalse(db.execute("SELECT 1 FROM sqlite_schema WHERE name='changes'").fetchone())
        self.assertEqual(len(list((self.db.path.parent / "backups").glob("*.sqlite3"))), 1)
        good = storage.MIGRATIONS + (("CREATE TABLE changes(id)",),)
        with patch.object(storage, "MIGRATIONS", good), patch.object(storage, "VERSION", len(bad)):
            self.db.initialize()
            self.assertEqual(self.db.inspect()["schema"], len(good))
            self.assertEqual(self.db.get_setting("example"), "saved")

    def test_isolated_restart_and_safe_mode(self):
        env = dict(os.environ, TENMIYUKA_ROOT=str(self.root), TENMIYUKA_SAFE_MODE="0")
        cmd = [sys.executable, "-I", "-B", "-X", "utf8", str(PROJECT / "main.py"), "--check"]
        subprocess.run(cmd, check=True, env=env, capture_output=True)
        self.db.set_setting("project", "saved")
        before = self.db.path.read_bytes()
        for safe in ("0", "1"):
            env["TENMIYUKA_SAFE_MODE"] = safe
            subprocess.run(cmd, check=True, env=env, capture_output=True)
            self.assertEqual(before, self.db.path.read_bytes())
        self.assertEqual(self.db.get_setting("project"), "saved")
        self.assertEqual(self.db.status()["launches"], 0)
        self.db.path.unlink()
        self.assertNotEqual(subprocess.run(cmd, env=env, capture_output=True).returncode, 0)
        self.assertFalse(self.db.path.exists())


if __name__ == "__main__":
    unittest.main()
