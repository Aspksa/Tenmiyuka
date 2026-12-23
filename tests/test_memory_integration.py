"""Authenticated loopback checks: selected local notes only enter an explicit cloud send."""
from uuid import uuid4
from urllib.error import HTTPError
import json
import unittest
from unittest.mock import patch
import os

import test_chat
KEY = test_chat.KEY
from chat import Chat

class MemoryIntegrationTests(unittest.TestCase):
    # Reuse the disposable HTTP harness without collecting its entire test class again.
    setUp = test_chat.ChatTests.setUp
    api = test_chat.ChatTests.api

    def test_selected_memory_requires_exact_revision_and_consent(self):
        self.api("connect", key=KEY)
        first = self.api("memory-save", kind="fact", text="Машина проходит осмотр в пятницу")["entry"]
        other = self.api("memory-save", kind="lesson", text="Значение не должно уйти в облако")["entry"]
        self.assertEqual(len(self.calls), 0)
        refs = [{"memoryId": first["memoryId"], "version": first["version"]}]
        params = dict(model="test/model", text="Когда осмотр?", confirmed=True)
        for kwargs in ({"memory": refs}, {"memory": [{"memoryId": first["memoryId"], "version": 999}], "memoryConfirmed": True}):
            with self.assertRaises(HTTPError) as err:
                self.api("send", **params, requestId=str(uuid4()), **kwargs)
            err.exception.close()
        self.assertEqual(len(self.calls), 0)
        without = self.api("send", **params, requestId=str(uuid4()))
        self.assertNotIn(first["text"], json.dumps(self.calls[-1], ensure_ascii=False))
        reqid = str(uuid4())
        selected = self.api("send", **params, requestId=reqid, memory=refs, memoryConfirmed=True)
        payload = json.dumps(self.calls[-1], ensure_ascii=False)
        self.assertIn(first["text"], payload)
        self.assertNotIn(other["text"], payload)
        self.assertNotIn(first["memoryId"], payload)
        self.assertNotEqual(selected["id"], without["id"])
        self.api("memory-revoke", **refs[0])
        recovered = self.api("request-status", requestId=reqid)
        self.assertEqual(recovered["result"]["answer"], selected["answer"])
        self.assertEqual(len(self.calls), 2)
        with self.assertRaises(HTTPError) as err:
            self.api("send", **params, requestId=str(uuid4()), memory=refs, memoryConfirmed=True)
        err.exception.close()
        self.assertEqual(len(self.calls), 2)

    def test_offline_memory_is_not_an_outbound_call(self):
        with patch.dict(os.environ, {"TENMIYUKA_OFFLINE": "1"}):
            service = Chat(self.root, self.db, False, lambda: {})
        result = service.handle("memory-save", {"kind": "fact", "text": "Отчёт по топливу"})
        found = service.handle("memory-search", {"query": "топливо"})
        self.assertEqual(found["entries"][0]["memoryId"], result["entry"]["memoryId"])
        self.assertEqual(self.calls, [])

if __name__ == "__main__":
    unittest.main()
