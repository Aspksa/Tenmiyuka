"""One-turn, grounded conversational direction; no new model calls or storage."""
import unittest
from unittest.mock import patch
from uuid import uuid4

import test_chat
from dialogue_context import _HINTS,context_hint


def history(q,a):return [{"role":"user","content":q},{"role":"assistant","content":a}]


class LivingDialogue(unittest.TestCase):
    def test_depth_tracks_author_request_and_actual_reply(self):
        tiny=history("Какую сцену выбрать?","Я бы оставила встречу у пристани.")
        long=history("Что делает сцену интереснее?","Важнее то, что меняется после встречи. Если мы видим решение героини, следующая сцена начинается уже в другом положении.")
        self.assertIn(_HINTS["unfold_one"],context_hint("А теперь можно чуть глубже?",tiny))
        self.assertIn(_HINTS["compress_one"],context_hint("А теперь одной фразой?",long))
        for past in ([],tiny[:-1],history("Привет","Какой вариант?"),history("Давай поговорим","Хорошо, я слушаю."),
                     history("Какой путь?","Пешком или на автобусе."),history("Дай руку","Я подаю тебе руку.")):
            self.assertNotIn(_HINTS["unfold_one"],context_hint("Раскрой эту мысль.",past))
        self.assertNotIn(_HINTS["unfold_one"],context_hint("Можно чуть глубже?",tiny,resumed=True))
        self.assertNotIn(_HINTS["compress_one"],context_hint("Сведи это к одной мысли",tiny))
        self.assertNotIn(_HINTS["unfold_one"],context_hint("Переведи: «Давай глубже».",tiny))
    def test_contrasts_and_tone_are_author_sourced(self):
        q="Думал, что поезд задержится, а оказалось, он приехал раньше."
        self.assertIn(_HINTS["contrast_detail"],context_hint(q))
        self.assertNotIn("поезд",context_hint(q))
        for other in ("Поезд задержался.","Это неожиданно?","А если: "+q,'В записке: «'+q+'»'):
            self.assertNotIn(_HINTS["contrast_detail"],context_hint(other))
        self.assertIn(_HINTS["gentle_subtext"],context_hint("Ответь нежно, только оставь это между строк."))
        self.assertNotIn(_HINTS["gentle_subtext"],context_hint("Она смутилась и поставила чашку."))
        for q in ("Пошути про мой вечный список дел, но не про меня.",
                  "Подшути над нашим остывшим чаем, только не над людьми."):
            got=context_hint(q);self.assertIn(_HINTS["kind_target"],got);self.assertNotIn(_HINTS["humor"],got)
        self.assertNotIn(_HINTS["kind_target"],context_hint("Пошути над моей сестрой."))
        self.assertIn(_HINTS["tone_reset"],context_hint("Ладно, пошутили. А как всё было?"))
        self.assertNotIn(_HINTS["tone_reset"],context_hint("Привет!"))
    def test_two_sided_specificity_and_independence(self):
        h=history("Я говорил про очередь и билеты.","Меня заинтересовали билеты.")
        q="Я не про билеты, а про очередь."
        self.assertIn(_HINTS["user_focus"],context_hint(q,h))
        self.assertNotIn("билеты",context_hint(q,h))
        for past in (history("Я говорил про билеты.","Меня заинтересовали билеты."),
                     history("Я говорил про очередь.","Меня заинтересовала пристань."),[]):
            self.assertNotIn(_HINTS["user_focus"],context_hint(q,past))
        h=history("Я считаю, этот финал точнее.","Да, так можно написать.")
        q="Скажи мягко, но не поддакивай."
        self.assertIn(_HINTS["warm_reason"],context_hint(q,h))
        self.assertIn(_HINTS["missing_thesis"],context_hint(q,h,resumed=True))
        self.assertNotIn(_HINTS["warm_reason"],context_hint(q,history("Как ты думаешь?","Я считаю, этот финал точнее.")))


class Wire(unittest.TestCase):
    setUp=test_chat.ChatTests.setUp
    api=test_chat.ChatTests.api
    def test_single_mocked_send_keeps_original_message_and_same_model_scope(self):
        self.api("connect",key=test_chat.KEY)
        q="Я не про билеты, а про очередь."
        for model in ("test/model","test/other"):
            cid=self.db.append_turn("","Я говорил про очередь и билеты.","Меня заинтересовали билеты.","test/model")
            with patch("cloudru.complete",return_value="Тогда важно, почему очередь не двигалась.") as provider:
                self.api("send",id=cid,text=q,model=model,confirmed=True,requestId=str(uuid4()))
            provider.assert_called_once();messages=provider.call_args.args[-1]
            self.assertEqual(messages[-1],{"role":"user","content":q})
            self.assertEqual(_HINTS["user_focus"] in messages[0]["content"],model=="test/model")
            self.assertNotIn("билеты",messages[0]["content"])
