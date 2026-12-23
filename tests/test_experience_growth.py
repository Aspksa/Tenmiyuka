"""Evidence-based growth is local, scoped to the source, reversible and opt-in."""
from pathlib import Path
import tempfile
import unittest

from cloudru import ChatError
from experience import Experience
from memory import Memory
from storage import Database


class GrowthTests(unittest.TestCase):
    def setUp(self):
        work=tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root=Path(work.name)
        self.db=Database(self.root)
        self.db.initialize()
        self.x=Experience(self.db)
        self.mem=Memory(self.db)

    def put(self,user,reply="Поняла.",cid=""):
        return self.db.append_turn(cid,user,reply,"mock")

    def entries(self,status="pending",**filters):
        return self.x.handle("experience-list",{"status":status,**filters})["entries"]

    def do(self,action,e,**extra):
        return self.x.handle("experience-"+action, {"experienceId":e["experienceId"],**extra})["entry"]

    def test_feedback_identifies_exact_outcome_not_a_like(self):
        cid=self.put("Как посмотреть журнал?", "Открой журнал.")
        self.put("Мне нравится ответ.",cid=cid)
        self.assertFalse(self.entries())
        self.put("Повтори", "Открой журнал.",cid)
        self.put("Это помогло!",cid=cid)
        (e,)=self.entries()
        self.assertEqual((e["detail"],e["priorQuote"]),("success","Открой журнал."))
        self.assertIn("помогло",e["text"])
        self.assertFalse(self.mem.search()["entries"])
        self.put("Скопируй ответ", "Сервер готов.",cid=cid)
        self.put("Сработало.",cid=cid)
        self.assertEqual(len(self.entries()),1)  # previous reply was not advice
        self.do("accept",e)
        self.assertEqual(self.mem.search()["entries"][0]["kind"],"lesson")

    def test_delayed_outcome_unique_actual_advice_only(self):
        cid=self.put("Что дальше?", "Перезапусти программу.")
        self.put("Спасибо", "Пожалуйста.",cid)
        self.put("Я перезапустил программу и это помогло.",cid=cid)
        (e,)=self.entries()
        self.assertEqual(e["detail"],"success")
        self.assertEqual(e["priorQuote"],"Перезапусти программу.")
        self.assertLess(e["priorMessageId"],e["messageId"]-1)
        self.put("И ещё?", "Попробуй перезапустить программу.",cid)
        self.put("Я перезапустил программу и это не помогло.",cid=cid)
        self.assertEqual(len(self.entries()),1)  # two matching tips; no invented attribution
        other=self.put("Без совета", "Да.")
        self.put("Я перезапустил программу и это помогло.",cid=other)
        self.assertFalse(self.entries(conversationId=other))
        third=self.put("Как?", "Открой журнал.")
        for _ in range(6): self.put("Хорошо",cid=third)
        self.put("Я открыл журнал и помогло.",cid=third)
        self.assertFalse(self.entries(conversationId=third))

    def test_jokes_reported_events_and_open_topics(self):
        cid=self.put("Давай вернёмся к главе завтра.", "Государственный чай повышенной крепости.")
        self.put("Это теперь наша шутка.",cid=cid)
        self.put("Это важный момент: я закончил первую главу.",cid=cid)
        self.put("Важный момент: я хочу написать главу.",cid=cid)
        self.put("Наша шутка: мой пароль abcdef.",cid=cid)
        self.put("Наша шутка: горячий медицинский диагноз.",cid=cid)
        kinds={e["detail"]:e for e in self.entries()}
        self.assertEqual(set(kinds),{"joke","moment","topic"})
        self.assertEqual(kinds["joke"]["priorQuote"],"Государственный чай повышенной крепости.")
        self.assertIsNotNone(kinds["joke"]["priorMessageId"])
        self.assertEqual(self.entries("open"),[kinds["topic"]])
        self.assertTrue(self.do("close",kinds["topic"])["closed"])
        self.assertFalse(self.entries("open"))
        self.do("reopen",kinds["topic"])
        self.assertEqual(self.entries("open")[0]["closed"],False)
        self.assertFalse(self.mem.search()["entries"])
        self.db.delete_conversation(cid)
        self.assertFalse(self.entries())
        self.assertFalse(self.entries("open"))

    def test_revisions_exact_ownership_retains_historical_source(self):
        first=self.put("Я люблю короткие ответы.")
        old=self.do("accept",self.entries()[0])
        base=self.mem.search()["entries"][0]
        self.mem.save({"kind":"fact","text":"В описании: короткие ответы."})
        second=self.put("Теперь мне нравятся подробные ответы.")
        change=self.entries()[0]
        ref={k:change["replacement"][k] for k in ("memoryId","version")}
        self.assertEqual(base["text"],change["replacement"]["text"])
        with self.assertRaises(ChatError): self.do("accept",change)
        with self.assertRaises(ChatError): self.do("accept",change,replace={**ref,"version":True})
        saved=self.do("accept",change,replace=ref)
        self.assertEqual(saved["memoryId"],base["memoryId"])
        self.assertEqual(len(self.mem.search()["entries"]),2)
        new=self.mem.search("подробные")["entries"][0]
        self.assertEqual((new["version"],new["sourceId"]),(2,second))
        with self.assertRaises(ChatError): self.mem.context([ref],confirmed=True)
        self.x=Experience(Database(self.root))
        archived=self.entries("accepted",conversationId=first)[0]
        self.assertEqual((archived["superseded"],archived["memoryId"],archived["quote"]),
                         (True,None,old["quote"]))
        self.db.delete_conversation(first)
        self.assertEqual(self.mem.search("подробные")["entries"][0]["memoryId"],base["memoryId"])

    def test_user_edited_note_is_never_overwritten(self):
        self.put("Мне нравится светлая тема.")  # non-matching form deliberately optional
        self.put("Я люблю светлую тему.")
        self.do("accept",self.entries()[0])
        self.put("Теперь я люблю тёмную тему.")
        change=self.entries()[0]
        target=change["replacement"]
        ref={k:target[k] for k in ("memoryId","version")}
        self.mem.save({**ref,"kind":"fact","text":"Исправлено вручную."})
        current=self.entries()[0]
        self.assertFalse(current["replacement"]["valid"])
        self.assertIsNone(current["replacement"]["text"])
        with self.assertRaises(ChatError): self.do("accept",change,replace=ref)
        self.assertEqual(self.mem.search()["entries"][0]["text"],"Исправлено вручную.")
        self.assertEqual(len(self.mem.search()["entries"]),1)

    def test_legacy_conflict_cannot_create_a_third_preference(self):
        cid=self.put("Я люблю короткие ответы.")
        self.do("accept",self.entries()[0])
        self.put("Мне нравятся короткие ответы.",cid=cid)
        self.assertFalse(self.entries())
        other=self.put("Я люблю подробные ответы.")
        candidate=self.entries()[0]
        # Simulate another historical v6 accepted note with no slot dedup.
        manual=self.mem.save({"kind":"fact","text":candidate["text"],"sourceId":other})["entry"]
        with self.db._write() as con:
            con.execute("UPDATE experience_candidates SET status='accepted',memory_id=?,target_id=NULL,target_version=NULL WHERE id=?",
                        (manual["memoryId"],candidate["experienceId"]))
        self.put("Теперь я предпочитаю короткие ответы.",cid=other)
        (ambiguous,)=self.entries()
        self.assertIsNone(ambiguous["replacement"])
        with self.assertRaises(ChatError):
            self.do("accept",ambiguous)
        self.assertEqual(len(self.mem.search()["entries"]),2)

    def test_close_reopen_does_not_overwrite_independent_edit(self):
        cid=self.put("Проверишь?", "Завтра проверю отчёт.")
        e=self.do("accept",self.entries("open")[0])
        old=self.mem.search()["entries"][0]
        self.do("close",e)
        closed=self.mem.search()["entries"][0]
        self.assertIn("не подтверждение выполнения",closed["text"])
        self.assertGreater(closed["version"],old["version"])
        with self.assertRaises(ChatError): self.mem.context([old],confirmed=True)
        self.mem.save({**closed,"text":"Моя отдельная пометка."})
        self.do("reopen",e)
        self.assertEqual(self.mem.search()["entries"][0]["text"],"Моя отдельная пометка.")
        self.db.delete_conversation(cid)
        self.assertFalse(self.entries("open"))

if __name__=="__main__":
    unittest.main()
