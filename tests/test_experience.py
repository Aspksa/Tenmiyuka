from contextlib import ExitStack, closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

import storage
from cloudru import ChatError
from experience import EXPERIENCE_MIGRATION, Experience, record_turn
from memory import Memory


class ExperienceTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        if EXPERIENCE_MIGRATION not in storage.MIGRATIONS:
            stack.enter_context(patch.object(storage, "MIGRATIONS", storage.MIGRATIONS + (EXPERIENCE_MIGRATION,)))
            stack.enter_context(patch.object(storage, "VERSION", len(storage.MIGRATIONS)))
        self.db = storage.Database(self.root)
        self.db.initialize()
        self.x = Experience(self.db)
        self.cid = uuid4().hex

    def turn(self, text, answer="Хорошо.", cid=None, secret=None, repeats=1):
        cid = cid or self.cid
        with self.db._write() as con:
            con.execute("INSERT OR IGNORE INTO conversations VALUES (?,?,?)", (cid, "Источник", "now"))
            old = con.execute("SELECT id,content FROM messages WHERE conversation_id=? AND role='assistant' ORDER BY id DESC LIMIT 1", (cid,)).fetchone()
            insert = "INSERT INTO messages(conversation_id,role,content,model,created_utc) VALUES (?,?,?,'mock','now')"
            uid = con.execute(insert,(cid,"user",text)).lastrowid
            aid = con.execute(insert,(cid,"assistant",answer)).lastrowid
            for _ in range(repeats):
                record_turn(con,cid,uid,aid,text,answer,old,secret=secret)
            return uid, aid

    def entries(self, status="pending", **params):
        return self.x.handle("experience-list", {"status":status, **params})["entries"]

    def test_explicit_types_and_exact_evidence(self):
        u, a = self.turn("Я предпочитаю короткие ответы.", "Завтра проверю отчёт.")
        v, b = self.turn("Вчера я закончил первую главу.", "Открой настройки и проверь список.")
        c, _ = self.turn("Нет, это не сработало!", repeats=2)
        by_kind = {item["kind"]:item for item in self.entries()}
        self.assertEqual(len(self.entries()), 4)
        self.assertEqual(by_kind["preference"]["messageId"], u)
        self.assertEqual(by_kind["event"]["messageId"], v)
        self.assertEqual(by_kind["promise"]["messageId"], a)
        self.assertEqual(by_kind["promise"]["quote"], "Завтра проверю отчёт.")
        self.assertIn("не подтверждено", by_kind["promise"]["text"])
        self.assertEqual((by_kind["feedback"]["messageId"],by_kind["feedback"]["priorMessageId"]), (c,b))
        self.assertEqual(by_kind["feedback"]["priorQuote"], "Открой настройки и проверь список.")
        self.assertTrue(all(x["sourceId"] == self.cid for x in self.entries()))
        self.assertFalse(self.entries(conversationId=uuid4().hex))
        self.assertFalse(Memory(self.db).search()["entries"])

    def test_atomic_accept_dismiss_undo_restart_and_source_deletion(self):
        self.turn("Мне нравятся короткие ответы.")
        self.turn("Мне нравятся короткие ответы.")
        (e,) = self.entries()
        ref = {"experienceId":e["experienceId"]}
        self.x.handle("experience-dismiss", ref)
        self.assertFalse(self.entries())
        self.turn("Мне нравятся короткие ответы.")
        self.assertFalse(self.entries())
        with self.assertRaises(ChatError):
            self.x.handle("experience-accept", ref)
        self.x.handle("experience-restore", ref)
        with self.assertRaises(ChatError):
            self.x.handle("experience-accept", ref, read_only=True)
        self.x.handle("experience-accept", ref)
        self.x.handle("experience-accept", ref)
        restart = storage.Database(self.root)
        restart.initialize()
        (n,) = Memory(restart).search("коротких ответов")["entries"]
        self.assertEqual(n["sourceId"], self.cid)
        self.assertEqual(Experience(restart).handle("experience-list", {"status":"accepted"},read_only=True)["entries"][0]["memoryId"], n["memoryId"])
        with self.assertRaises(ChatError):
            Memory(restart).context([{"memoryId":n["memoryId"], "version":1}])
        Memory(restart).revoke(n)
        self.assertEqual(self.entries("dismissed")[0]["experienceId"], e["experienceId"])
        self.db.delete_conversation(self.cid)
        self.assertFalse(self.entries("dismissed"))
        self.assertFalse(Memory(self.db).search()["entries"])

    def test_false_positives_and_private_content(self):
        for msg in ("Сегодня отвечай короче.", "Я хочу сдать экзамен.", "Завтра закончу главу.", "Если я закончил проект?",
                    "На этот раз кратко.", "«Я люблю кофе».", "В сцене я люблю кофе.", "Я предпочитаю личного врача.",
                    "Мне нравится чай. Мой пароль: abcdef", "Мне нравится чай?", "Пользователь предпочитает чай."):
            self.turn(msg)
        self.turn("Скажи как пример", "Подготовлю отчёт.")
        self.turn("Готово", "Вчера я проверила отчёт.")
        self.turn("Проверишь?", "Возможно, завтра проверю отчёт.")
        self.turn("Мне нравится чай", secret="чай")
        self.turn("Проверишь?", "Проверю отчёт", secret="отчёт")
        self.turn("Помоги", "Используй пароль hello12 для входа.")
        self.turn("Не помогло.")
        self.turn("Помоги", "Открой ссылку с myKeyHere.")
        self.turn("Не помогло.", secret="myKeyHere")
        self.turn("Помоги", "В этой сцене ты играешь персонажа.")
        self.turn("Я люблю кофе.")
        self.turn("Не помогло.", cid=uuid4().hex)
        self.assertEqual(self.entries(), [])

    def test_fiction_cannot_become_real_event_or_promise(self):
        uid, _ = self.turn("В нашей сцене мы танцевали на площади.", "Завтра проверю отчёт.")
        (e,) = self.entries()
        self.assertEqual((e["kind"],e["messageId"]), ("event",uid))
        self.assertIn("Вымышленное событие",e["text"])
        self.x.handle("experience-accept", {"experienceId":e["experienceId"]})
        self.assertIn("только внутри сцены", Memory(self.db).search()["entries"][0]["text"])
        self.turn("В нашей сцене мы танцевали на площади. Мой пароль: abcdef")
        self.assertFalse(self.entries())

    def test_bounded_candidates_and_valid_reference(self):
        with patch("experience._MAX_ROWS", 2):
            for message in ("Я люблю читать.", "Я люблю кофе.", "Я люблю чай."):
                self.turn(message)
        self.assertEqual(len(self.entries()), 2)
        self.assertFalse(any("читать" in e["text"] for e in self.entries()))
        with self.assertRaises(ChatError):
            self.x.handle("experience-accept", {"experienceId":"invalid"})

    def test_upgrading_v5_preserves_private_old_turn_without_mining(self):
        db = storage.Database(self.root / "old")
        db.path.parent.mkdir(parents=True)
        with closing(sqlite3.connect(db.path)) as conn:
            for migration in storage.MIGRATIONS[:5]:
                for statement in migration:
                    conn.execute(statement)
            conn.execute("PRAGMA user_version=5")
            conn.execute(f"PRAGMA application_id={storage.APP_ID}")
            conn.execute("INSERT INTO conversations VALUES(?,'Old','now')", (self.cid,))
            conn.execute("INSERT INTO messages(conversation_id,role,content,model,created_utc) VALUES (?,'user','Я предпочитаю короткие ответы.','old','then')", (self.cid,))
            conn.commit()
        db.initialize()
        self.assertEqual(len(db.messages(self.cid)), 1)
        self.assertFalse(Experience(db).handle("experience-list", {})["entries"])
        self.assertEqual(len(list((db.path.parent / "backups").glob("*.sqlite3"))), 1)


if __name__ == "__main__":
    unittest.main()
