"""Offline casebook. Fixtures probe routing, privacy, and mock-output preservation, not prose quality."""
import unittest
from unittest.mock import patch
from uuid import uuid4

import test_chat
from dialogue_context import _HINTS, context_hint
from persona import SYSTEM_PROMPT, TAILS
from persona_reply import review_reply


def turn(user, assistant):
    return [{"role": "user", "content": user}, {"role": "assistant", "content": assistant}]


class DialogueDepthTests(unittest.TestCase):
    def test_reference_is_not_a_license_to_guess(self):
        text = "Вот именно это…"
        fixture = turn("Как продолжить?", "Предлагаю вернуться к танцу.")
        self.assertIn(_HINTS["referent"], context_hint(text, fixture))
        self.assertIn(_HINTS["subtext"], context_hint("Ты же понимаешь…", fixture))
        self.assertIn(_HINTS["subtext"], context_hint(text, fixture, resumed=True))
        for answer in ("Вернёмся к танцу или к прогулке?", "Предлагаю кофе и танцы.",
                       "Я бы предложила это.", "Предлагаю вокзал. А ещё есть рынок.",
                       "Он ответил: «Предлагаю танец».", "Один вариант: 1) сад, 2) зал."):
            with self.subTest(answer=answer):
                self.assertIn(_HINTS["subtext"], context_hint(text, turn("А дальше?", answer)))
        self.assertIn(_HINTS["subtext"], context_hint(text, []))
        self.assertNotIn(_HINTS["referent"], context_hint("Он сказал: «вот именно это»", fixture))
        self.assertNotIn(_HINTS["referent"], context_hint("…", fixture))

    def test_motif_and_phrase_need_two_adjacent_scene_replies(self):
        a = turn("В нашей сцене мы в саду", "*Слегка улыбаюсь.* Дверь ещё открыта.")
        b = turn("Я улыбаюсь тебе", "*Тихо усмехаюсь.* Слышишь?")
        self.assertIn(_HINTS["fresh_scene"], context_hint("Дальше", a+b))
        self.assertNotIn(_HINTS["fresh_scene"], context_hint("Проверь код", a+b))
        self.assertNotIn(_HINTS["fresh_scene"], context_hint("Хочу отдохнуть", a+b))
        unrelated = turn("Проверь пример", "*Слегка улыбаюсь.*")
        self.assertNotIn(_HINTS["fresh_scene"], context_hint("В нашей сцене дождь", unrelated+b))
        c = turn("Я улыбаюсь тебе", "*Не улыбаюсь.* Ладонь неподвижна.")
        self.assertNotIn(_HINTS["fresh_scene"], context_hint("Дальше", a+c))
        c = turn("Я улыбаюсь тебе", "Процитировала: «*Тихо усмехаюсь.*».")
        self.assertNotIn(_HINTS["fresh_scene"], context_hint("Дальше", a+c))
        end = "Там осталась записка с лавандовым конвертом."
        p = turn("В нашей сцене мы в саду", "Первая дверь. "+end)
        q = turn("Я улыбаюсь тебе", "Вторая дверь. "+end)
        hint = context_hint("Дальше", p+q)
        self.assertIn(_HINTS["fresh_scene"], hint)
        self.assertNotIn("лавандов", hint)

    def test_explicit_delivery_feedback_does_not_spill_into_a_new_subject(self):
        h = turn("Пиши проще", "Договорились.")
        self.assertIn(_HINTS["plain_style"], context_hint("А дальше?", h))
        self.assertNotIn(_HINTS["plain_style"], context_hint("Переведи на японский", h))
        self.assertNotIn(_HINTS["plain_style"], context_hint("Дальше", h, resumed=True))
        h = turn("Он попросил: «Пиши проще»", "Услышала.")
        self.assertNotIn(_HINTS["plain_style"], context_hint("А дальше?", h))

    def test_role_preference_is_not_a_real_world_claim(self):
        answer = "В сцене моя героиня предпочла бы сад, но проект лучше сравнить по времени запуска."
        self.assertEqual(review_reply("Что бы ты выбрала?", answer), answer)
        self.assertIn("не выдавай свой вкус", SYSTEM_PROMPT)
        self.assertIn("не испытываю человеческой", review_reply("Ты на самом деле влюблена в меня?", "Я влюблена в тебя."))
        self.assertEqual(TAILS, 30)


class CrossChatFixtureTests(unittest.TestCase):
    setUp = test_chat.ChatTests.setUp
    api = test_chat.ChatTests.api

    def test_two_threads_same_words_different_grounding_one_call_each(self):
        self.api("connect", key=test_chat.KEY)
        one = self.db.append_turn("", "Что дальше?", "Предлагаю открыть альбом.", "test/model")
        two = self.db.append_turn("", "Что дальше?", "Проверить северное крыло или осмотреть сад?", "test/model")
        expected = "Сбавим шаг. Фонарь на повороте ещё горит."
        with patch("cloudru.complete", return_value=expected) as provider:
            for n, (cid, label, forbidden) in enumerate(((one, "referent", "крыло"), (two, "subtext", "альбом")), start=1):
                body = dict(id=cid, text="Вот именно это", model="test/model", confirmed=True, requestId=str(uuid4()))
                self.assertEqual(self.api("send", **body)["answer"], expected)
                self.assertEqual(self.api("send", **body)["answer"], expected)  # receipt recovery
                self.assertEqual(provider.call_count, n)
                messages = provider.call_args.args[-1]
                self.assertIn(_HINTS[label], messages[0]["content"])
                self.assertTrue(messages[0]["content"].startswith(SYSTEM_PROMPT))
                self.assertEqual(messages[-1], {"role":"user", "content":"Вот именно это"})
                self.assertNotIn(forbidden, str(messages[1:]))
                self.assertNotIn("альбом", messages[0]["content"])
                self.assertNotIn("северное крыло", messages[0]["content"])


if __name__ == "__main__":
    unittest.main()
