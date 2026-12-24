"""Integration: current authored worldview, no hidden context, real approval/version."""
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from uuid import uuid4

import test_chat

class Soul3Integration(unittest.TestCase):
    api=test_chat.ChatTests.api
    setUp=test_chat.ChatTests.setUp

    def test_worldview_version_and_model_switch(self):
        old="По замыслу Тэнмиюка в управлении королевством ставит справедливость выше порядка."
        correction="По замыслу Тэнмиюка в управлении королевством ставит порядок выше справедливости."
        question="Какие у тебя ценности и мечты?"
        cid=self.db.append_turn("",old,"Принято.","test/model")
        entries=self.api("experience-list",conversationId=cid)["entries"]
        self.assertEqual(len(entries),1)
        accepted=self.api("experience-accept",experienceId=entries[0]["experienceId"])["entry"]
        self.api("connect",key=test_chat.KEY)
        preview=self.api("recall-preview",id="",text=question,model="test/other")
        ref=next(dict(memoryId=x["memoryId"],version=x["version"]) for x in preview["memories"] if x["memoryId"]==accepted["memoryId"])
        with patch("cloudru.complete",return_value="Ответ") as provider:
            def send(q,**extra):
                return self.api("send",id="",text=q,model="test/model",confirmed=True,requestId=str(uuid4()),**extra)
            send(question)
            self.assertEqual(provider.call_count,1)
            first=provider.call_args.args[-1]
            self.assertIn("не утверждай, что проверила весь локальный дневник",first[0]["content"])
            self.assertNotIn(old,first[-1]["content"])
            with self.assertRaises(HTTPError) as err:
                send(correction,memory=[ref],memoryConfirmed=True)
            self.assertEqual(err.exception.code,409)
            err.exception.close()
            self.assertEqual(provider.call_count,1)
            # Selecting an exact current record sends only that record.
            send(question,memory=[ref],memoryConfirmed=True)
            self.assertEqual(provider.call_count,2)
            self.assertIn(old,provider.call_args.args[-1][-1]["content"])
        self.api("memory-revoke",**ref)
        self.assertFalse(any(x["memoryId"]==ref["memoryId"] for x in self.api("recall-preview",id="",text=question)["memories"]))
