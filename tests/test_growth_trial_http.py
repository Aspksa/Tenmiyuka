"""Selected lesson → ordinary answer → explicit feedback → revoke, over local HTTP."""
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from uuid import uuid4

import test_chat


class GrowthTrialHTTP(unittest.TestCase):
    setUp = test_chat.ChatTests.setUp
    api = test_chat.ChatTests.api

    def send(self, text, **kwargs):
        return self.api("send", model="test/model", text=text, confirmed=True,
                        requestId=str(uuid4()), **kwargs)

    def make_rule(self):
        cid=self.db.append_turn("", "Задавай один вопрос за раз.", "Хорошо.", "test/model")
        (candidate,)=self.api("experience-list", conversationId=cid)["entries"]
        self.api("experience-accept",experienceId=candidate["experienceId"])
        (note,)=self.api("memory-search")["entries"]
        return {k:note[k] for k in ("memoryId","version")}

    def test_trial_is_not_auto_use_success_or_retry(self):
        self.api("connect",key=test_chat.KEY);ref=self.make_rule()
        self.assertFalse(self.api("memory-ledger")["lessonTrials"]["entries"])
        self.send("Как начать разговор?")
        self.assertFalse(self.api("memory-ledger")["lessonTrials"]["entries"])
        with self.assertRaises(HTTPError) as err:
            self.send("Помоги с вопросами",memory=[ref])
        err.exception.close()
        self.assertEqual(len(self.calls),1)
        with patch("cloudru.complete",return_value="Какой формат нужен? Какую тему выбрать?") as provider:
            rid=str(uuid4());body={"model":"test/model","text":"Помоги выбрать тему", "confirmed":True, "requestId":rid,
                                   "memory":[ref],"memoryConfirmed":True}
            answer=self.api("send",**body)
            self.assertEqual(self.api("send",**body)["answer"],answer["answer"])
            provider.assert_called_once()
        (trial,)=self.api("memory-ledger")["lessonTrials"]["entries"]
        self.assertEqual((trial["memoryId"],trial["version"],trial["formatCheck"],trial["outcome"],trial["rating"]),
                         (ref["memoryId"],ref["version"],"one_question_limit_exceeded","unknown","none"))
        self.send("Мне не понравился ответ",id=answer["id"])
        (trial,)=self.api("memory-ledger")["lessonTrials"]["entries"]
        self.assertEqual((trial["rating"],trial["outcome"]),("dislike","unknown"))
        self.assertNotIn("Какой формат нужен",str(trial))
        self.api("memory-revoke",**ref)
        self.assertFalse(self.api("memory-ledger")["lessonTrials"]["entries"])
        with self.assertRaises(HTTPError) as err:
            self.send("Ещё",memory=[ref],memoryConfirmed=True)
        err.exception.close()
        self.assertEqual(len(self.calls),2)

    def test_receipt_fault_does_not_repeat_charge_or_lose_reply(self):
        self.api("connect",key=test_chat.KEY);ref=self.make_rule()
        rid=str(uuid4());body={"model":"test/model","text":"Вопрос", "confirmed":True, "requestId":rid,
                               "memory":[ref],"memoryConfirmed":True}
        with patch("storage.record_trials",side_effect=ValueError("test local receipt")):
            first=self.api("send",**body)
        self.assertEqual(self.api("request-status",requestId=rid)["result"]["answer"],first["answer"])
        self.api("send",**body)
        self.assertEqual(len(self.calls),1)
        self.assertFalse(self.api("memory-ledger")["lessonTrials"]["entries"])


class CharacterGrowthUpgrade(unittest.TestCase):
    def test_existing_character_ledger_migrates_only_observed_current_version(self):
        import storage
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from memory_ledger import CHARACTER_REVISION_MIGRATION, view
        from experience import Experience
        from lesson_review import trial_view
        with TemporaryDirectory() as tmp:
            db=storage.Database(Path(tmp));old=storage.MIGRATIONS[:storage.MIGRATIONS.index(CHARACTER_REVISION_MIGRATION)]
            with patch.object(storage,"MIGRATIONS",old),patch.object(storage,"VERSION",len(old)),patch.object(storage.Database,"_state",return_value={}):
                db.initialize();x=Experience(db)
                cid=db.append_turn("","По замыслу Тэнмиюка предпочитает чай.","Поняла.","test/model")
                (e,)=x.handle("experience-list",{"conversationId":cid})["entries"]
                x.handle("experience-accept",{"experienceId":e["experienceId"]})
                cid=db.append_turn("","По замыслу Тэнмиюка теперь предпочитает кофе.","Хорошо.","test/model")
                (e,)=x.handle("experience-list",{"conversationId":cid})["entries"]
                x.handle("experience-accept",{"experienceId":e["experienceId"],"replace":{k:e["replacement"][k] for k in ("memoryId","version")}})
            db.initialize();self.assertEqual(db.status()["schema"],storage.VERSION)
            entry=view(db)["entries"][0]
            self.assertEqual(entry["characterHistory"][0]["version"],2)
            self.assertEqual(len(entry["characterHistory"]),1)
            self.assertFalse(trial_view(db)["entries"])
            self.assertTrue(list((db.path.parent/"backups").glob("*.sqlite3")))
