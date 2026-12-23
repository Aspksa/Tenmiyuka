"""Cross-layer checks for reviewed revisions, open topics and outcome evidence."""
from uuid import uuid4
from urllib.error import HTTPError
import unittest

import test_chat


class GrowthIntegrationTests(unittest.TestCase):
    setUp = test_chat.ChatTests.setUp
    api = test_chat.ChatTests.api

    def send(self, text, **kwargs):
        return self.api("send", model="test/model", text=text, confirmed=True,
                        requestId=str(uuid4()), **kwargs)

    def test_only_confirmed_open_promise_recalled_and_close_invalidates(self):
        self.api("connect",key=test_chat.KEY)
        cid = self.db.append_turn("", "Обсудим отчет завтра.", "Завтра проверю отчет.", "test")
        pending = self.api("experience-list", status="open", conversationId=cid)["entries"]
        promise = next(x for x in pending if x["kind"]=="promise")
        cue = "Что ты обещала?"
        self.assertEqual(self.api("recall-preview",text=cue,offsetMinutes=0)["memories"],[])
        self.api("experience-accept", experienceId=promise["experienceId"])
        notes = self.api("recall-preview",text=cue,offsetMinutes=0)["memories"]
        self.assertEqual(len(notes),1)
        self.assertIn("Выполнение не подтверждено",notes[0]["text"])
        ref = {k:notes[0][k] for k in ("memoryId","version")}
        self.assertEqual(len(self.calls),0)
        self.api("experience-close",experienceId=promise["experienceId"])
        self.assertEqual(self.api("recall-preview",text=cue,offsetMinutes=0)["memories"],[])
        with self.assertRaises(HTTPError) as err:
            self.send(cue,memory=[ref],memoryConfirmed=True)
        err.exception.close()
        self.assertEqual(len(self.calls),0)
        self.api("experience-reopen",experienceId=promise["experienceId"])
        reopened = self.api("recall-preview",text=cue,offsetMinutes=0)["memories"]
        self.assertEqual(len(reopened),1)
        self.assertIn("Выполнение не подтверждено",reopened[0]["text"])
        self.assertEqual(len(self.calls),0)

    def test_verified_positive_advice_can_be_recalled_without_repeat_generation(self):
        cid = self.db.append_turn("", "Что сделать с приложением?", "Сначала перезапусти приложение.", "test")
        self.db.append_turn(cid, "Спасибо, мне понравился ответ.", "Пожалуйста.", "test")
        self.assertFalse(any(x["kind"]=="feedback" for x in self.api("experience-list",conversationId=cid)["entries"]))
        self.db.append_turn(cid, "Перезапустил приложение, заработало.", "Хорошо.", "test")
        entries = self.api("experience-list",conversationId=cid)["entries"]
        result = next(x for x in entries if x["detail"]=="success")
        self.assertIn("Сначала перезапусти приложение.",result["priorQuote"])
        self.assertEqual(self.api("memory-search",query="приложение")["entries"],[])
        self.api("experience-accept",experienceId=result["experienceId"])
        notes=self.api("recall-preview",text="перезапустить приложение",offsetMinutes=0)["memories"]
        self.assertEqual(len(notes),1)
        self.assertIn("Совет из этого диалога",notes[0]["text"])
        self.assertEqual(self.api("recall-preview",text="перезапустить браузер",offsetMinutes=0)["memories"],[])
        self.assertEqual(self.api("recall-preview",text="перезапустить",offsetMinutes=0)["memories"],[])
        self.assertEqual(self.calls,[])

    def test_change_in_preference_is_version_checked_consented(self):
        first = self.db.append_turn("", "Я предпочитаю короткие ответы.", "Поняла, хозяин.", "test")
        one = self.api("experience-list",conversationId=first)["entries"][0]
        self.api("experience-accept",experienceId=one["experienceId"])
        note = self.api("memory-search",query="ответы")["entries"][0]
        second = self.db.append_turn("", "Я предпочитаю подробные ответы.", "Поняла, хозяин.", "test")
        candidate = self.api("experience-list",conversationId=second)["entries"][0]
        self.assertIsNotNone(candidate["replacement"])
        replacement = candidate["replacement"]
        self.assertEqual(replacement["memoryId"],note["memoryId"])
        self.assertEqual(replacement["version"],note["version"])
        self.assertIn("короткие ответы",replacement["text"])
        with self.assertRaises(HTTPError) as err:
            self.api("experience-accept",experienceId=candidate["experienceId"])
        err.exception.close()
        self.api("experience-accept",experienceId=candidate["experienceId"],
                 replace={k:replacement[k] for k in ("memoryId","version")})
        current=self.api("memory-search",query="ответы")["entries"]
        self.assertEqual(len(current),1)
        self.assertIn("подробные ответы",current[0]["text"])
        self.assertEqual(current[0]["memoryId"],note["memoryId"])
        self.assertGreater(current[0]["version"],note["version"])
        self.assertEqual(self.calls,[])

if __name__=="__main__":
    unittest.main()
