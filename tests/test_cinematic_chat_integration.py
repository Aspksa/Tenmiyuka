"""Exercise the normal send entry point with the stub provider, not a live Cloud.ru key."""
import unittest
from uuid import uuid4
from unittest.mock import patch

import test_chat
import cloudru
import storage
from persona import SYSTEM_PROMPT
from scene_continuity import scene_hint


class CinematicChatIntegrationTests(unittest.TestCase):
    setUp = test_chat.ChatTests.setUp
    api = test_chat.ChatTests.api

    def send(self, text, **kwargs):
        return self.api("send", model="test/model", text=text, confirmed=True,
                        requestId=str(uuid4()), **kwargs)

    def test_scene_context_is_bounded_to_selected_thread_and_one_call(self):
        self.api("connect", key=test_chat.KEY)
        cid = self.db.append_turn("", "Давай сыграем сцену: мы в тронном зале.",
                                  "*Я сижу на троне.*", "test/model")
        other = self.db.append_turn("", "Проверим код другого проекта.", "Посмотрим журнал.", "test/model")
        text = "Продолжи сцену"
        history = self.db.messages(cid)
        hint = scene_hint(text, history)
        self.assertTrue(hint)
        self.assertNotIn(history[0]["content"], hint)
        self.assertNotIn(history[1]["content"], hint)
        self.send(text, id=cid)
        self.send("А дальше?", id=other)
        self.send("Привет")
        system = [x["messages"][0]["content"][len(SYSTEM_PROMPT):] for x in self.calls]
        self.assertIn(hint, system[0])
        self.assertNotIn(hint, system[1])
        self.assertNotIn(hint, system[2])
        self.assertNotIn("тронном зале", str(self.calls[1]["messages"]))
        self.assertNotIn("тронном зале", str(self.calls[2]["messages"]))
        self.assertEqual(len(self.calls), 3)

    def test_scene_action_saved_and_restart_can_read_raw_reply(self):
        self.api("connect", key=test_chat.KEY)
        answer = "*Я протягиваю тебе ладонь.*\n\n— Потанцуем?"
        with patch.object(cloudru, "complete", return_value=answer) as complete:
            reply = self.send("Дай руку")
            self.assertEqual(complete.call_count, 1)
        self.assertEqual(reply["answer"], answer)
        reopened = storage.Database(self.root)
        reopened.initialize()
        self.assertEqual(reopened.messages(reply["id"])[-1]["content"], answer)
        self.assertEqual(self.api("history", id=reply["id"])["messages"][-1]["content"], answer)
        self.send("Проверь код", id=reply["id"])
        self.assertFalse(scene_hint("Проверь код", reopened.messages(reply["id"])))

    def test_explicit_reality_question_keeps_truthful_answer(self):
        self.api("connect", key=test_chat.KEY)
        cid = self.db.append_turn("", "Дай руку", "*Я протягиваю ладонь.*", "test/model")
        answer = "Я не могу физически тебя коснуться."
        with patch.object(cloudru, "complete", return_value=answer) as complete:
            result = self.send("А физически ты можешь меня коснуться?", id=cid)
            self.assertEqual(complete.call_count, 1)
        self.assertEqual(result["answer"], answer)


if __name__ == "__main__":
    unittest.main()
