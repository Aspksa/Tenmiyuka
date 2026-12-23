"""Finite local conversation choices. No model quality or sentience inferred."""
import unittest
from unittest.mock import patch
from uuid import uuid4

from dialogue_context import _HINTS, context_hint
from persona import CHARACTER_COMPASS, SYSTEM_PROMPT, TAILS
import test_chat


def pair(u,a):
    return [{"role":"user","content":u},{"role":"assistant","content":a}]


class Compass(unittest.TestCase):
    def test_authored_values_and_one_local_choice_not_generic_work(self):
        self.assertEqual(TAILS,30)
        self.assertEqual(len(CHARACTER_COMPASS),4)
        for label,sentence in CHARACTER_COMPASS:
            self.assertEqual(SYSTEM_PROMPT.count(sentence),1,label)
        q="Как бы ты сама поступила: признать ошибку или промолчать?"
        self.assertIn(_HINTS["choice_cost"],context_hint(q))
        self.assertNotIn(_HINTS["choice_cost"],context_hint("Проверь код. "+q))
        self.assertNotIn(_HINTS["choice_cost"],context_hint("Она спросила: «"+q+"»"))
        self.assertNotIn(_HINTS["choice_cost"],context_hint("Что бы ты выбрала: кофе или чай или воду?"))
        self.assertIn(_HINTS["truce"],context_hint("Давай останемся каждый при своём."))
        self.assertIn(_HINTS["room"],context_hint("Я вообще-то…"))
        self.assertNotIn(_HINTS["room"],context_hint("Я вообще-то хочу чаю."))

    def test_own_error_needs_two_exact_claims_about_same_event(self):
        q="Ты перепутала день."
        h=pair("У меня встреча в среду.","Значит, встреча в пятницу.")
        actual=context_hint(q,h)
        self.assertIn(_HINTS["misread"],actual)
        self.assertNotIn("пятницу",actual)
        for other in ([],pair("Встреча в среду.","Экзамен в пятницу."),
                      pair("Встреча в среду?","Встреча в пятницу."),
                      pair("Встреча в среду.","Встреча в среду."),
                      pair("Мне сказали «Встреча в среду».","Встреча в пятницу."),
                      h+pair("Как дела?", "Хорошо.")):
            self.assertIn(_HINTS["check_error"],context_hint(q,other))
            self.assertNotIn(_HINTS["misread"],context_hint(q,other))
        self.assertNotIn(_HINTS["misread"],context_hint(q,h,resumed=True))

    def test_humor_needs_authorized_source_not_claim_by_model(self):
        ask="Подхвати нашу шутку!"
        q="Наша шутка: чайник назначен министром кипятка."
        self.assertIn(_HINTS["joke_echo"],context_hint(ask,pair(q,"Смешно.")))
        self.assertNotIn("чайник",context_hint(ask,pair(q,"Смешно.")))
        for h in ([],pair("Привет!",q),pair("Он сказал: «"+q+"»","Ясно.")):
            self.assertIn(_HINTS["no_joke"],context_hint(ask,h))
        self.assertIn(_HINTS["no_joke"],context_hint(ask,pair(q,"Смешно."),resumed=True))
        self.assertNotIn(_HINTS["joke_echo"],context_hint("Проверь код.",pair(q,"Смешно.")))

    def test_return_to_named_topic_not_fabricated_familiarity(self):
        q="Давай снова поговорим про маяки."
        h=pair("Хочу поговорить про маяки.", "Начнём с истории.")
        self.assertIn(_HINTS["familiar"],context_hint(q,h))
        self.assertNotIn("маяки",context_hint(q,h))
        for other in ([],pair("Привет!","Хочу поговорить про маяки."),
                      pair("Хочу поговорить про погоду.","Тогда маяки!"),
                      h+pair("Давай о другом.","Слушаю.")):
            self.assertIn(_HINTS["no_trail"],context_hint(q,other))
        self.assertIn(_HINTS["no_trail"],context_hint(q,h,resumed=True))

    def test_mixed_emotions_scoped_to_authored_character_never_owner(self):
        q="В этой сцене ты рада, но сомневаешься."
        self.assertIn(_HINTS["mixed_scene"],context_hint(q))
        for text in ("В этой сцене я рад, но сомневаюсь.","Я рад, но сомневаюсь.",
                     "В этой сцене ты рада, но сомневаешься?", "Объясни фразу «"+q+"».",
                     "Ты ИИ?", "Проверь ошибку.", "Дальше"):
            self.assertNotIn(_HINTS["mixed_scene"],context_hint(text,pair(q,"Смотрю на дверь.")))


class CompassHttp(unittest.TestCase):
    setUp=test_chat.ChatTests.setUp
    api=test_chat.ChatTests.api
    def test_real_send_sees_error_same_model_only_and_no_new_calls(self):
        self.api("connect",key=test_chat.KEY)
        q="Ты назвала не тот день."
        for model,expected in (("test/model","misread"),("test/other","check_error")):
            cid=self.db.append_turn("","Урок в среду.","Поняла, урок во вторник.","test/model")
            with patch("cloudru.complete",return_value="Уточню день.") as provider:
                self.api("send",id=cid,text=q,model=model,confirmed=True,requestId=str(uuid4()))
            provider.assert_called_once()
            messages=provider.call_args.args[-1]
            self.assertIn(_HINTS[expected],messages[0]["content"])
            self.assertEqual(messages[-1],{"role":"user","content":q})
            if model=="test/other":
                self.assertNotIn("вторник",str(messages))
                self.assertNotIn(_HINTS["misread"],messages[0]["content"])
