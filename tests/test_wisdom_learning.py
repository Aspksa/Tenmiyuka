from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import patch

from growth_checks import growth_checks
from experience import Experience
from growth_lab import lesson_lab
from lesson_review import _trial_entries
from memory import Memory,health
from mind_journal import journal
from storage import Database
from wisdom_learning import learning

class WisdomLearning(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.db=Database(Path(tmp.name));self.db.initialize();self.mem=Memory(self.db)
        note=self.mem.save(dict(kind="lesson",text="Закрытая учебная техника."))["entry"]
        self.ref={k:note[k] for k in ("memoryId","version")}
        self.a="Как проверить журнал запуска?"
        self.b="Как подготовить архив репетиции?"

    def report(self,q,feedback="Помогло.",*,c="",selected=True,model="demo/a",answer="Открой журнал."):
        cid=self.db.append_turn(c,q,answer,model,lesson_refs=[self.ref] if selected else [])
        if feedback:self.db.append_turn(cid,feedback,"Ясно.",model)
        return cid

    def view(self,c="",secret=None):
        with self.db._connect() as con:
            con.execute("PRAGMA query_only=ON")
            return learning(lesson_lab(con,_trial_entries(con,c,secret),secret),growth_checks(),journal(con,c,secret),health(con,c,secret))

    def test_confirmed_distinct_contexts_history_and_read_only(self):
        self.report(self.a);self.report(self.b)
        with patch("socket.socket",side_effect=AssertionError),patch("cloudru.complete",side_effect=AssertionError),patch.object(self.db,"_write",side_effect=AssertionError):
            data=self.view()
        s,=data["skills"]
        self.assertEqual((s["state"],s["positive"],s["contexts"]),("supported_contexts",2,2))
        self.assertFalse(data["modelEvaluated"])
        self.assertEqual([x["state"] for x in data["history"]],["positive","positive"])
        self.assertGreater(data["history"][0]["order"],data["history"][1]["order"])
        self.assertFalse(data["gaps"])
        raw=json.dumps(data,ensure_ascii=False)
        for private in (self.a,self.b,"Закрытая учебная техника","Открой журнал."):
            self.assertNotIn(private,raw)
        self.mem.revoke(self.ref)
        self.assertEqual(self.view()["skills"],[])
        self.assertEqual(self.view()["history"],[])

    def test_separate_same_task_models_and_unreported_result(self):
        self.report(self.a);self.report(self.a.upper());self.report(self.b,model="demo/b")
        self.assertTrue(all(s["state"]=="insufficient" for s in self.view()["skills"]))
        self.report(self.b,"Мне понравился ответ.")
        data=self.view();s=next(s for s in data["skills"] if s["model"]=="demo/a")
        self.assertEqual((s["state"],s["unknown"]),("insufficient",1))
        self.assertTrue(any(g["key"].endswith("-unknown") for g in data["gaps"]))
        c=self.report(self.b,"Не помогло.")
        data=self.view();s=next(s for s in data["skills"] if s["model"]=="demo/a")
        self.assertEqual(s["state"],"review")
        self.assertTrue(any(p["priority"]==1 for p in data["plan"]))
        with self.db._write() as con:con.execute("DELETE FROM conversations WHERE id=?",(c,))
        self.assertFalse(any(s["state"]=="review" for s in self.view()["skills"]))

    def test_comparisons_no_claim_on_insufficient_or_shared_feedback(self):
        c=self.report(self.a,"Не помогло.",selected=False)
        self.report(self.a,c=c)
        data=self.view();s,=data["comparisons"]
        self.assertEqual(s["state"],"positive_shift")
        self.assertEqual(s["before"]["negative"],1)
        self.assertEqual(s["after"]["positive"],1)
        self.report(self.a,"Мне понравился ответ.",c=c)
        s,=self.view()["comparisons"];self.assertEqual(s["state"],"insufficient")

    def test_private_mixed_and_freshness_gap(self):
        self.report(self.a);c=self.report(self.b)
        with self.db._write() as con:con.execute("UPDATE conversations SET title='Мой паспорт' WHERE id=?",(c,))
        s,=self.view()["skills"];self.assertNotEqual(s["state"],"supported_contexts")
        self.mem.save(dict(kind="fact",text="Действительно до 2000-01-01: Историческое сведение."))
        self.mem.save(dict(kind="fact",text="В проекте Тэнмиюка файл запуска: run.bat."))
        self.mem.save(dict(kind="fact",text="В проекте Тэнмиюка файл запуска: start.bat."))
        data=self.view();self.assertIn("freshness",[g["key"] for g in data["gaps"]])
        self.assertIn("conflict",[g["key"] for g in data["gaps"]])
        self.assertTrue(all(key in {c["key"] for c in data["controls"]} for p in data["plan"] for key in p["checkKeys"]))
        self.assertTrue(all(l["from"] in {s["key"] for s in data["skills"]} and l["to"] in {g["key"] for g in data["gaps"]} for l in data["links"]))

    def test_format_observations_and_failed_control_do_not_mean_task_success(self):
        exp=Experience(self.db)
        cid=self.db.append_turn("","Задавай один вопрос за раз.","Ясно.","demo/a")
        proposal=exp.handle("experience-list",{"conversationId":cid})["entries"][0]
        accepted=exp.handle("experience-accept",{"experienceId":proposal["experienceId"]})["entry"]
        self.ref=dict(memoryId=accepted["memoryId"],version=1)
        self.report(self.a,feedback=None,answer="Журнал открыт?")
        self.report(self.b,feedback=None,answer="Архив готов?")
        s,=self.view()["skills"]
        self.assertEqual((s["metric"],s["state"]),("question_limit","supported_contexts"))
        self.assertEqual(s["contextsCount"],len(s["contextDetails"]))
        self.report(self.b,feedback=None,answer="Архив готов? Есть копия?")
        s,=self.view()["skills"]
        self.assertEqual(s["state"],"review")
        with patch("growth_checks._CASES",(("local-broken","Контроль",lambda:False,"Не прошёл"),)):
            data=self.view()
        self.assertTrue(any(p["priority"]==0 and p["checkKeys"]==["local-broken"] for p in data["plan"]))
        with self.db._write() as con:con.execute("DELETE FROM messages WHERE id=?",(proposal["messageId"],))
        self.assertFalse(self.view()["skills"])

    def test_truncated_sample_abstains(self):
        for i in range(7):
            self.report(f"Задача: Как проверить журнал запуска?; Условие: этап номер {i}",
                        "Не помогло." if i==0 else "Помогло.")
        data=self.view();s,=data["skills"]
        self.assertTrue(data["limited"])
        self.assertNotEqual(s["state"],"supported_contexts")
        self.assertIn("retention",[g["key"] for g in data["gaps"]])

if __name__=="__main__":unittest.main()
