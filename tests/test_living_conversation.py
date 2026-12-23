"""Offline long dialogue acceptance through /api/send, not a model-quality claim.

Each stub response is intentional and the resulting prompt, persistence, consent,
and request idempotency are observed. Nothing is sent to Cloud.ru.
"""
import unittest
from unittest.mock import patch
from uuid import uuid4
from urllib.error import HTTPError

import test_chat
from persona import SYSTEM_PROMPT
from persona_reply import review_reply


class LivingReplyTests(unittest.TestCase):
    def test_direct_address_without_ceremony_and_truth_without_template(self):
        self.assertIn("30", review_reply("Тэнмиюка, сколько у тебя хвостов?", "Двенадцать."))
        self.assertEqual("Меня зовут Тэнмиюка, хозяин.",
                         review_reply("Тэнмиюка, как тебя зовут?", "Я Мирай."))
        factual = "Я ИИ, хозяин. В нашей сцене я королева."
        self.assertEqual(review_reply("Тэнмиюка, ты ИИ?", factual), factual)
        self.assertIn("ИИ-помощница", review_reply("Ты настоящий человек?", "Да, я настоящий человек."))
        self.assertIn("физического тела", review_reply("У тебя настоящее тело?", "Да, у меня есть настоящее тело."))
        self.assertIn("физического тела", review_reply("Ты можешь физически коснуться?", "Да, я могу физически коснуться тебя."))
        quoted = 'Объясни реплику «Тэнмиюка, ты ИИ?»'
        self.assertEqual(review_reply(quoted, "Я настоящая королева."), "Я настоящая королева.")


class LivingConversationIntegration(unittest.TestCase):
    setUp = test_chat.ChatTests.setUp
    api = test_chat.ChatTests.api

    def test_long_multimode_dialogue_does_not_invent_new_actions_or_repeat_provider(self):
        self.api("connect", key=test_chat.KEY)
        # A separate thread's content must never enter the prompt automatically.
        self.db.append_turn("", "У меня отдельная тема: секретный вымышленный артефакт QZ8472", "Записано.", "test/model")
        turns = (
            ("Привет, Тэнмиюка", "Добрый день, хозяин. Что у тебя сегодня интересного?", False),
            ("Я хочу просто поговорить", "Расскажи, о чём подумал сегодня.", False),
            ("Что бы ты выбрала?", "Я бы выбрала тихий сад: там меньше суеты.", False),
            ("Давай сыграем сцену: мы в саду.", "*Я присаживаюсь у фонтана.* — Здесь тихо.", True),
            ("Я улыбаюсь тебе", "*Поднимаю взгляд.* — А что тебя развеселило?", True),
            ("Мы перешли в библиотеку", "*Открываю дверь библиотеки.* — Выбирай книгу.", True),
            ("Продолжи сцену", "*Протягиваю тебе книгу.* — В ней сказка о старом королевстве.", True),
            ("Я улыбаюсь тебе", "— У этой истории странный финал, хозяин.", True),
            ("Продолжи сцену", "*Переворачиваю страницу.* — Вот письмо.", True),
            ("Отпусти меня", "*Я отступаю.*", False),
            ("Ты ИИ?", "Я ИИ, хозяин. Наши сцены вымышлены.", False),
            ("Проверь код", "Нужен файл или сообщение об ошибке.", False),
            ("Спасибо", "Пожалуйста, хозяин.", False),
        )
        cid = ""
        prompts = []
        with patch("cloudru.complete") as provider:
            def reply(key, model, messages):
                index = len(prompts)
                # Preserve observed prompt for inspection before returning text.
                prompts.append(messages)
                return turns[index][1]
            provider.side_effect = reply
            for user, expected, fictional in turns:
                request = {"id":cid,"model":"test/model","text":user,"confirmed":True,"requestId":str(uuid4())}
                result = self.api("send", **request)
                cid = result["id"]
                self.assertEqual(result["answer"], expected)
                self.assertEqual(self.api("send", **request)["answer"], expected)
                system = prompts[-1][0]["content"]
                self.assertIn(SYSTEM_PROMPT, system)
                from dialogue_context import _HINTS
                self.assertEqual(_HINTS["scene"] in system[len(SYSTEM_PROMPT):], fictional, user)
                self.assertNotIn("QZ8472", str(prompts[-1]))
                self.assertNotIn(test_chat.KEY, str(prompts[-1]))
            self.assertEqual(provider.call_count, len(turns))
            with self.assertRaises(HTTPError) as err:
                self.api("send", id=cid,model="test/model",text="Ещё",confirmed=False,requestId=str(uuid4()))
            err.exception.close()
            self.assertEqual(provider.call_count, len(turns))
        self.assertEqual(len(self.api("history",id=cid)["messages"]), 2*len(turns))


class LivingUpgradeTests(unittest.TestCase):
    def test_existing_database_upgrade_preserves_conversation_and_notes(self):
        import storage
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from memory import Memory
        from memory_ledger import REACTION_SOURCE_MIGRATION
        with TemporaryDirectory() as tmp:
            db = storage.Database(Path(tmp))
            previous = storage.MIGRATIONS[:storage.MIGRATIONS.index(REACTION_SOURCE_MIGRATION)]
            with patch.object(storage,"MIGRATIONS",previous), patch.object(storage,"VERSION",len(previous)), patch.object(storage.Database,"_state",return_value={}):
                db.initialize()
                cid = db.append_turn("", "Обсудим книги?", "В книге интересная глава.", "test/model")
                note = Memory(db).save({"kind":"fact","text":"Моя личная заметка"})["entry"]
            db.initialize()
            self.assertEqual(db.status()["schema"], storage.VERSION)
            self.assertEqual(db.messages(cid)[-1]["content"], "В книге интересная глава.")
            self.assertEqual(Memory(db).search()["entries"][0]["memoryId"], note["memoryId"])
            with db._connect() as con:
                self.assertEqual(con.execute("SELECT count(*) FROM reaction_context").fetchone()[0],0)
            self.assertTrue(list((db.path.parent / "backups").glob("*.sqlite3")))
