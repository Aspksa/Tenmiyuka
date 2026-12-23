"""Portable real SQLite, no provider and no explicit 'remember' command."""
from pathlib import Path
import tempfile
import unittest

from cloudru import ChatError
from experience import Experience
from lesson_review import evolution_view, trial_view
from memory import Memory
from memory_ledger import view
from storage import Database


class ObservedHabits(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
        self.db=Database(self.root);self.db.initialize();self.x=Experience(self.db);self.m=Memory(self.db)

    def put(self,user,reply="Хорошо.",cid="",model="test/A",refs=()):
        return self.db.append_turn(cid,user,reply,model,lesson_refs=refs)

    def corrected(self,cid="",model="test/A",correction="Ты повторила вопрос."):
        cid=self.put("Обсудим главу?","Какой жанр? Какой жанр?",cid,model)
        self.put(correction,"Поняла.",cid,model);return cid

    def listed(self,cid,status="pending"):
        return self.x.handle("experience-list",{"conversationId":cid,"status":status})["entries"]

    def habits(self,cid,status="pending"):
        return [r for r in self.listed(cid,status) if r["detail"]=="observed-habit"]

    def do(self,action,e):
        return self.x.handle("experience-"+action,{"experienceId":e["experienceId"]})["entry"]

    def test_exact_review_one_rule_no_extra_cloud_data_and_revoke(self):
        cid=self.corrected();self.assertFalse(self.habits(cid))
        self.corrected(cid,correction="В предыдущем ответе ты повторила вопрос.")  # not an exact supported cue
        self.assertFalse(self.habits(cid))
        self.corrected(cid,correction="Ты опять повторила вопрос.")
        (e,)=self.habits(cid)
        self.assertEqual(e["text"],"Не повторяй уже заданный вопрос.")
        self.assertEqual([x["quote"] for x in e["habitSources"]],["Ты повторила вопрос.","Ты опять повторила вопрос."])
        self.assertEqual(len({x["priorMessageId"] for x in e["habitSources"]}),2)
        self.assertEqual({x["model"] for x in e["habitSources"]},{"test/A"})
        self.assertFalse(self.m.search()["entries"])
        (g,)=evolution_view(self.db,cid)["patterns"];self.assertEqual(g["proposalId"],e["experienceId"])
        self.corrected(cid);self.assertEqual(len(self.habits(cid)),1)
        n=self.do("accept",e);ref={"memoryId":n["memoryId"],"version":1}
        self.assertEqual(evolution_view(self.db,cid)["patterns"][0]["state"],"review")
        self.assertEqual(Memory(Database(self.root)).context([ref],confirmed=True).count(e["text"]),1)
        self.assertNotIn("Ты опять",self.m.context([ref],confirmed=True))
        with self.assertRaises(ChatError):self.m.context([ref],confirmed=False)
        self.put("Поговорим?","Один вопрос?",cid,refs=[ref])
        self.assertEqual(trial_view(self.db,cid)["entries"][0]["text"],"Не повторять заданный вопрос")
        self.m.revoke(ref)
        self.assertFalse(self.habits(cid));self.assertFalse(self.m.search()["entries"])

    def test_same_thread_same_model_not_repeated_praise_or_changing_canon(self):
        cid=self.corrected();self.corrected(cid,"test/B")
        other=self.corrected()
        self.assertFalse(self.habits(cid));self.assertFalse(self.habits(other))
        self.assertFalse(evolution_view(self.db)["patterns"])
        for bad in ("Красиво!","Ты ещё дважды повторила неверный цвет хвостов.","В нашей сцене ты повторила вопрос."):
            self.put(bad,cid=cid);self.assertFalse(self.habits(cid))
        self.corrected(cid);self.assertEqual(len(self.habits(cid)),1)
        self.do("dismiss",self.habits(cid)[0])
        self.corrected(cid);self.assertFalse(self.habits(cid))
        self.corrected(cid);self.assertEqual(len(self.habits(cid)),1)

    def test_lost_source_after_accept_never_send_old_rule(self):
        for source,operation in (("answer_id","DELETE"),("prompt_id","UPDATE"),("correction_id","UPDATE"),("model","UPDATE")):
            with self.subTest(source=source,operation=operation):
                cid=self.corrected();self.corrected(cid);e=self.habits(cid)[0]
                ref={"memoryId":self.do("accept",e)["memoryId"],"version":1}
                with self.db._write() as con:
                    p,a,q=con.execute("SELECT prompt_id,answer_id,correction_id FROM habit_basis WHERE candidate_id=? LIMIT 1",(e["experienceId"],)).fetchone()
                    which={"answer_id":a,"prompt_id":p,"correction_id":q,"model":a}[source]
                    if operation=="DELETE": con.execute("DELETE FROM messages WHERE id=?",(which,))
                    elif source=="model":con.execute("UPDATE messages SET model='other' WHERE id=?",(which,))
                    else:con.execute("UPDATE messages SET content='Новый текст.' WHERE id=?",(which,))
                with self.assertRaises(ChatError):self.m.context([ref],confirmed=True)
                latest=next(r for r in view(self.db)["entries"] if r["memoryId"]==ref["memoryId"])
                self.assertIsNone(latest["text"]);self.m.revoke(ref)

    def test_retention_does_not_evict_sources_of_a_reviewed_habit(self):
        from unittest.mock import patch
        cid=self.corrected();self.corrected(cid);e=self.habits(cid)[0]
        ref={"memoryId":self.do("accept",e)["memoryId"],"version":1}
        # Force the normal pruning path without hundreds of synthetic threads.
        with patch("experience._MAX_ROWS",6):
            for _ in range(10): self.put("Мы закончили главу.")
        self.assertIn(e["text"],Memory(Database(self.root)).context([ref],confirmed=True))
        self.assertTrue(self.habits(cid,"accepted")[0]["sourceValid"])

    def test_sources_rechecked_and_current_rules_not_duplicated_or_overwritten(self):
        cid=self.corrected();self.corrected(cid);e=self.habits(cid)[0]
        self.do("dismiss",next(i for i in self.listed(cid) if i["experienceId"]!=e["experienceId"] and i["detail"]=="style-error"))
        self.assertFalse(self.habits(cid)[0]["sourceValid"])
        with self.assertRaises(ChatError):self.do("accept",e)
        # No manual duplicate, including one created after proposal preview.
        other=self.corrected();self.corrected(other);e=self.habits(other)[0]
        self.m.save(dict(text=e["text"],kind="fact"))
        with self.assertRaises(ChatError):self.do("accept",e)
        issue="Ты слишком часто повторяла обращение."
        cid=self.corrected(correction=issue);self.corrected(cid,correction=issue);e=self.habits(cid)[0]
        cid2=self.put("Называй меня хозяином в каждом сообщении.")
        with self.assertRaises(ChatError):self.do("accept",e)  # unresolved opposite
        self.do("accept",self.listed(cid2)[0])
        with self.assertRaises(ChatError):self.do("accept",e)  # active opposite
