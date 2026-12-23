"""Offline case comparisons through the production SQLite and evolution view."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import patch

from experience import Experience
from lesson_review import evolution_view
from memory import Memory
from storage import Database


class LessonLab(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.db=Database(Path(tmp.name));self.db.initialize();self.mem=Memory(self.db)
        self.q="Как восстановить макет романа?"
        note=self.mem.save(dict(kind="lesson",text="Закрытая формулировка примера."))["entry"]
        self.ref={k:note[k] for k in ("memoryId","version")}

    def put(self,q,reply="Ясно.",c="",refs=(),model="demo/a"):
        return self.db.append_turn(c,q,reply,model,lesson_refs=refs)

    def report(self,c,q,feedback,ref=False,model="demo/a"):
        cid=self.put(q,"Открой журнал.",c,[self.ref] if ref else [],model)
        self.put(feedback,c=cid,model=model)
        return cid

    def lab(self,c="",**kw):
        return evolution_view(self.db,c,**kw)["lessonLab"]

    def test_matched_task_changes_and_separate_incomparable_rows(self):
        c=self.report("",self.q,"Не помогло.")
        self.report(c,self.q,"Помогло.",True)
        q2="Как подготовить архив репетиции?"
        self.report(c,q2,"Не помогло.",True)
        self.report(c,self.q,"Не помогло.",True,"demo/b")
        other=self.report("",self.q,"Не помогло.",True)
        rows=self.lab()["comparisons"]
        self.assertEqual(len(rows),4)
        match,=[r for r in rows if r["status"]=="positive_shift"]
        self.assertEqual((match["conversationId"],match["model"],match["metric"]),(c,"demo/a","reported_outcome"))
        self.assertEqual(match["before"],dict(negative=1,positive=0,unknown=0))
        self.assertEqual(match["after"],dict(negative=0,positive=1,unknown=0))
        self.assertEqual(len([r for r in rows if r["status"]=="insufficient"]),3)
        self.assertFalse(any(r["issues"] for r in rows))
        self.assertEqual(len(self.lab(other)["comparisons"]),1)
        encoded=json.dumps(rows,ensure_ascii=False)
        for text in (self.q,q2,"Закрытая формулировка","Открой журнал."):
            self.assertNotIn(text,encoded)
        for ref in match["sources"]["before"]+match["sources"]["after"]:
            with self.db._connect() as con:
                raw,role=con.execute("SELECT content,role FROM messages WHERE id=? AND conversation_id=?",
                                     (ref["messageId"],ref["conversationId"])).fetchone()
            self.assertEqual(role,"user");self.assertIn(raw,("Не помогло.","Помогло."))

    def test_missing_ratings_ambiguous_request_and_changed_evidence(self):
        c=self.report("",self.q,"Не помогло.")
        self.report(c,self.q,"Мне понравился ответ.",True)
        self.report(c,"А с этим что дальше?","Помогло.",True)
        rows=self.lab(c)["comparisons"];self.assertEqual(len(rows),1)
        self.assertEqual((rows[0]["status"],rows[0]["unknownAfter"]),("insufficient",1))
        self.report(c,self.q,"Не помогло.",True)
        self.report(c,self.q,"Не помогло.",True)
        r,=self.lab(c)["comparisons"]
        issue,=r["issues"]
        self.assertEqual((issue["kind"],len(issue["sources"])),("outcome",2))
        with self.db._write() as con:
            con.execute("DELETE FROM messages WHERE id=?",(issue["sources"][0]["messageId"],))
        r,=self.lab(c)["comparisons"]
        self.assertEqual(r["issues"],[]);self.assertEqual(r["unknownAfter"],2)
        with self.db._write() as con:
            con.execute("UPDATE messages SET content='Другая задача.' WHERE id=?",(r["sources"]["before"][0]["promptId"],))
        r,=self.lab(c)["comparisons"];self.assertEqual(sum(r["before"].values()),0)
        self.assertEqual(r["sources"]["before"],[])
        self.mem.revoke(self.ref);self.assertEqual(self.lab(c)["comparisons"],[])

    def test_actual_question_limit_not_outcome_and_source_loss(self):
        x=Experience(self.db);c0=self.put("Задавай один вопрос за раз.")
        proposal=x.handle("experience-list",{"conversationId":c0})["entries"][0]
        accepted=x.handle("experience-accept",{"experienceId":proposal["experienceId"]})["entry"]
        ref=dict(memoryId=accepted["memoryId"],version=1)
        c=self.put(self.q,"Журнал открыт?")
        self.put(self.q,"Журнал открыт? Есть запись?",c,[ref])
        self.put("Ты задала сразу несколько вопросов.",c=c)
        self.put(self.q,"Запись новая? Дату видно?",c,[ref])
        self.put("Ты опять задала сразу несколько вопросов.",c=c)
        r,=self.lab(c)["comparisons"]
        self.assertEqual((r["metric"],r["status"]),("question_limit","negative_shift"))
        self.assertEqual({i["kind"] for i in r["issues"]},{"correction","format"})
        self.put(self.q,"В журнале написано: «Что? Когда?»",c,[ref])
        self.assertEqual(self.lab(c)["comparisons"][0]["status"],"insufficient")
        with self.db._write() as con:
            con.execute("DELETE FROM messages WHERE id=?",(proposal["messageId"],))
        self.assertEqual(self.lab(c)["comparisons"],[])

    def test_local_controls_no_network_no_writes_and_private_conversation(self):
        c=self.report("",self.q,"Не помогло.")
        self.report(c,self.q,"Помогло.",True)
        with self.db._write() as con:con.execute("UPDATE conversations SET title='Мой пароль' WHERE id=?",(c,))
        with patch("socket.socket",side_effect=AssertionError), patch("cloudru.complete",side_effect=AssertionError), \
             patch.object(self.db,"_write",side_effect=AssertionError):
            data=self.lab(c)
        self.assertFalse(data["comparisons"]);self.assertIs(data["modelEvaluated"],False)
        self.assertEqual({r["key"] for r in data["controls"]},
                         {"failure","approval","ambiguous_advice","compound_questions","quoted_questions"})
        self.assertTrue(all(r["passed"] for r in data["controls"]))
