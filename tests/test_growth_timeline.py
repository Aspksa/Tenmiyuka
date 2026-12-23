"""Synthetic source-grounded chronology. No provider, no real notes or model."""
import json
import unittest
from datetime import datetime,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cloudru import ChatError
from growth_timeline import growth_timeline
from storage import Database
from memory import Memory


class GrowthTimelineTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.db=Database(Path(tmp.name));self.db.initialize();self.memory=Memory(self.db)
        n=self.memory.save({"kind":"lesson","text":"Сначала проверь источник."})["entry"]
        self.ref={k:n[k] for k in ("memoryId","version")}
        clock=patch("growth_timeline._now",return_value=datetime(2026,12,30,22,tzinfo=timezone.utc));clock.start()
        self.addCleanup(clock.stop)

    def put(self,day,q,a,cid="",attach=False,model="demo/a"):
        stamp=day if "T" in day else day+"T10:00:00+00:00"
        with patch("storage.utc_now",return_value=stamp):
            return self.db.append_turn(cid,q,a,model,lesson_refs=[self.ref] if attach else [])

    def view(self,cid="",**kwargs):
        with self.db._connect() as con:
            con.execute("PRAGMA query_only=ON")
            con.execute("BEGIN")
            return growth_timeline(con,cid,**kwargs)

    def test_calendar_boundaries_model_and_approval_without_success(self):
        c=self.put("2026-12-23","Первый вопрос?","Открой журнал.",attach=True)
        self.put("2026-12-24","Мне понравился ответ.","Спасибо.",c)
        self.put("2026-12-22","Новый вопрос?","Перезапусти приложение.",attach=True,model="demo/b")
        results=self.view()
        periods={(x["model"],x["days"]):x for x in results["periods"]}
        w=periods["demo/a",7]
        self.assertEqual((w["currentFrom"],w["previousFrom"],w["through"]),("2026-12-24","2026-12-17","2026-12-30"))
        self.assertEqual((w["current"]["applications"],w["previous"]["applications"],w["current"]["liked"],w["current"]["success"]),(0,1,1,0))
        self.assertEqual(periods["demo/a",30]["current"]["applications"],1)
        self.assertEqual(periods["demo/b",7]["current"]["liked"],0)
        pending,=self.view(c)["pendingOutcomes"]
        self.assertEqual(pending["rating"],"like")
        self.assertTrue(all(x["model"]=="demo/a" for x in self.view(c)["periods"]))
        self.assertEqual(self.view(c)["history"][0]["kind"],"liked")
        self.assertEqual(self.view(c)["nextSteps"][0]["kind"],"await")
        self.assertNotIn("Открой журнал",json.dumps(results,ensure_ascii=False))

    def test_durable_needs_distinct_dates_and_same_kind_model_version(self):
        c=""
        for day,result in [("2026-12-25","Сработало!"),("2026-12-25","Сработало!")]:
            c=self.put(day,"Как начать?","Открой журнал.",c,True)
            self.put(day,result,"Поняла.",c)
        self.assertEqual(self.view(c)["durability"][0]["state"],"insufficient")
        self.put("2026-12-26","Как начать?","Открой журнал.",c,True,"demo/b")
        self.put("2026-12-26","Сработало!","Хорошо.",c,False,"demo/b")
        self.assertTrue(all(e["state"]=="insufficient" for e in self.view(c)["durability"]))
        self.put("2026-12-27","Что теперь?","Перезапусти приложение.",c,True)
        self.put("2026-12-27","Сработало!","Хорошо.",c)
        a=next(e for e in self.view(c)["durability"] if e["model"]=="demo/a")
        self.assertEqual((a["state"],a["samples"],a["distinctDays"]),("repeated",3,2))
        for day in ("2026-12-28","2026-12-29"):
            self.put(day,"Что дальше?","Перезапусти приложение.",c,True)
            self.put(day,"Не помогло.","Принято.",c)
        first=self.view(c);review=first["durability"][0]
        self.assertEqual(review["state"],"review")
        self.assertEqual(len(review["sources"]),2)
        self.assertEqual(first["nextSteps"][0]["kind"],"review")
        with self.db._write() as con:con.execute("DELETE FROM messages WHERE id=?",(review["sources"][0]["messageId"],))
        self.assertEqual(next(e for e in self.view(c)["durability"] if e["model"]=="demo/a")["state"],"insufficient")
        self.memory.save(dict(kind="lesson",text="Другой подход.",**self.ref))
        self.assertFalse(self.view(c)["history"]);self.assertFalse(self.view(c)["durability"])

    def test_delayed_report_closes_only_its_matching_concrete_trial(self):
        c=self.put("2026-12-21","Как проверить?","Открой журнал.",attach=True)
        self.put("2026-12-22","Мне понравился ответ.","Хорошо.",c)
        self.put("2026-12-26","Я открыл журнал, помогло.","Учту.",c)
        view=self.view(c)
        self.assertFalse(view["pendingOutcomes"])
        wk=next(x for x in view["periods"] if x["days"]==7)
        self.assertEqual((wk["previous"]["liked"],wk["current"]["success"]),(1,1))
        self.assertEqual(view["history"][0]["kind"],"reported_success")
        # No content/index writes on reload; an unrelated secret in source still
        # suppresses that trial, including its chronology and evidence links.
        self.assertFalse(self.view(c,secret="Открой")["durability"])
        self.assertFalse(self.view(c,secret="Как проверить")["history"])
        self.db.delete_conversation(c);self.assertFalse(self.view(c)["periods"])

    def test_no_fabricated_date_or_real_trial_for_scene_or_no_advice(self):
        c=self.put("2026-12-28","Какая сегодня погода?","Данных нет.",attach=True)
        self.assertFalse(self.view(c)["pendingOutcomes"])
        with self.db._write() as con:con.execute("UPDATE messages SET created_utc='не дата' WHERE conversation_id=?",(c,))
        self.assertFalse(self.view(c)["history"]);self.assertFalse(self.view(c)["periods"])
        other=self.put("2026-12-28","В нашей сцене мы в саду.","Королева смотрит на скамейку.",attach=True)
        self.assertFalse(self.view(other)["periods"])
        with self.assertRaises(ChatError):self.view("bad-id")


if __name__=="__main__":unittest.main()
