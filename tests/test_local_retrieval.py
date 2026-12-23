"""Local hybrid archive index: evidence, bounded reads, source and consent lifecycle."""
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import conversation_recall as cr
import storage
from cloudru import ChatError
from experience import Experience
from local_retrieval import mark_index_pending, repair_pending
from memory import Memory


class RetrievalTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.db=storage.Database(self.root);self.db.initialize()
        self.r=cr.Recall(self.db);self.mem=Memory(self.db)
    def turn(self,phrase,answer="Записали обсуждение.",cid=""):
        return self.db.append_turn(cid,phrase,answer,"test")
    def note(self,text):
        return self.mem.save({"kind":"fact","text":text})["entry"]

    def test_concept_match_rank_literal_above_newer_related_note_and_thread(self):
        direct=self.note("Ремонт автомобиля закончен.")
        related=self.note("На ремонт машины записались.")
        self.note("Нравятся машины.")
        self.assertEqual(self.r.preview("Ремонт автомобиля")["memories"],[direct,related])
        self.assertEqual(self.mem.search("ремонт автомобиля")["entries"][0],direct)
        old=self.turn("Ремонт автомобиля.")
        for i in range(25): self.turn("Другая запись "+str(i))
        latest=self.turn("Сколько занял ремонт машины?")
        local=self.r.search_history("ремонт автомобиля")["turns"]
        self.assertEqual([(t["conversationId"],t["matchType"]) for t in local],[(old,"lexical"),(latest,"related")])
        self.assertNotIn("digest",local[0])
        self.assertFalse(self.r.preview("Ремонт автомобиля")["turns"])
        other=cr.Recall(storage.Database(self.root))
        one=other.preview("Вспомни наш разговор про ремонт автомобиля",latest)["turns"][0]
        self.assertEqual(one["conversationId"],old)
        with self.assertRaises(ChatError): other.context([one],latest,False)
        self.assertEqual(other.context([one],latest,True),one["text"])
        self.db.delete_conversation(old)
        with self.assertRaises(ChatError): other.context([one],latest,True)

    def test_sensitive_long_sources_and_unconfirmed_observations(self):
        self.note("Пароль от машины abcdef.")
        self.assertFalse(self.r.preview("автомобиль")["memories"])
        cid=self.turn("Мне нравится чай.")
        self.assertTrue(Experience(self.db).handle("experience-list",{"conversationId":cid})["entries"])
        self.assertFalse(self.r.preview("чай")["memories"])
        short=self.turn("Ремонт автомобиля шёл сутки.")
        private=self.turn("Ремонт автомобиля: test@example.com")
        self.turn("Ремонт автомобиля с приватным материалом.")
        long=self.turn("Исходный вопрос","Подробности. "*170+"Уточнили ремонт автомобиля после поездки.")
        results=self.r.search_history("ремонт автомобиля",secret="приватным")["turns"]
        self.assertEqual({i["conversationId"] for i in results},{short,long})
        hit=next(i for i in results if i["conversationId"]==long)
        self.assertTrue(hit["excerpt"])
        self.assertIn("сокращено",hit["text"]);self.assertIn("ремонт автомобиля",hit["text"])
        self.assertNotIn("Подробности. "*60,hit["text"])
        self.assertNotIn(private,[i["conversationId"] for i in results])
        auto=self.r.preview("Найди в переписке ремонт автомобиля",secret="приватным")["turns"]
        self.assertEqual([x["conversationId"] for x in auto],[short])

    def test_fiction_separate_from_real_and_scene_chronology(self):
        f=self.turn("В нашей сцене мы обнялись.","Конец главы.")
        e=Experience(self.db)
        one=e.handle("experience-list",{"conversationId":f})["entries"][0]
        self.assertFalse(self.r.preview("Наши сцены")["memories"])
        e.handle("experience-accept",{"experienceId":one["experienceId"]})
        self.assertFalse(self.r.preview("Обнялись")["memories"])
        self.assertFalse(self.r.preview("Вспомни наш разговор про обнялись")["turns"])
        seen=self.r.search_history("обнялись")["turns"][0]
        self.assertEqual(seen["sourceType"],"scene")
        self.assertIn("Вымышленная сцена",seen["text"])
        self.turn("В нашей сцене мы танцевали.",cid=f)
        two=e.handle("experience-list",{"conversationId":f})["entries"][0]
        e.handle("experience-accept",{"experienceId":two["experienceId"]})
        chronology=self.r.preview("Что было в наших сценах?")["memories"]
        self.assertEqual([x["text"] for x in chronology],[one["text"],two["text"]])

    def test_real_v7_backfill_and_bounded_candidate_rendering(self):
        db=storage.Database(self.root/"old");db.path.parent.mkdir(parents=True)
        cid="a"*32
        with closing(sqlite3.connect(db.path)) as c:
            for migration in storage.MIGRATIONS[:7]:
                for statement in migration: c.execute(statement)
            c.execute("PRAGMA user_version=7");c.execute(f"PRAGMA application_id={storage.APP_ID}")
            c.execute("INSERT INTO conversations VALUES (?,'До обновления','now')",(cid,))
            for i in range(121):
                for role,content in (("user","Старинный дневник" if i==0 else "Общая тема"),("assistant","Открыли архив.")):
                    c.execute("INSERT INTO messages(conversation_id,role,content,model,created_utc) VALUES (?,?,?,'m','2026-01-02T03:04:05.000+00:00')",(cid,role,content))
            c.commit()
        db.initialize()
        with patch.object(cr,"_local_turn",wraps=cr._local_turn) as render:
            hit=cr.Recall(db).search_history("старинный дневник")
            self.assertEqual(len(hit["turns"]),1);self.assertEqual(render.call_count,1)
            common=cr.Recall(db).search_history("общая тема")
            self.assertEqual(len(common["turns"]),10);self.assertTrue(common["more"])
            self.assertLessEqual(render.call_count,13)
        self.assertEqual(len(cr.Recall(db).search_history("2026-01-02 Старинный дневник")["turns"]),1)
        self.assertFalse(cr.Recall(db).search_history("2026-01-03 Старинный дневник")["turns"])
        with db._write() as c:
            c.execute("DELETE FROM history_pair_index WHERE answer_id=2")
            mark_index_pending(c,1,2);repair_pending(c)
        self.assertEqual(len(cr.Recall(db).search_history("старинный дневник")["turns"]),1)
        db.delete_conversation(cid)
        self.assertFalse(cr.Recall(db).search_history("старинный дневник")["turns"])
        with db._connect() as c: self.assertEqual(c.execute("SELECT COUNT(*) FROM history_term_index").fetchone()[0],0)


if __name__=="__main__":
    unittest.main()
