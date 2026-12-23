"""Integration with real local SQLite; no model, paid call, or network."""
from pathlib import Path
import tempfile
import unittest

from cloudru import ChatError
from dialogue_context import context_hint
from experience import Experience
from memory import Memory
from memory_ledger import LEDGER_MIGRATION, view
from storage import Database


class MemoryLedger(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.db=Database(self.root);self.db.initialize()
        self.notes=Memory(self.db);self.x=Experience(self.db)

    def put(self,user,reply="Хорошо.",cid=""):
        return self.db.append_turn(cid,user,reply,"mock")

    def get(self,cid,status="pending"):
        return self.x.handle("experience-list",{"status":status,"conversationId":cid})["entries"]

    def accept(self,e,**extra):
        return self.x.handle("experience-accept",{"experienceId":e["experienceId"],**extra})["entry"]

    def test_metadata_only_versions_tombstone_and_private_filter(self):
        n=self.notes.save({"text":"Берёза на опушке.","kind":"fact"})["entry"]
        n=self.notes.save({**n,"text":"Птица на опушке."})["entry"]
        rows=view(self.db)["entries"]
        self.assertEqual([(r["action"],r["version"],r["current"]) for r in rows],[("changed",2,True),("created",1,False)])
        self.assertEqual((rows[0]["text"],rows[0]["evidence"]),("Птица на опушке.","author_confirmed"))
        self.assertIsNone(rows[1]["text"])
        restarted=Database(self.root)
        self.assertEqual(rows,view(restarted)["entries"])
        self.assertIsNone(view(restarted,secret="Птица")["entries"][0]["text"])
        self.notes.revoke(n)
        rows=view(self.db)["entries"]
        self.assertEqual(rows[0]["action"],"revoked")
        self.assertTrue(all(not r["text"] and not r["sourceTitle"] for r in rows))
        with self.db._connect() as con:
            self.assertNotIn("опушке",str(con.execute("SELECT * FROM memory_versions").fetchall()))

    def test_deleted_or_edited_source_is_not_active_evidence(self):
        cid=self.put("Я люблю кофе.")
        (e,)=self.get(cid)
        self.accept(e)
        with self.db._write() as con:
            con.execute("UPDATE messages SET content='Я люблю музыку' WHERE id=?",(e["messageId"],))
        rows=view(self.db)["entries"]
        self.assertEqual(len(rows),2)
        row=rows[0];self.assertTrue(row["current"]);self.assertFalse(rows[1]["current"])
        self.assertTrue(all(r["text"] is None for r in rows));self.assertIn("изменён",row["warning"])
        self.db.delete_conversation(cid)
        row=view(self.db)["entries"][0]
        self.assertFalse(row["sourceTitle"]);self.assertIsNone(row["text"]);self.assertIn("удалён",row["warning"])
        cid=self.put("Сегодня я сдал экзамен.")
        (e,)=self.get(cid)
        with self.db._write() as con: con.execute("UPDATE messages SET content='Не сдал.' WHERE id=?",(e["messageId"],))
        with self.assertRaises(ChatError):self.accept(e)

    def test_old_project_fact_is_flagged_for_review_not_rewritten(self):
        cid=self.put("В проекте Тэнмиюка файл запуска: RUN.bat.")
        (e,)=self.get(cid)
        self.accept(e)
        with self.db._write() as con:
            con.execute("UPDATE messages SET created_utc='2020-01-01T00:00:00+00:00' WHERE id=?",(e["messageId"],))
        current=view(self.db)["entries"][0]
        self.assertIn("90 дней",current["warning"])
        self.assertIn("RUN.bat",current["text"])

    def test_repeated_receipts_and_explicit_knowledge_conflict_are_scoped(self):
        a="В проекте Тэнмиюка файл запуска: RUN.bat."
        cid=self.put(a)
        self.put(a,cid=cid);self.put(a.upper(),cid=cid)
        (e,)=self.get(cid)
        self.assertEqual((e["category"],e["evidence"],e["evidenceCount"]),("knowledge","unconfirmed",3))
        self.assertEqual(len({r["messageId"] for r in e["evidenceSources"]}),3)
        self.assertFalse(view(self.db)["entries"])
        self.accept(e);self.put(a.upper(),cid=cid)
        self.assertEqual(self.get(cid,"accepted")[0]["evidenceCount"],4)
        other=self.put("В проекте Mizuyori файл запуска: run.bat.")
        self.assertIsNone(self.get(other)[0]["replacement"])
        revised="Теперь в проекте Tenmiyuka файл запуска: START.bat."
        self.put(revised,cid=cid)
        (new,)=self.get(cid)
        old=new["replacement"];self.assertEqual(old["quote"],a)
        with self.assertRaises(ChatError):self.accept(new)
        self.accept(new,replace={key:old[key] for key in ("memoryId","version")})
        self.assertIn(revised,view(self.db)["entries"][0]["text"])
        self.assertNotIn("RUN.bat",str([r["text"] for r in view(self.db)["entries"]]))
        for wrong in ("Запусти RUN.bat.","Если в проекте Тэнмиюка файл запуска: run.bat?",
                      "В проекте Тэнмиюка файл запуска: run.bat && cmd.exe"):
            self.assertFalse(self.get(self.put(wrong)))

    def test_classification_separates_fiction_style_and_model_promise(self):
        example="Для меня важно: в нашей сцене мы танцевали на площади."
        cid=self.put(example)
        (e,)=self.get(cid);self.assertEqual((e["importance"],e["detail"]),("important","scene"))
        self.accept(e)
        row=view(self.db)["entries"][0]
        self.assertEqual((row["category"],row["evidence"],row["observedAt"]),("event","confirmed_fiction",e["observedAt"]))
        cid=self.put("Как мне начать?","С чего начнём? С чего начнём?")
        self.put("Ты опять повторила вопрос.",cid=cid)
        (s,)=self.get(cid);self.assertEqual((s["detail"],s["category"]),("style-error","lesson"))
        self.assertIsNotNone(s["priorMessageId"]);self.assertNotIn("начнём",s["text"]);self.assertIsNone(s["priorQuote"])
        self.assertFalse(self.get(self.put("Ты опять повторила вопрос.")))
        cid=self.put("Справишься?","Завтра проверю отчёт.")
        (e,)=self.get(cid)
        self.assertEqual(e["evidence"],"model_statement")
        self.accept(e)
        self.assertIn("не выполнение",view(self.db)["entries"][0]["warning"])
        self.assertIn("открытой теме",context_hint("Что мы пока не решили?"))
        self.assertNotIn("открытой теме",context_hint("Хочу отдохнуть."))
        self.assertIn("форме предыдущего",context_hint("Ты ответила слишком официально."))

    def test_real_migration_backfills_baseline_without_historical_prose(self):
        import storage
        from unittest.mock import patch
        db=Database(self.root/"old")
        before=storage.MIGRATIONS[:storage.MIGRATIONS.index(LEDGER_MIGRATION)]
        with patch.object(storage,"MIGRATIONS",before),patch.object(storage,"VERSION",len(before)),patch.object(storage.Database,"_state",return_value={}):
            db.initialize()
            mem=Memory(db)
            n=mem.save({"text":"старое значение","kind":"fact"})["entry"]
            mem.save({**n,"text":"новое значение"})
        db.initialize()
        (r,)=view(db)["entries"]
        self.assertEqual((r["action"],r["version"],r["text"]),("baseline",2,"новое значение"))
        self.assertNotIn("старое значение",str(r))
