"""Loopback tests for local time-aware chat, without provider traffic beyond the stub."""
from datetime import datetime, timezone, timedelta
from unittest.mock import patch
from urllib.error import HTTPError
from uuid import uuid4
import unittest

import test_chat
import chat
from persona import SYSTEM_PROMPT


class DailyChatIntegrationTests(unittest.TestCase):
    setUp = test_chat.ChatTests.setUp
    api = test_chat.ChatTests.api

    def send(self, text, **kwargs):
        return self.api("send", model="test/model", text=text, confirmed=True,
                        requestId=str(uuid4()), **kwargs)

    def test_browser_local_daypart_is_fixed_not_raw_timestamp(self):
        self.api("connect",key=test_chat.KEY)
        now=datetime(2026,12,23,23,0,tzinfo=timezone.utc)
        with patch.object(chat,"_clock",return_value=now):
            self.send("Привет",offsetMinutes=600)
            self.send("Привет",offsetMinutes=-300)
            self.send("Проверь код",offsetMinutes=600)
        morning,evening,task=(x["messages"][0]["content"] for x in self.calls)
        self.assertIn("утр",morning[len(SYSTEM_PROMPT):].lower())
        self.assertIn("вечер",evening[len(SYSTEM_PROMPT):].lower())
        self.assertNotIn("2026-12-23",morning)
        self.assertNotIn("600",morning[len(SYSTEM_PROMPT):])
        self.assertNotIn("утр",task[len(SYSTEM_PROMPT):].lower())
        self.assertEqual(len(self.calls),3)

    def test_selected_thread_can_resume_after_pause(self):
        self.api("connect",key=test_chat.KEY)
        now=datetime(2026,12,23,23,0,tzinfo=timezone.utc)
        cid=self.db.append_turn("", "Обсудим оформление чата", "Начнём с читаемости.", "test/model")
        with self.db._write() as con:
            con.execute("UPDATE messages SET created_utc=? WHERE conversation_id=?",
                        ((now-timedelta(hours=8)).isoformat(),cid))
        with patch.object(chat,"_clock",return_value=now):
            self.send("А дальше?",id=cid,offsetMinutes=600)
        self.assertEqual(len(self.calls),1)
        hint=self.calls[0]["messages"][0]["content"][len(SYSTEM_PROMPT):]
        self.assertIn("вернулся к прежней теме",hint)
        self.assertNotIn("2026-12-23",hint)
        self.assertIn("Обсудим оформление чата",str(self.calls[0]["messages"][1:]))
        self.assertNotIn("оформление чата",hint)

    def test_shared_expression_and_resume_are_selected_only(self):
        cid = self.db.append_turn("", "Наше выражение: маленькими шагами", "Хорошо.", "test")
        entries = self.api("experience-list",conversationId=cid)["entries"]
        shared = next(e for e in entries if e["detail"]=="expression")
        self.assertEqual(self.api("recall-preview",text="Наши выражения",offsetMinutes=600)["memories"],[])
        self.api("experience-accept",experienceId=shared["experienceId"])
        notes = self.api("recall-preview",text="Наши выражения",offsetMinutes=600)["memories"]
        self.assertEqual(len(notes),1)
        self.assertIn("маленькими шагами",notes[0]["text"])
        self.assertEqual(len(self.api("recall-preview",text="Продолжим",offsetMinutes=600)["turns"]),1)
        self.assertEqual(self.api("recall-preview",id=cid,text="Продолжим",offsetMinutes=600)["turns"],[])
        self.assertEqual(self.api("recall-preview",text="Давай",offsetMinutes=600)["turns"],[])
        self.assertEqual(self.calls,[])

    def test_timezone_validation_and_legacy_no_guess(self):
        self.api("connect",key=test_chat.KEY)
        for offset in (True,"600",841,-841):
            with self.assertRaises(HTTPError) as err:
                self.send("Привет",offsetMinutes=offset)
            err.exception.close()
        self.assertEqual(self.calls,[])
        self.send("Привет")
        hint=self.calls[0]["messages"][0]["content"][len(SYSTEM_PROMPT):]
        self.assertNotIn("утрен",hint)
        self.assertNotIn("вечерн",hint)
        self.assertEqual(len(self.calls),1)

if __name__=="__main__":
    unittest.main()
