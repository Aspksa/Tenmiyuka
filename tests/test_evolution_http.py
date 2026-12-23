"""Local HTTP aggregate with exact same-prompt comparison and no hidden request."""
import unittest
from unittest.mock import patch
from uuid import uuid4
from urllib.error import HTTPError
import test_chat


class EvolutionHTTP(unittest.TestCase):
    setUp = test_chat.ChatTests.setUp
    api = test_chat.ChatTests.api

    def send(self,cid,text,**extra):
        return self.api("send", id=cid, text=text, model="test/model",confirmed=True,requestId=str(uuid4()),**extra)

    def test_patterns_and_before_after_are_local_and_revocable(self):
        self.api("connect",key=test_chat.KEY)
        cid="";question="О чём поговорим?"
        with patch("cloudru.complete",return_value="О книгах? О музыке?") as provider:
            cid=self.send(cid,question)["id"]
            self.send(cid,"Ты задала сразу несколько вопросов.")
            self.send(cid,question)
            self.send(cid,"Ты опять задала сразу несколько вопросов.")
            self.assertEqual(provider.call_count,4)
        before=self.api("memory-ledger")["evolution"]
        self.assertEqual(len(before["patterns"]),1)
        self.assertGreaterEqual(before["patterns"][0]["count"],2)
        self.assertEqual(before["trials"],[])
        self.assertFalse(self.api("memory-search")["entries"])
        with patch("cloudru.complete",return_value="Поняла."):
            self.send(cid,"Задавай один вопрос за раз.")
        candidates=self.api("experience-list")["entries"]
        rule=next(x for x in candidates if x["kind"]=="preference")
        self.api("experience-accept",experienceId=rule["experienceId"])
        (note,)=self.api("memory-search")["entries"]
        ref={k:note[k] for k in ("memoryId","version")}
        with patch("cloudru.complete",return_value="О книгах.") as provider:
            result=self.send(cid,question,memory=[ref],memoryConfirmed=True)
            self.assertEqual(provider.call_count,1)
        after=self.api("memory-ledger")["evolution"]
        (comparison,)=after["trials"]
        self.assertEqual(comparison["model"],"test/model")
        self.assertEqual((comparison["before"]["checked"],comparison["before"]["exceeded"]),(2,2))
        self.assertEqual((comparison["after"]["checked"],comparison["after"]["met"]),(1,1))
        self.assertEqual(comparison["after"]["success"],0)
        self.assertNotIn(question,str(comparison))
        self.api("memory-revoke",**ref)
        self.assertFalse(self.api("memory-ledger")["evolution"]["trials"])
        with self.assertRaises(HTTPError) as err:self.send(cid,question,memory=[ref],memoryConfirmed=True)
        err.exception.close()
        self.assertEqual(self.calls,[])

    def test_expanded_tree_reads_without_sending_or_mutating_memory(self):
        self.api("connect",key=test_chat.KEY)
        with patch("cloudru.complete",side_effect=["Поняла.","Открой журнал."]) as provider:
            cid=self.send("","Задавай один вопрос за раз.")["id"]
            rule=next(x for x in self.api("experience-list")["entries"] if x["kind"]=="preference")
            self.api("experience-accept",experienceId=rule["experienceId"])
            (note,)=self.api("memory-search")["entries"]
            ref={k:note[k] for k in ("memoryId","version")}
            self.send(cid,"Как проверить сбой?",memory=[ref],memoryConfirmed=True)
            before_messages=self.api("history",id=cid)["messages"]
            before_notes=self.api("memory-search")["entries"]
            view=self.api("memory-ledger")["evolution"]
            self.assertTrue(view["profile"]["canon"]["protected"])
            self.assertEqual(view["profile"]["canon"]["tails"],30)
            self.assertTrue(view["timeline"]["pendingOutcomes"])
            self.assertTrue(view["timeline"]["periods"])
            self.assertTrue(view["localChecks"]["checks"])
            self.assertFalse(view["localChecks"]["modelEvaluated"])
            self.assertEqual(view["localChecks"]["total"],view["localChecks"]["passedCount"])
            self.assertEqual(view,self.api("memory-ledger")["evolution"])
            self.assertEqual(before_messages,self.api("history",id=cid)["messages"])
            self.assertEqual(before_notes,self.api("memory-search")["entries"])
            self.assertEqual(provider.call_count,2)
            self.api("memory-revoke",**ref)
            after=self.api("memory-ledger")["evolution"]
            self.assertFalse(after["timeline"]["pendingOutcomes"])
            self.assertFalse(after["trials"])
            self.assertEqual(provider.call_count,2)


class EvolutionUpgrade(unittest.TestCase):
    def test_existing_active_scene_index_is_scoped_but_no_old_baseline_invented(self):
        import storage
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from lesson_review import EVOLUTION_MIGRATION,evolution_view
        with TemporaryDirectory() as tmp:
            db=storage.Database(Path(tmp));old=storage.MIGRATIONS[:storage.MIGRATIONS.index(EVOLUTION_MIGRATION)]
            with patch.object(storage,"MIGRATIONS",old),patch.object(storage,"VERSION",len(old)),patch.object(storage.Database,"_state",return_value={}),patch.object(storage,"record_trials"):
                db.initialize()
                cid=db.append_turn("","Сцена: мы в саду. У меня ключ.","Я стою у окна.","test/model")
                real=db.append_turn("","Проверь код.","Открой журнал.","test/model")
                for _ in range(12):db.append_turn(cid,"Дальше","Продолжаем.","test/model")
                with db._write() as con:
                    con.execute("UPDATE history_pair_index SET fiction=0 WHERE cid=?",(cid,))
                    self.assertGreater(con.execute("SELECT count(*) FROM history_pair_index WHERE cid=? AND fiction=0",(cid,)).fetchone()[0],0)
            db.initialize()
            with db._connect() as con:
                self.assertEqual(con.execute("SELECT count(*) FROM history_pair_index WHERE cid=? AND fiction=0",(cid,)).fetchone()[0],0)
                self.assertGreater(con.execute("SELECT count(*) FROM history_pair_index WHERE cid=? AND fiction=0",(real,)).fetchone()[0],0)
            self.assertEqual(evolution_view(db)["scanned"],0)
