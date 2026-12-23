"""Loopback tests for local suggestions and exact explicit Cloud.ru context."""
import json
import unittest
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from urllib.error import HTTPError

import test_chat


class RecallIntegrationTests(unittest.TestCase):
    setUp = test_chat.ChatTests.setUp
    api = test_chat.ChatTests.api

    def send(self, text, **kwargs):
        return self.api("send", model="test/model", text=text, confirmed=True,
                        requestId=str(uuid4()), **kwargs)

    def test_preview_selects_yesterday_and_only_confirmed_sources_leave(self):
        self.api("connect", key=test_chat.KEY)
        old = self.db.append_turn("", "Обсудили оформление шрифта", "Согласовали крупные заголовки", "test/model")
        new = self.db.append_turn("", "Новый диалог", "Ответ о другом", "test/model")
        yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(timespec="milliseconds")
        with self.db._write() as con:
            con.execute("UPDATE messages SET created_utc=? WHERE conversation_id=?", (yesterday, old))
            con.execute("UPDATE conversations SET updated_utc=? WHERE id=?", (yesterday, old))
        cue = "О чём вчера говорили?"
        preview = self.api("recall-preview", id=new, text=cue, offsetMinutes=0)
        self.assertEqual(len(preview["turns"]), 1, preview)
        turn = preview["turns"][0]
        self.assertEqual(turn["conversationId"], old)
        self.assertIn("Обсудили оформление шрифта", turn["text"])
        self.assertEqual(len(self.calls), 0)
        self.assertEqual(self.api("recall-preview", id=new, text="Привет", offsetMinutes=0)["turns"], [])
        refs = [{k:turn[k] for k in ("conversationId","userId","assistantId","digest")}]
        with self.assertRaises(HTTPError) as err:
            self.send(cue, id=new, recall=refs)
        err.exception.close()
        self.assertEqual(len(self.calls), 0)
        self.send(cue, id=new)
        self.assertNotIn("Обсудили оформление шрифта",json.dumps(self.calls[-1],ensure_ascii=False))
        self.send(cue, id=new, recall=refs, recallConfirmed=True)
        self.assertIn(turn["text"], self.calls[-1]["messages"][-1]["content"])
        self.assertEqual(len(self.calls), 2)
        self.api("delete", id=old)
        with self.assertRaises(HTTPError) as err:
            self.send(cue, id=new, recall=refs, recallConfirmed=True)
        err.exception.close()
        self.assertEqual(len(self.calls), 2)

    def test_dislikes_are_exact_local_candidates(self):
        cid = self.db.append_turn("", "Меня раздражают шаблонные фразы.", "Поняла, хозяин.", "test")
        entries = self.api("experience-list", conversationId=cid)["entries"]
        self.assertEqual(len(entries),1)
        self.assertEqual(entries[0]["kind"],"preference")
        self.assertEqual(entries[0]["quote"],"Меня раздражают шаблонные фразы.")
        self.assertEqual(self.api("memory-search")["entries"],[])
        self.assertEqual(self.calls,[])

    def test_matching_confirmed_memory_without_background_cloud(self):
        self.api("connect", key=test_chat.KEY)
        note = self.api("memory-save",kind="fact",text="Для шрифтов люблю крупные заголовки")["entry"]
        self.api("memory-save",kind="fact",text="Кофе без сахара")
        preview = self.api("recall-preview", text="Как сделать крупные заголовки и шрифты?", offsetMinutes=0)
        self.assertIn(note["memoryId"],[x["memoryId"] for x in preview["memories"]])
        self.assertEqual(len(self.calls),0)
        self.assertEqual(preview["turns"],[])

if __name__ == "__main__":
    unittest.main()
