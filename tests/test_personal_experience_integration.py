"""Cross-layer checks for conversation style and local, confirmed personal experience."""
import json
import unittest
from uuid import uuid4
from unittest.mock import patch
from urllib.error import HTTPError

import test_chat
import storage


class PersonalExperienceIntegrationTests(unittest.TestCase):
    setUp = test_chat.ChatTests.setUp
    api = test_chat.ChatTests.api

    def send(self, text, **kwargs):
        return self.api("send", model="test/model", text=text, confirmed=True,
                        requestId=str(uuid4()), **kwargs)

    def test_preference_candidates_are_local_and_selected_only(self):
        self.api("connect", key=test_chat.KEY)
        result = self.send("Я предпочитаю короткие ответы.")
        candidates = self.api("experience-list")["entries"]
        pref = next(c for c in candidates if c["kind"] == "preference" and c["sourceId"] == result["id"])
        self.assertIn("Я предпочитаю короткие ответы", pref["quote"])
        self.assertEqual(self.api("memory-search")["entries"], [])
        self.send("Что нового?")
        self.assertNotIn(pref["quote"], json.dumps(self.calls[-1], ensure_ascii=False))
        self.api("experience-accept", experienceId=pref["experienceId"])
        notes = self.api("memory-search", query="ответы")["entries"]
        self.assertTrue(notes)
        note = notes[0]
        self.send("Что нового?", memory=[{"memoryId":note["memoryId"], "version":note["version"]}],
                  memoryConfirmed=True)
        self.assertIn(note["text"], json.dumps(self.calls[-1], ensure_ascii=False))
        self.assertEqual(len(self.calls), 3)

    def test_scene_real_world_and_uncertain_short_message(self):
        self.api("connect", key=test_chat.KEY)
        result = self.send("Дай руку")
        scene = self.calls[-1]["messages"][0]["content"]
        self.assertIn("Вероятна игра", scene)
        self.send("Ты можешь физически коснуться моей руки?", id=result["id"])
        real = self.calls[-1]["messages"][0]["content"]
        self.assertIn("реальной возможности", real)
        self.assertFalse("Вероятна игра" in real)
        self.send("ну?", id=result["id"])
        from persona import SYSTEM_PROMPT
        self.assertEqual(self.calls[-1]["messages"][0]["content"], SYSTEM_PROMPT)
        self.assertEqual(len(self.calls), 3)

    def test_experience_failure_does_not_repeat_or_lose_successful_chat(self):
        self.api("connect", key=test_chat.KEY)
        rid = str(uuid4())
        body = {"model":"test/model","text":"Мне нравятся короткие ответы.","confirmed":True,"requestId":rid}
        with patch.object(storage, "record_turn", side_effect=ValueError("test extraction fault")):
            result = self.api("send", **body)
        self.assertEqual(self.api("request-status", requestId=rid)["result"]["answer"], result["answer"])
        self.assertEqual(self.api("send", **body)["id"], result["id"])
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(len(self.api("history", id=result["id"])["messages"]), 2)


if __name__ == "__main__":
    unittest.main()
