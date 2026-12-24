import unittest
from uuid import uuid4

import test_chat
from dialogue_context import context_hint, _HINTS


class SoulDelivery(unittest.TestCase):
    def test_explicit_one_turn_only(self):
        for raw,key in (
            ("Дай мне выговориться, без советов.", "hear_me"),
            ("Ответь мне нежно, но без пафоса", "plain_warmth"),
            ("Скажи по-своему, без дежурных комплиментов", "plain_warmth"),
            ("Ты сама как считаешь, не поддакивай", "royal_stance"),
            ("Я пошутил, подыграй", "shared_jest"),
            ("В этой сцене: пусть королева постепенно оттает", "scene_shift"),
        ):
            with self.subTest(raw=raw):
                self.assertIn(_HINTS[key],context_hint(raw))
                for other in ("Он сказал: «"+raw+"».","Не "+raw,raw+" И проверь код."):
                    self.assertNotIn(_HINTS[key],context_hint(other))

class SoulDeliveryHTTP(unittest.TestCase):
    setUp = test_chat.ChatTests.setUp
    api = test_chat.ChatTests.api

    def test_listen_then_task(self):
        self.api("connect",key=test_chat.KEY)
        def send(q,**kw):
            return self.api("send",model="test/model",text=q,confirmed=True,requestId=str(uuid4()),**kw)
        a=send("Дай мне выговориться")
        send("Проверь код",id=a["id"])
        self.assertIn(_HINTS["hear_me"],self.calls[0]["messages"][0]["content"])
        self.assertNotIn(_HINTS["hear_me"],self.calls[1]["messages"][0]["content"])
