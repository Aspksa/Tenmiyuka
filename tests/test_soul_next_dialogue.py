"""One-turn, local delivery and explicit commitments; no Cloud.ru calls."""
import unittest
from unittest.mock import patch
from uuid import uuid4

import test_chat
from dialogue_context import _HINTS,context_hint
from persona_reply import review_reply


def pair(q,a):
    return [{"role":"user","content":q},{"role":"assistant","content":a}]


class LiveVoice(unittest.TestCase):
    def test_explicit_intent_not_guessed_affect_or_quoted_fiction(self):
        for raw,key in (("Шучу: чайник назначен министром кипятка.","irony"),
                        ("Шутки в сторону, почему светит луна?","serious"),
                        ("Если честно, я боюсь начинать книгу.","confide"),
                        ("Сижу с кофе, хочу просто поболтать.","quiet_chat"),
                        ("Я хотела сказать, что…","room"),("Дело в том, что...","room")):
            self.assertIn(_HINTS[key],context_hint(raw),raw)
        for raw in ('Она сказала: «Если честно, я боюсь начинать книгу».',
                    'Я пошутил?','Если честно, я боюсь начинать книгу. Помоги составить план.',
                    'Если честно, мне страшно?','Мне кажется, что план готов...',
                    'В нашей сцене: если честно, я боюсь начинать книгу.','Ну...'):
            hint=context_hint(raw)
            for key in ("confide","room","quiet_chat","irony"):self.assertNotIn(_HINTS[key],hint,raw)
        self.assertIn(_HINTS["work"],context_hint("Шутки в сторону, посчитай дважды два."))

    def test_requested_depth_matches_cue_not_number_of_words(self):
        for raw,key in (("Быстрый вопрос: где библиотека?","brief"),
                        ("Хочу понять, почему подорожал билет. Разбери это по шагам.","detail")):
            self.assertIn(_HINTS[key],context_hint(raw))
            self.assertNotIn(_HINTS[key],context_hint('Он написал: «'+raw+'».'))
        self.assertNotIn(_HINTS["brief"],context_hint("Быстрый интернет, где он есть?"))

    def test_disagreement_only_on_visible_stance_doesnt_decide_who_is_right(self):
        q="Я не согласен, ведь это название уже занято."
        h=pair("Как назвать книгу?","Я бы выбрала короткое название.")
        self.assertIn(_HINTS["difference"],context_hint(q,h))
        self.assertNotIn("название уже занято",context_hint(q,h))
        for past in ([],pair("Как назвать книгу?",'Автор сказал: «Я бы выбрала А».'),
                     h+pair("Как погода?","Пасмурно.")):
            self.assertNotIn(_HINTS["difference"],context_hint(q,past))
        self.assertNotIn(_HINTS["difference"],context_hint("Я не согласен?",h))

    def test_conversation_promise_only_on_explicit_return_and_matching_sides(self):
        agreed=pair("Давай в следующий раз разберём заголовок.","Договорились, в следующий раз разберём заголовок.")
        bye=pair("До завтра.","До встречи.")
        for q in ("Давай вернёмся к обещанному.","Ты обещала разобрать заголовок. Давай сейчас."):
            hint=context_hint(q,agreed+bye,resumed=True);self.assertIn(_HINTS["promise_now"],hint)
            self.assertNotIn("заголовок",hint)
            for bad in ([],pair("Ты ничего не обещала.","Обещаю разобрать заголовок."),
                        pair("Напиши фразу «Давай в следующий раз разберём заголовок».","Обещаю разобрать заголовок."),
                        pair("Давай в следующий раз разберём заголовок.","Я уже разобрала заголовок."),
                        pair("Давай в следующий раз разберём заголовок.","Обещаю отправить тебе напоминание."),
                        agreed+pair("Уже всё разобрали.","Так и есть.")):
                self.assertIn(_HINTS["promise_unseen"],context_hint(q,bad))
        self.assertIn(_HINTS["promise_unseen"],context_hint("Ты обещала обсудить финал. Давай сейчас.",agreed))
        for q in ("Привет.","Проверь код.","Стоп.","До завтра."):
            self.assertNotIn(_HINTS["promise_now"],context_hint(q,agreed))
        self.assertNotIn(_HINTS["promise_now"],context_hint("Сценка: «Давай вернёмся к обещанному».",agreed))

    def test_ceremony_removed_only_on_plain_greeting(self):
        a="*Склоняю голову в поклоне.* Привет, хозяин. Как дорога?"
        self.assertEqual(review_reply("Привет, лисичка.",a),"Привет, хозяин. Как дорога?")
        for q in ("Сыграем сцену: привет!",'Переведи «Привет».',"Представься как королева.","Привет, поклонись."):
            self.assertEqual(review_reply(q,a),a)
        self.assertEqual(review_reply("Привет",a,pair("Дай руку","*Подаю руку.*")),a)
        good="*Привет из письма:* Здравствуй, хозяин."
        self.assertEqual(review_reply("Добрый день.",good),good)


class ChatRoute(unittest.TestCase):
    setUp=test_chat.ChatTests.setUp
    api=test_chat.ChatTests.api
    def test_actual_send_and_saved_history_keep_proof_model_local(self):
        self.api("connect",key=test_chat.KEY)
        q="Давай вернёмся к обещанному."
        for model,expected in (("test/model","promise_now"),("test/other","promise_unseen")):
            cid=self.db.append_turn("","Давай позже обсудим книгу.","Хорошо, я обещаю обсудить книгу.","test/model")
            with patch("cloudru.complete",return_value="Начнём с названия.") as provider:
                self.api("send",id=cid,text=q,model=model,confirmed=True,requestId=str(uuid4()))
            provider.assert_called_once()
            sent=provider.call_args.args[-1]
            self.assertIn(_HINTS[expected],sent[0]["content"])
            self.assertEqual(sent[-1],{"role":"user","content":q})
            if model=="test/other":self.assertNotIn("Давай позже обсудим книгу",str(sent))
        with patch("cloudru.complete",return_value="*Делаю глубокий реверанс.* Здравствуй, хозяин.") as provider:
            out=self.api("send",text="Доброе утро!",model="test/model",confirmed=True,requestId=str(uuid4()))
        provider.assert_called_once()
        self.assertEqual(self.api("history",id=out["id"])["messages"][-1]["content"],"Здравствуй, хозяин.")
