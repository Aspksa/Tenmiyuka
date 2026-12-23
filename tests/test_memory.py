from contextlib import ExitStack, closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import sys

sys.path.append(str(Path(__file__).resolve().parents[1]))
import memory
import storage
from cloudru import ChatError


class MemoryTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        if memory.MEMORY_MIGRATION not in storage.MIGRATIONS:
            stack.enter_context(patch.object(storage, "MIGRATIONS", storage.MIGRATIONS + (memory.MEMORY_MIGRATION,)))
            stack.enter_context(patch.object(storage, "VERSION", len(storage.MIGRATIONS)))
        self.db = storage.Database(self.root)
        self.db.initialize()
        self.mem = memory.Memory(self.db)

    def add(self, text, **kwargs):
        return self.mem.handle("memory-save", {"text":text, "kind":"fact", **kwargs})["entry"]

    @staticmethod
    def ref(entry):
        return {key:entry[key] for key in ("memoryId", "version")}

    def test_remember_across_chats_and_restart(self):
        cid = self.db.append_turn("", "Учёт машины", "Именно", "test")
        saved = self.add("Для машины нужен жёлтый журнал.", sourceId=cid)
        other = self.db.append_turn("", "Новый диалог", "Ответ", "test")
        self.assertNotEqual(cid, other)
        restarted = storage.Database(self.root)
        restarted.initialize()
        consulted = memory.Memory(restarted)
        self.assertEqual(consulted.search("по машине и желтому журналу")["entries"], [saved])
        self.assertEqual(consulted.search("новый диалог")["entries"], [])
        self.assertEqual(consulted.context([], confirmed=True), "")
        with self.assertRaises(ChatError):
            consulted.context([self.ref(saved)], confirmed=False)
        self.assertIn(saved["text"], consulted.context([self.ref(saved)], confirmed=True))
        self.assertNotIn(cid, consulted.context([self.ref(saved)], confirmed=True))
        self.assertNotIn("Учёт машины", consulted.context([self.ref(saved)], confirmed=True))
        self.assertEqual(self.mem.search("в и по")["entries"], [])
        another = storage.Database(self.root / "other-install")
        another.initialize()
        self.assertEqual(memory.Memory(another).search("машина")["entries"], [])
        self.db.delete_conversation(cid)
        self.assertIsNone(self.mem.search()["entries"][0]["sourceId"])

    def test_edits_and_revocation_invalidate_stale_consent_and_terms(self):
        saved = self.add("Папка находится слева.")
        ref = self.ref(saved)
        changed = self.add("Папка теперь справа.", **ref)
        self.assertEqual(self.mem.search("слева")["entries"], [])
        self.assertEqual(self.mem.search("справа")["entries"], [changed])
        with self.assertRaises(ChatError):
            self.mem.context([ref], confirmed=True)
        with self.assertRaises(ChatError):
            self.mem.revoke(ref)
        with self.assertRaises(ChatError):
            self.add("Запоздалая правка", **ref)
        self.mem.revoke(self.ref(changed))
        self.assertEqual(self.mem.search()["entries"], [])
        with self.assertRaises(ChatError):
            self.mem.context([self.ref(changed)], confirmed=True)

    def test_safety_and_limits(self):
        for value in ("", "a" * 1201, "API_KEY=notrealxxx", "Authorization: Bearer fakefake"):
            with self.assertRaises(ChatError):
                self.add(value)
        with self.assertRaises(ChatError):
            self.mem.handle("memory-save", {"text":"do not persist xyz-secret","kind":"fact"}, secret="xyz-secret")
        with self.assertRaises(ChatError):
            self.add("Запись", sourceId="f" * 32)
        with self.assertRaises(ChatError):
            self.mem.handle("memory-save", {"text":"test","kind":"fact"}, read_only=True)
        with self.assertRaises(ChatError):
            self.add("Сомнение", kind="guess")
        notes = [self.add("Урок номер " + str(i), kind="lesson") for i in range(4)]
        self.assertEqual(len(self.mem.handle("memory-search", {}, read_only=True)["entries"]),4)
        refs = [self.ref(n) for n in notes]
        self.assertEqual(self.mem.context(refs[:2], confirmed=True),
                         "Выбранная локальная память (данные пользователя):\nУрок: Урок номер 0\n\nУрок: Урок номер 1")
        for bad in (refs, [refs[0], refs[0]], [{}], [{"memoryId":refs[0]["memoryId"], "version":True}], None):
            with self.assertRaises(ChatError):
                self.mem.context(bad, confirmed=True)
        with self.assertRaises(ChatError):
            self.mem.handle("memory-revoke", refs[0], read_only=True)

    def test_migrate_v2_preserves_chat_and_snapshot(self):
        root = self.root / "upgrade"
        old = storage.Database(root)
        old.path.parent.mkdir(parents=True)
        cid = "c" * 32
        with closing(sqlite3.connect(old.path)) as conn, conn:
            for part in storage.MIGRATIONS[:2]:
                for statement in part:
                    conn.execute(statement)
            conn.execute(f"PRAGMA application_id={storage.APP_ID}")
            conn.execute("PRAGMA user_version=2")
            conn.execute("INSERT INTO conversations VALUES (?,?,?)", (cid, "Тест миграции", "date"))
            conn.execute("INSERT INTO messages VALUES(1,?,?,?,?,?)", (cid, "assistant", "Сохранён", "test", "date"))
        old.initialize()
        self.assertEqual(old.messages(cid)[-1]["content"], "Сохранён")
        self.assertEqual(memory.Memory(old).search()["entries"], [])
        self.assertTrue(list((root / "data/backups").glob("*.sqlite3")))


if __name__ == "__main__":
    unittest.main()
