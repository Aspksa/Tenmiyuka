"""Model observations from real request-building + SQLite, with a stub provider."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

import test_chat
import storage
from growth_comparison import plain_profile,COMPARISON_MIGRATION
from lesson_review import evolution_view
from memory import Memory


class ComparisonHTTP(unittest.TestCase):
    setUp=test_chat.ChatTests.setUp
    api=test_chat.ChatTests.api
    q="Как проверить макет романа?"

    def send(self,c,model,q,**extra):
        return self.api("send",id=c,model=model,text=q,confirmed=True,requestId=str(uuid4()),**extra)["id"]

    def lab(self,c=""):
        return evolution_view(self.db,c)["modelComparison"]

    def test_explicit_first_sends_same_inputs_then_distinct_user_outcomes(self):
        self.api("connect",key=test_chat.KEY)
        a,b="test/model","test/other"
        with patch("cloudru.complete",return_value="Открой журнал.") as live:
            c=self.send("",a,self.q); d=self.send("",b,self.q)
            self.send(c,a,"Не помогло.");self.send(d,b,"Помогло!")
            # Similar but different literal task, attached file, project, and a
            # follow-up in an existing thread cannot be competing observations.
            self.send("",a,"Как сверить макет романа?")
            self.send("",a,self.q,files=["README.md"]);self.send("",b,self.q,project=True)
            self.send(c,b,self.q)
            grouped=self.api("memory-ledger")["evolution"]["modelComparison"]
            self.assertEqual(live.call_count,8)
        row=next(g for g in grouped["groups"] if len(g["models"])==2)
        self.assertEqual(row["status"],"mixed");m={v["model"]:v for v in row["models"]}
        self.assertEqual((m[a]["failure"],m[b]["success"]), (1,1))
        self.assertEqual(m[a]["unknown"]+m[b]["unknown"],0)
        self.assertEqual(self.lab(c)["groups"][0]["status"],"insufficient")
        self.assertNotIn(d,json.dumps(self.lab(c)))
        self.assertNotIn(self.q,json.dumps(grouped,ensure_ascii=False));self.assertNotIn("system_profile",str(grouped))
        self.assertTrue(all(x["passed"] for x in grouped["controls"]))
        with self.db._write() as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM comparison_receipts").fetchone()[0],3)
            con.execute("DELETE FROM messages WHERE id=?",(m[b]["sources"][0]["messageId"],))
        row=next(g for g in self.lab()["groups"] if len(g["models"])==2)
        self.assertEqual(row["status"],"insufficient")
        self.db.delete_conversation(d)
        self.assertFalse(any(len(g["models"])==2 for g in self.lab()["groups"]))

    def test_matching_role_and_visible_material_ratings_are_not_success(self):
        self.api("connect",key=test_chat.KEY);a,b="test/model","test/other"
        with patch("cloudru.complete",return_value="Открой журнал."):
            one=self.send("",a,self.q)
            self.send(one,a,"Мне понравился ответ.")
            with patch("chat.SYSTEM_PROMPT","Другая редакция роли."):
                self.send("",b,self.q)
        self.assertTrue(all(len(g["models"])==1 for g in self.lab()["groups"]))
        bucket=next(g["models"][0] for g in self.lab()["groups"] if g["models"][0]["model"]==a)
        self.assertEqual((bucket["liked"],bucket["success"],bucket["unknown"]),(1,0,1))
        ref=bucket["sources"][0];self.assertEqual(ref["messageId"],ref["answerId"]);self.assertIsNotNone(ref["ratingMessageId"])
        with self.db._write() as con:con.execute("UPDATE conversations SET title='Мой пароль' WHERE id=?",(one,))
        self.assertFalse(any(x["model"]==a for g in self.lab()["groups"] for x in g["models"]))

    def test_retry_after_a_failed_step_rows_invalidated_by_revoke_and_deletion(self):
        note=Memory(self.db).save(dict(kind="lesson",text="Проверь один источник."))["entry"]
        ref={k:note[k] for k in ("memoryId","version")}
        def put(c,q,reply,attached=False,model="example/a"):
            return self.db.append_turn(c,q,reply,model,lesson_refs=[ref] if attached else [])
        c=put("",self.q,"Открой журнал.",True)
        put(c,"Не помогло.","Поняла.")
        put(c,self.q,"Проверь настройки.",True)
        self.assertEqual(self.lab(c)["retries"][0]["status"],"unknown")
        put(c,"Помогло.","Хорошо.")
        trial,=self.lab(c)["retries"];self.assertTrue(trial["changedAnswer"])
        self.assertEqual(trial["status"],"reported_success")
        before,after=trial["from"]["messageId"],trial["to"]["messageId"]
        with self.db._connect() as con:
            self.assertEqual([con.execute("SELECT content FROM messages WHERE id=?",(k,)).fetchone()[0] for k in [before,after]],
                             ["Не помогло.","Помогло."])
        other=put("",self.q,"Открой журнал.",True);put(other,"Не помогло.","Уточни.")
        put(other,"Про другой вопрос.","Ладно.");put(other,self.q,"Проверь настройки.",True);put(other,"Помогло.","Хорошо.")
        self.assertFalse(self.lab(other)["retries"])
        with self.db._write() as con:con.execute("DELETE FROM messages WHERE id=?",(before,))
        self.assertFalse(self.lab(c)["retries"])
        Memory(self.db).revoke(ref);self.assertFalse(self.lab()["retries"])


class ComparisonUpgrade(unittest.TestCase):
    def test_no_retrospective_receipts_no_private_payloads(self):
        q="Как проверить архив книги?";base=[dict(role="system",content="Роль"),dict(role="user",content=q)]
        self.assertTrue(plain_profile(base,q))
        for bad in ([*base,base[-1]],base[::-1],[base[0],dict(role="user",content="Материалы: файл "+q)]):
            self.assertIsNone(plain_profile(bad,q))
        with TemporaryDirectory() as root:
            db=storage.Database(Path(root))
            old=storage.MIGRATIONS[:storage.MIGRATIONS.index(COMPARISON_MIGRATION)]
            with patch.object(storage,"MIGRATIONS",old),patch.object(storage,"VERSION",len(old)),patch.object(db,"_state",return_value={}):
                db.initialize();db.append_turn("",q,"Открой журнал.","demo/a")
            db.initialize()
            with db._connect() as con:
                self.assertEqual(con.execute("SELECT count(*) FROM comparison_receipts").fetchone()[0],0)
                self.assertEqual([x[1] for x in con.execute("PRAGMA table_info(comparison_receipts)")],["answer_id","system_profile"])
