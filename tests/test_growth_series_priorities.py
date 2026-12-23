"""Actual source-linked fixture turns. No provider, no UI, no private quotes."""
from datetime import datetime,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from experience import Experience
from growth_checks import growth_checks
from growth_priorities import assessment
from growth_profile import growth_profile
from growth_timeline import growth_timeline
from memory import Memory
from storage import Database


class GrowthSeriesPriorities(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.db=Database(Path(tmp.name));self.db.initialize();self.mem=Memory(self.db)
        n=self.mem.save(dict(kind="lesson",text="Личный черновик правила."))["entry"]
        self.ref={k:n[k] for k in ("memoryId","version")}
        t=patch("growth_timeline._now",return_value=datetime(2026,12,30,22,tzinfo=timezone.utc));t.start();self.addCleanup(t.stop)

    def put(self,day,q,a,cid="",apply=False,model="demo/a"):
        stamp=day if "T" in day else day+"T10:00:00+00:00"
        with patch("storage.utc_now",return_value=stamp):
            return self.db.append_turn(cid,q,a,model,lesson_refs=[self.ref] if apply else [])

    def view(self,cid="",secret=None,diag=None):
        with self.db._connect() as con:
            con.execute("PRAGMA query_only=ON");con.execute("BEGIN")
            t=growth_timeline(con,cid,secret)
            return t,assessment(growth_profile(con,cid,secret),t,diag or growth_checks())

    @staticmethod
    def period(t,model,days):
        return next(x for x in t["periods"] if x["model"]==model and x["days"]==days)

    def test_only_observed_days_actual_models_and_utc_report_date(self):
        old=self.put("2026-12-01","Вопрос в начале месяца?","Данных нет.",model="demo/b")
        c=self.put("2026-12-24","Как проверить сборку?","Открой журнал.",apply=True)
        self.put("2026-12-25","Мне понравился ответ.","Хорошо.",c)
        self.put("2026-12-29T00:30:00+10:00","Я открыл журнал, помогло.","Принято.",c)
        t,_=self.view()
        w=self.period(t,"demo/a",7)
        self.assertEqual([r["day"] for r in w["series"]],["2026-12-24","2026-12-25","2026-12-28"])
        self.assertEqual([r["success"] for r in w["series"]],[0,0,1])
        self.assertEqual([r["liked"] for r in w["series"]],[0,1,0])
        for p in t["periods"]:
            for f in p["current"]:
                self.assertEqual(sum(r[f] for r in p["series"]),p["current"][f])
        self.assertEqual(self.period(t,"demo/b",30)["series"][0]["day"],"2026-12-01")
        self.assertFalse(any(p["model"]=="demo/b" for p in self.view(c)[0]["periods"]))
        self.assertNotIn("Как проверить сборку",str(t))
        ref=next(s for s in w["series"][-1]["sources"] if s["metric"]=="success")
        self.assertEqual(ref["memoryId"],self.ref["memoryId"]);self.assertEqual(ref["conversationId"],c)
        with self.db._connect() as con:
            self.assertEqual(con.execute("SELECT content FROM messages WHERE id=?",(ref["messageId"],)).fetchone()[0],
                             "Я открыл журнал, помогло.")

    def test_receipt_limits_revocation_and_private_source(self):
        c=""
        for _ in range(5):c=self.put("2026-12-26","Как начать?","Открой журнал.",c,apply=True)
        t,_=self.view(c);day=self.period(t,"demo/a",7)["series"][0]
        self.assertEqual(day["applications"],5);self.assertEqual(day["turns"],5);self.assertTrue(day["moreSources"])
        self.assertEqual(sum(s["metric"]=="applications" for s in day["sources"]),2)
        self.assertNotIn("Личный черновик",str(t))
        self.assertFalse(self.view(c,secret="Открой")[0]["periods"])
        self.mem.revoke(self.ref)
        t,p=self.view(c);day=self.period(t,"demo/a",7)["series"][0]
        self.assertEqual((day["applications"],day["turns"]),(0,5));self.assertNotIn(self.ref["memoryId"],str(t))
        self.assertFalse(p["nextSteps"])
        self.db.delete_conversation(c)
        self.assertFalse(self.view()[0]["periods"])

    def test_two_style_corrections_offer_existing_proposal_then_review_actual_applications(self):
        from lesson_review import evolution_view
        x=Experience(self.db);c=""
        for q in ("Книги?","Музыка?"):
            c=self.put("2026-12-25",q,"Информирую о готовности.",c)
            self.put("2026-12-25","Ты ответила слишком официально.","Поняла.",c)
        def assess():
            g=evolution_view(self.db,c)
            return assessment(g["profile"],g["timeline"],g["localChecks"],g["patterns"],g["trials"])["nextSteps"]
        step,=assess()
        self.assertEqual(step["kind"],"proposal");self.assertEqual(len({s["answerId"] for s in step["sources"]}),2)
        self.assertFalse(self.mem.search("официально")["entries"])
        accepted=x.handle("experience-accept",dict(experienceId=step["proposalId"]))["entry"]
        self.ref={"memoryId":accepted["memoryId"],"version":1}
        self.assertFalse(any(s["kind"]=="proposal" for s in assess()))
        for q in ("Что обсудим?","Готова?"):
            self.put("2026-12-26",q,"Информирую о готовности.",c,apply=True)
            self.put("2026-12-26","Ты ответила слишком официально.","Поняла.",c)
        r,=[s for s in assess() if s["kind"]=="review"]
        self.assertEqual((r["model"],r["reviewKind"]),("demo/a","style-feedback"))
        self.assertEqual(len({s["messageId"] for s in r["sources"]}),2)
        self.assertNotIn("Информирую",str(r))
        with self.db._write() as con:con.execute("UPDATE messages SET content='Другая реплика.' WHERE id=?",(r["sources"][0]["messageId"],))
        self.assertFalse(any(s["kind"]=="review" for s in assess()))

    def test_trial_and_timeline_do_not_duplicate_one_format_problem(self):
        from lesson_review import evolution_view
        x=Experience(self.db)
        cid=self.put("2026-12-24","Задавай один вопрос за раз.","Хорошо.")
        e=x.handle("experience-list",{"conversationId":cid})["entries"][0]
        self.ref={"memoryId":x.handle("experience-accept",dict(experienceId=e["experienceId"]))["entry"]["memoryId"],"version":1}
        for day in ("2026-12-25","2026-12-26"):
            self.put(day,"О чём поговорим?","О книгах? О музыке?",cid,apply=True)
        g=evolution_view(self.db,cid)
        self.assertEqual(g["trials"][0]["reviewAdvice"]["kind"],"format")
        self.assertEqual(g["timeline"]["durability"][0]["state"],"review")
        reviews=[s for s in g["assessment"]["nextSteps"] if s["kind"]=="review"]
        self.assertEqual(len(reviews),1);self.assertEqual(len({s["answerId"] for s in reviews[0]["sources"]}),2)
        self.assertEqual(sum(r["failure"] for r in self.period(g["timeline"],"demo/a",7)["series"]),0)

    def test_priorities_do_not_turn_fixtures_approval_or_silence_into_success(self):
        c=""
        for day in ("2026-12-25","2026-12-26"):
            c=self.put(day,"Как начать?","Открой журнал.",c,apply=True)
            self.put(day,"Не помогло.","Принято.",c)
        c=self.put("2026-12-28","Как проверить?","Перезапусти приложение.",c,apply=True)
        self.put("2026-12-28","Мне понравился ответ.","Хорошо.",c)
        x=Experience(self.db)
        self.put("2026-12-28","Обычно отвечай не подробно, а коротко.","Хорошо.",c)
        pref=x.handle("experience-list",{"conversationId":c})["entries"][0]
        x.handle("experience-accept",{"experienceId":pref["experienceId"]})
        self.put("2026-12-29","Обычно отвечай не коротко, а подробно.","Хорошо.",c)
        diag=growth_checks()
        next(z for z in diag["checks"] if z["key"]=="canon")["passed"]=False
        _,p=self.view(c,diag=diag)
        self.assertEqual([r["kind"] for r in p["nextSteps"]],["diagnostic","review","conflict","await"])
        d,review,conflict,wait=p["nextSteps"]
        self.assertEqual(d["sources"],[dict(kind="local_fixture",checkKey="canon")])
        self.assertEqual(len({s["answerId"] for s in review["sources"]}),2)
        self.assertEqual(len(conflict["sources"]),2)
        self.assertEqual(wait["messageId"],wait["sources"][0]["answerId"])
        with self.db._write() as con:
            con.execute("DELETE FROM messages WHERE id=?",(review["sources"][0]["messageId"],))
        self.assertNotIn("review",[r["kind"] for r in self.view(c)[1]["nextSteps"]])
        self.assertFalse(assessment({}, {}, growth_checks())["nextSteps"])
