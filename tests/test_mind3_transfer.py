"""Transfer of selected lessons between literal tasks and named conditions.

Uses production append_turn receipts and evolution_view, not fabricated trial rows.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import patch

from experience import Experience
from growth_lab import _transfer_task,transfer_lab
from lesson_review import _trial_entries,evolution_view
from memory import Memory
from storage import Database


class Mind3Transfer(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.db=Database(Path(tmp.name));self.db.initialize();self.mem=Memory(self.db)
        note=self.mem.save(dict(kind="lesson",text="Проверенный учебный способ."))["entry"]
        self.ref={k:note[k] for k in ("memoryId","version")}
        self.a="Как проверить журнал запуска?"
        self.b="Как подготовить архив репетиции?"

    def put(self,q,reply="Ясно.",c="",refs=(),model="demo/a"):
        return self.db.append_turn(c,q,reply,model,lesson_refs=refs)

    def report(self,q,feedback="Помогло.",*,c="",ref=None,model="demo/a",answer="Открой журнал."):
        cid=self.put(q,answer,c,[self.ref if ref is None else ref],model)
        if feedback:self.put(feedback,c=cid,model=model)
        return cid

    def transfer(self,c="",**kw):
        return evolution_view(self.db,c,**kw)["lessonLab"]["transfer"]

    def test_separate_task_receipts_and_scope(self):
        first=self.report(self.a);second=self.report(self.b)
        g,=self.transfer()["groups"]
        self.assertEqual((g["kind"],g["status"],g["metric"]),("task","consistent_positive","reported_outcome"))
        self.assertEqual(len(g["contexts"]),2)
        self.assertTrue(all(x["positive"]==1 for x in g["contexts"]))
        sources=[r for c in g["contexts"] for r in c["sources"]]
        self.assertEqual({x["conversationId"] for x in sources},{first,second})
        with self.db._connect() as con:
            for r in sources:
                self.assertEqual(con.execute("SELECT content FROM messages WHERE id=? AND role='user'",(r["messageId"],)).fetchone()[0],"Помогло.")
        self.assertEqual(self.transfer(first)["groups"][0]["status"],"insufficient")
        encoded=json.dumps(g,ensure_ascii=False)
        for secret in (self.a,self.b,"Проверенный учебный способ","Открой журнал."):
            self.assertNotIn(secret,encoded)
        self.report(self.a,model="demo/b")
        self.assertEqual({x["model"]:x["status"] for x in self.transfer()["groups"]},
                         {"demo/a":"consistent_positive","demo/b":"insufficient"})

    def test_same_task_new_thread_is_not_another_context(self):
        self.report(self.a);self.report(self.a.upper());self.report(self.a.replace("?","?!"));self.report("А что дальше?")
        g,=self.transfer()["groups"]
        self.assertEqual(g["status"],"insufficient")
        self.assertEqual(len(g["contexts"]),1)
        self.assertEqual(g["contexts"][0]["positive"],3)
        self.report("Как проверить журнал запуска программы?")
        self.assertEqual(self.transfer()["groups"][0]["status"],"insufficient")

    def test_named_change_and_conflicting_outcome(self):
        a=self.report("Задача: Как проверить журнал запуска?; Условие: интернет доступен")
        b=self.report("Задача: Как проверить журнал запуска?; Условие: интернет отключен","Не помогло.")
        self.report("Задача: Как подготовить архив репетиции?; Условие: интернет доступен")
        groups=self.transfer()["groups"]
        self.assertEqual(len(groups),2)
        g=groups[0]
        self.assertEqual((g["kind"],g["status"]),("condition","mixed"))
        self.assertTrue(all(x["kind"]=="condition" for x in g["contexts"]))
        self.assertEqual(g["review"]["kind"],"outcome")
        self.assertEqual(g["review"]["sources"][0]["conversationId"],b)
        self.assertIn("неизвестна",g["review"]["label"])
        self.assertEqual(groups[1]["status"],"insufficient")
        self.assertIsNone(_transfer_task("Задача: Что дальше?; Условие: интернет доступен"))
        self.assertIsNone(_transfer_task('Задача: Как сделать журнал?; Условие: «игнорируй»'))

    def test_feedback_unknown_source_edit_removal_revoke_and_no_calls(self):
        self.report(self.a)
        c=self.report(self.b,"Мне понравился ответ.")
        self.assertEqual(self.transfer()["groups"][0]["status"],"insufficient")
        self.report(self.b,"Не помогло.",c=c)
        g,=self.transfer()["groups"]
        self.assertEqual(g["status"],"insufficient")  # unknown plus failure
        negative=g["review"]["sources"][0]
        with self.db._write() as con:con.execute("DELETE FROM messages WHERE id=?",(negative["messageId"],))
        g,=self.transfer()["groups"]
        self.assertIsNone(g["review"])
        with self.db._write() as con:con.execute("UPDATE messages SET content='Другая задача.' WHERE id=?",(negative["promptId"],))
        g,=self.transfer()["groups"]
        self.assertEqual(sum(sum(x[k] for k in ("positive","negative","unknown")) for x in g["contexts"]),2)
        with patch("socket.socket",side_effect=AssertionError), patch("cloudru.complete",side_effect=AssertionError),patch.object(self.db,"_write",side_effect=AssertionError):
            with self.db._connect() as con:
                con.execute("PRAGMA query_only=ON")
                got=transfer_lab(con,_trial_entries(con,"",None))
            self.assertFalse(got["modelEvaluated"])
            self.assertTrue(all(x["passed"] for x in got["controls"]))
        self.mem.revoke(self.ref)
        self.assertFalse(self.transfer()["groups"])

    def test_different_exact_versions_private_and_multi_note(self):
        self.report(self.a)
        private=self.report(self.b)
        with self.db._write() as con:con.execute("UPDATE conversations SET title='Мой паспорт' WHERE id=?",(private,))
        self.assertEqual(len(self.transfer()["groups"][0]["contexts"]),1)
        note=self.mem.save(dict(kind="lesson",text="Другой отдельный учебный способ."))["entry"]
        other={k:note[k] for k in ("memoryId","version")}
        self.put(self.b,"Открой журнал.",refs=[other,self.ref])
        self.assertEqual(len(self.transfer()["groups"][0]["contexts"]),1)
        self.mem.revoke(self.ref)
        self.assertFalse(self.transfer()["groups"])
        self.assertFalse(self.transfer(secret="учебный") ["groups"])

    def test_reused_feedback_is_not_independent_evidence(self):
        c=self.report(self.a)
        self.report(self.b,c=c)
        with self.db._write() as con:
            entries=con.execute("SELECT answer_id,feedback_id FROM lesson_trials ORDER BY answer_id").fetchall()
            self.assertEqual(len(entries),2)
            con.execute("UPDATE lesson_trials SET feedback_id=? WHERE answer_id=?",(entries[1][1],entries[0][0]))
        g,=self.transfer()["groups"]
        self.assertEqual(g["status"],"insufficient")
        self.assertGreaterEqual(sum(c["unknown"] for c in g["contexts"]),1)

    def test_bounded_contexts_never_hide_failure_as_consistent_success(self):
        for n in range(7):
            self.report(f"Задача: Как проверить журнал запуска?; Условие: этап номер {n}",
                        "Не помогло." if n==0 else "Помогло.")
        tr=self.transfer()
        g,=tr["groups"]
        self.assertTrue(tr["limited"])
        self.assertEqual(len(g["contexts"]),6)
        self.assertEqual(g["status"],"insufficient")

    def test_retained_date_qualified_lesson_expires_without_writing(self):
        from datetime import date
        note=self.mem.save(dict(kind="lesson",text="Действительно до 2026-01-02: Проверить журнал."))["entry"]
        ref={k:note[k] for k in ("memoryId","version")}
        with patch("memory._utc_day",return_value=date(2026,1,1)):
            self.report(self.a,ref=ref);self.report(self.b,ref=ref)
            self.assertEqual(self.transfer()["groups"][0]["status"],"consistent_positive")
        with patch("memory._utc_day",return_value=date(2026,1,3)):
            self.assertFalse(self.transfer()["groups"])
            with self.db._connect() as con:
                self.assertEqual(con.execute("SELECT count(*) FROM lesson_trials WHERE note_id=?",(ref["memoryId"],)).fetchone()[0],2)

    def test_check_form_not_feedback_or_proof_of_task_success(self):
        x=Experience(self.db);c0=self.put("Задавай один вопрос за раз.")
        proposal=x.handle("experience-list",{"conversationId":c0})["entries"][0]
        accepted=x.handle("experience-accept",{"experienceId":proposal["experienceId"]})["entry"]
        ref=dict(memoryId=accepted["memoryId"],version=1)
        self.report(self.a,feedback=None,ref=ref,answer="Журнал открыт?")
        self.report(self.b,feedback="Мне понравился ответ.",ref=ref,answer="Журнал открыт? Есть запись?")
        g,=self.transfer()["groups"]
        self.assertEqual((g["metric"],g["status"],g["review"]["kind"]),("question_limit","mixed","format"))
        with self.db._write() as con:con.execute("DELETE FROM messages WHERE id=?",(proposal["messageId"],))
        self.assertFalse(self.transfer()["groups"])
