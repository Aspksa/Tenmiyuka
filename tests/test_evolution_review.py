"""Verifiable review from committed, synthetic local exchanges. No provider."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cloudru import ChatError
from experience import Experience, _slot
from lesson_review import EVOLUTION_MIGRATION,evolution_view
from memory import Memory
from storage import Database


class LocalEvolutionTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
        self.db=Database(self.root);self.db.initialize()
        self.x=Experience(self.db);self.m=Memory(self.db)

    def put(self,question,answer="Хорошо.",cid="",refs=(),model="demo/a",**kw):
        return self.db.append_turn(cid,question,answer,model,lesson_refs=refs,**kw)

    def accept(self,phrase,cid=""):
        c=self.put(phrase,cid=cid)
        item=next(e for e in self.x.handle("experience-list",{"conversationId":c})["entries"] if e["quote"]==phrase)
        result=self.x.handle("experience-accept",{"experienceId":item["experienceId"]})["entry"]
        return {"memoryId":result["memoryId"],"version":1}

    def view(self,cid="",**kw): return evolution_view(self.db,cid,**kw)

    def test_explicit_repeated_corrections_are_reversible_proposals(self):
        issue="Ты задала сразу несколько вопросов."
        c=self.put("Расскажи о музыке.","С чего начать? Есть время?")
        self.put(issue,cid=c)
        self.assertFalse(self.view()["patterns"])
        self.put("Поговорим?","О книгах? О музыке?",cid=c)
        self.put(issue,cid=c)
        g,=self.view(c)["patterns"]
        self.assertEqual((g["state"],g["count"],_slot(g["suggestion"])),("candidate",2,("question-count","one")))
        self.assertEqual(self.m.search()["entries"],[])
        self.assertEqual(self.view()["branches"]["understanding"],1)
        self.assertNotIn("Расскажи о музыке",str(g))
        self.accept(g["suggestion"]) # separate intentional review, different thread
        self.assertEqual(self.view(c)["patterns"][0]["state"],"review")
        source=g["sources"][0]
        self.x.handle("experience-dismiss",{"experienceId":source["experienceId"]})
        self.assertFalse(self.view()["patterns"])
        self.x.handle("experience-restore",{"experienceId":source["experienceId"]})
        self.assertTrue(self.view()["patterns"])
        with self.db._write() as con:con.execute("UPDATE messages SET content='Другая реплика.' WHERE id=?",(source["priorMessageId"],))
        self.assertFalse(self.view()["patterns"])

    def test_private_conversation_label_does_not_create_growth_priority(self):
        c=self.put("Обсудим книги?","Кто? Что?")
        self.put("Ты задала сразу несколько вопросов.",cid=c)
        self.put("Обсудим музыку?","Кто? Что?",cid=c)
        self.put("Ты опять задала сразу несколько вопросов.",cid=c)
        self.assertTrue(self.view(c)["patterns"])
        with self.db._write() as con:con.execute("UPDATE conversations SET title='Мой секретный пароль' WHERE id=?",(c,))
        v=self.view(c)
        self.assertFalse(v["patterns"])
        self.assertFalse(v["assessment"]["nextSteps"])

    def test_measured_baseline_requires_identical_question_version_model_thread(self):
        ref=self.accept("Задавай один вопрос за раз.")
        q="Как начать разговор?"
        c=self.put(q,"Кто? Когда?");self.put("Не тот же запрос?","Как? Когда?",cid=c)
        self.put(q,"Модель другая?",cid=c,model="demo/b")
        self.put(q,"Что ты выбрал?",cid=c,refs=[ref])
        self.put(q,"Ждёшь? Волнуешься?",cid=c,refs=[ref]);self.put(q,"Чай? Кофе?",cid=c,refs=[ref])
        self.put(q,"Поговорим?",cid=c,refs=[ref],model="demo/b")
        other=self.put(q,"Другая тема?")
        self.assertFalse(self.view(other)["trials"])
        groups={e["model"]:e for e in self.view(c)["trials"]};a,b=groups["demo/a"],groups["demo/b"]
        self.assertEqual((a["before"]["checked"],a["before"]["exceeded"],a["after"]["checked"],a["after"]["exceeded"]),(1,1,3,2))
        self.assertTrue(a["review"]);self.assertFalse(b["review"])
        self.assertEqual((b["before"]["checked"],b["before"]["met"],b["after"]["met"]),(1,1,1))
        self.assertEqual(a["version"],1)
        self.assertNotIn("Волнуешься",str(groups));self.assertNotIn("Как начать разговор",str(groups))
        db2=Database(self.root);db2.initialize();self.assertEqual(evolution_view(db2,c)["trials"],self.view(c)["trials"])
        self.m.save(dict(kind="lesson",text="Другой подход.",**ref))
        self.assertFalse(self.view(c)["trials"])

    def test_likes_are_not_success_and_failed_outcomes_only_flag_for_review(self):
        n=self.m.save(dict(kind="lesson",text="Проверь один источник."))["entry"]
        ref={k:n[k] for k in ("memoryId","version")};q="Как проверить программу?"
        c=self.put(q,"Открой журнал.")
        self.put("Мне понравился ответ.",cid=c)
        for response in ("Сработало!","Не помогло.","Это не сработало!"):
            self.put(q,"Открой журнал.",cid=c,refs=[ref]);self.put(response,cid=c)
        group,=self.view(c)["trials"]
        self.assertEqual((group["before"]["liked"],group["before"]["success"],group["before"]["checked"]),(1,0,0))
        self.assertEqual((group["after"]["success"],group["after"]["failure"],group["after"]["samples"]),(1,2,3))
        self.assertTrue(group["review"]);self.assertEqual(self.view(c)["branches"]["wisdom"],3)
        self.assertEqual(self.m.search()["entries"],[n]) # never revoked/silently rewritten
        with self.db._write() as con:con.execute("DELETE FROM messages WHERE id=?",(group["sources"][0]["feedbackId"],))
        group,=self.view(c)["trials"];self.assertFalse(group["review"]);self.assertEqual(group["after"]["failure"],1)
        self.m.revoke(ref);self.assertFalse(self.view(c)["trials"])

    def test_fiction_secrets_unmeasured_branch_counts_and_scope(self):
        c=self.put("В нашей сцене мы в саду.","Королева смотрит на скамейку.")
        self.assertEqual(self.view(c)["scanned"],0)
        c=self.put("Проверь журнал.","Мой пароль: вымысел.")
        self.assertEqual(self.view(c)["scanned"],0)
        c=self.put("Что с журналом?","Ключ XW87.",secret="XW87")
        self.assertEqual(self.view(c)["scanned"],0)
        self.put("Хорошая шутка!","Ха-ха.");self.assertEqual(self.view()["branches"]["humor"],0)
        self.accept("Наша шутка: государственный чай.")
        self.assertEqual(self.view()["branches"]["humor"],1)
        self.accept("По замыслу Тэнмиюка предпочитает чай.")
        self.assertEqual(self.view()["branches"]["character"],1)
        self.assertEqual(self.view(c)["branches"],dict(character=0,understanding=0,humor=0,wisdom=0))
        with self.assertRaises(ChatError):self.view("not-a-thread")
        # No raw user/model text columns in reflection metadata and no DB writes on review.
        with self.db._connect() as con:
            self.assertNotIn("content",{r[1] for r in con.execute("PRAGMA table_info(reflection_turns)")})
        self.db.delete_conversation(c);self.assertEqual(self.view(c)["scanned"],0)

    def test_upgrade_does_not_invent_baseline_from_archive(self):
        import storage
        with TemporaryDirectory() as work:
            db=Database(Path(work));old=storage.MIGRATIONS[:storage.MIGRATIONS.index(EVOLUTION_MIGRATION)]
            with patch.object(storage,"MIGRATIONS",old),patch.object(storage,"VERSION",len(old)),patch.object(db,"_state",return_value={}):
                db.initialize()
                # Pre-existing completed archive, stopped before the new schema existed.
                with db._write() as con:
                    cid="f"*32;stamp="2026-03-01T00:00:00.000+00:00"
                    con.execute("INSERT INTO conversations VALUES(?,?,?)",(cid,"Прежний чат",stamp))
                    for role,val in (("user","С чего начать?"),("assistant","Когда? Где?")):
                        con.execute("INSERT INTO messages(conversation_id,role,content,model,created_utc) VALUES(?,?,?,?,?)",(cid,role,val,"local/model",stamp))
            db.initialize();self.assertEqual(evolution_view(db)["scanned"],0)
            self.assertEqual(len(db.messages(cid)),2)
            db.append_turn(cid,"Теперь что?","Посмотри.", "local/model")
            self.assertEqual(evolution_view(db)["scanned"],1)


if __name__=="__main__":unittest.main()
