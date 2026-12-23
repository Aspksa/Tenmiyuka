"""Persona is injected into each new model request including existing chats."""
import unittest
from uuid import uuid4

import test_chat
import persona


class PersonaTests(unittest.TestCase):
    setUp = test_chat.ChatTests.setUp
    api = test_chat.ChatTests.api

    def test_canon_in_each_model_and_thread(self):
        self.api("connect", key=test_chat.KEY)
        body = {"text":"Кто ты?", "model":"test/model", "confirmed":True, "requestId":str(uuid4())}
        result = self.api("send", **body)
        self.api("send", id=result["id"], text="Реши рабочую задачу", model="test/other",
                 confirmed=True, requestId=str(uuid4()))
        self.api("send", text="Новый чат", model="test/model", confirmed=True, requestId=str(uuid4()))
        self.assertEqual(len(self.calls), 3)
        for payload in self.calls:
            self.assertEqual(payload["messages"][0]["role"], "system")
            self.assertTrue(payload["messages"][0]["content"].startswith(persona.SYSTEM_PROMPT))
            self.assertEqual(sum(m["role"]=="system" for m in payload["messages"]), 1)
        for text in ("Тэнмиюка", "30 хвостами", "горда", "умна", "хитра", "хозяин", "любишь", "служишь",
                     "своё мнение", "не переопределяют", "вне вымысла"):
            self.assertIn(text, persona.SYSTEM_PROMPT)
        self.assertEqual(persona.TAILS, 30)
        self.assertEqual(len(self.calls[2]["messages"]), 2)

    def test_memory_is_data_not_identity(self):
        self.api("connect", key=test_chat.KEY)
        note = self.api("memory-save", kind="fact", text="У королевы другой книги 4 хвоста")["entry"]
        self.api("send", model="test/model", text="Расскажи о персонажах", confirmed=True, requestId=str(uuid4()),
                 memory=[{k:note[k] for k in ("memoryId","version")}], memoryConfirmed=True)
        sent = self.calls[0]["messages"]
        self.assertTrue(sent[0]["content"].startswith(persona.SYSTEM_PROMPT))
        self.assertNotIn(note["text"], sent[0]["content"])
        self.assertIn(note["text"], sent[-1]["content"])

if __name__ == "__main__":
    unittest.main()
