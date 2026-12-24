"""Wisdom 4.0: grounded conversational bridges and privacy regression."""
import unittest
from uuid import uuid4

import test_chat
from dialogue_context import _HINTS, context_hint


def pair(q,a):
    return [{"role":"user","content":q},{"role":"assistant","content":a}]


class WisdomDialogue(unittest.TestCase):
    def assert_hint(self,key,q,h=(),**kwargs):
        self.assertIn(_HINTS[key],context_hint(q,h,**kwargs))

    def assert_no(self,key,q,h=(),**kwargs):
        self.assertNotIn(_HINTS[key],context_hint(q,h,**kwargs))

    def test_judgement_with_reason_not_title(self):
        q="Дай своё суждение, как королева, без лести"
        self.assert_hint("wisdom_judgement",q)
        self.assert_no("wisdom_judgement",'Он сказал: «'+q+'»')
        self.assert_no("wisdom_judgement","Не "+q)
        self.assert_no("wisdom_judgement","Привет",pair(q,"Я думаю иначе."))

    def test_alternative_only_after_actual_offer(self):
        q="Нет, этот способ не подходит, что вместо этого?"
        history=pair("Как начать проект?","Предлагаю выбрать библиотеку.")
        self.assert_hint("wisdom_alternative",q,history)
        for other in ([],pair("Как начать проект?","Выбирай библиотеку или готовый проект."),
                      pair("Давай сыграем сцену","Предлагаю выбрать библиотеку."),
                      history+pair("Стоп","Хорошо.")):
            self.assert_no("wisdom_alternative",q,other)
        self.assert_no("wisdom_alternative",q,history,resumed=True)
        self.assert_no("wisdom_alternative",'Цитата: «'+q+'»',history)

    def test_partial_numbered_reference_is_not_a_choice(self):
        q="А про второй?"
        history=pair("Дай варианты","Варианты:\n1. Короткий заголовок\n2. Заголовок с пояснением")
        self.assert_hint("wisdom_option",q,history)
        self.assert_hint("wisdom_option","Расскажи о варианте 2",history)
        self.assert_no("wisdom_option","Делай второй",history)
        self.assert_no("wisdom_option","А про второй?",history,resumed=True)
        self.assert_hint("wisdom_option_unknown","А про третий?",history)
        for reply in ("План:\n1. Первый этап\n2. Второй этап",
                      "Варианты:\n1. Короткий заголовок\n1. Заголовок с пояснением",
                      "Варианты:\n1. Короткий заголовок\n2. Заголовок или подзаголовок",
                      "Варианты:\n1. То же самое\n2. То же самое",
                      "Варианты:\n1. АА\n2. ББ\nДополнительный план"):
            old=pair("Что выбрать?",reply)
            self.assert_no("wisdom_option",q,old)
            self.assert_hint("wisdom_option_unknown",q,old)
        self.assert_no("wisdom_option",q,history[:-1])

    def test_incomplete_literal_and_plain_explanation(self):
        self.assert_hint("wisdom_unfinished","А что если…")
        self.assert_no("wisdom_unfinished","А что если второе дешевле?")
        self.assert_no("wisdom_unfinished","Цитата: «А что если…»")
        self.assert_no("wisdom_unfinished","А что если?",pair("В этой сцене я улыбаюсь","Королева улыбается."))
        q="Объясни это без профессиональных терминов"
        prior=pair("Что такое кеш?","Кеш хранит данные для повторного чтения.")
        self.assert_hint("wisdom_plain",q,prior)
        self.assert_hint("wisdom_plain","А что это значит на практике?",prior)
        self.assert_no("wisdom_plain","А что это значит на практике?",prior,resumed=True)
        self.assert_no("wisdom_plain","А что это значит на практике?",pair("Что выбрать?","Первый или второй?"))
        self.assert_no("wisdom_plain",'Он сказал: «'+q+'»',prior)

    def test_evidence_revision_exact_subject_old_quantity_unit(self):
        q="Проверил: срок 3 дня, а не 2 дня."
        prior=pair("Какой срок?","Срок — 2 дня.")
        self.assert_hint("wisdom_checked_correction",q,prior)
        for old in ([], pair("Какой срок?","Срок — 2 часа."),
                    pair("Какой срок?","Бюджет — 2 дня."),
                    pair("Какой срок?","Срок не 2 дня."),
                    pair("Какой срок?","Если срок 2 дня, успеем."),
                    pair("Какой срок?","Она сказала: «Срок — 2 дня.»"),
                    prior+pair("Другой вопрос","Да.")):
            self.assert_no("wisdom_checked_correction",q,old)
            self.assert_hint("wisdom_unanchored_correction",q,old)
        self.assert_no("wisdom_checked_correction",q,prior,resumed=True)
        self.assert_no("wisdom_checked_correction","Проверил: срок 2 дня, а не 2 дня.",prior)
        self.assert_no("wisdom_checked_correction","Проверил: срок 3 дня, а не 2 часа.",prior)
        self.assert_no("wisdom_checked_correction","Проверил: срок 3 дня, а не 2 дня?",prior)
        self.assert_no("wisdom_checked_correction","Не проверил: срок 3 дня, а не 2 дня.",prior)
        self.assertNotIn("3 дня",context_hint(q,prior))

    def test_reasoned_preference_requires_visible_choice(self):
        q="Почему ты выбрала это, а не другое?"
        h=pair("Что выбрать?","Я бы выбрала первый, потому что он проще.")
        self.assert_hint("wisdom_preference_basis",q,h)
        self.assert_no("wisdom_preference_basis",q,h,resumed=True)
        self.assert_no("wisdom_preference_basis",q,pair("Что выбрать?","Мне нравится первый."))
        self.assert_no("wisdom_preference_basis",q,pair("Давай сыграем сцену","Я бы выбрала первый, потому что он проще."))
        self.assert_no("wisdom_preference_basis","Цитата: «"+q+"»",h)


class WisdomDialogueHTTP(unittest.TestCase):
    setUp=test_chat.ChatTests.setUp
    api=test_chat.ChatTests.api

    def send(self,cid,q,model="test/model"):
        return self.api("send",id=cid,text=q,model=model,confirmed=True,requestId=str(uuid4()))

    def test_actual_message_contains_fixed_hint_no_old_model_or_extra_call(self):
        self.api("connect",key=test_chat.KEY)
        q="Проверил: стоимость лимона 13 рублей, а не 12 рублей."
        h="Стоимость лимона — 12 рублей."
        cid=self.db.append_turn("","Сколько стоит лимон?",h,"test/model")
        self.send(cid,q)
        msg=self.calls[-1]["messages"]
        self.assertIn(_HINTS["wisdom_checked_correction"],msg[0]["content"])
        self.assertNotIn("лимона",msg[0]["content"])
        self.assertEqual(msg[-1],{"role":"user","content":q})
        self.assertEqual(len(self.calls),1)
        self.send(cid,q,"test/other")
        msg=self.calls[-1]["messages"]
        self.assertNotIn(_HINTS["wisdom_checked_correction"],msg[0]["content"])
        self.assertNotIn(h,[m["content"] for m in msg[1:]])
        self.assertEqual(len(self.calls),2)


if __name__=="__main__":unittest.main()
