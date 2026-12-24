"""Soul 3.0 bounded dialogue changes, source-reviewed profile recall and repair."""
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from uuid import uuid4

import test_chat
from conversation_recall import character_recall_requested
from dialogue_context import context_hint, scene_intent, _HINTS
from persona_reply import review_reply


def history(q,a):
    return [{"role":"user","content":q},{"role":"assistant","content":a}]


class Soul3Dialogue(unittest.TestCase):
    def assert_hint(self,key,q,pairs=(),**kwargs):
        self.assertIn(_HINTS[key],context_hint(q,pairs,**kwargs))

    def test_subtext_is_two_explicit_claims_not_a_diagnosis(self):
        q="Что ты поняла между строк?"
        past=history("Я хотел успеть к сроку, но мне нужно проверить черновик.","Поняла, срок важен.")
        self.assert_hint("soul_subtext_two",q,past)
        self.assertNotIn("черновик",context_hint(q,past))
        for old in ([],history("Я проверяю код.","Может быть, ты нервничаешь?"),
                    history("Она сказала: «Я хотел успеть, но мне нужно проверить черновик».","Поняла.")):
            self.assert_hint("soul_subtext_unclear",q,old)
            self.assertNotIn(_HINTS["soul_subtext_two"],context_hint(q,old))
        self.assert_hint("soul_subtext_unclear",q,past,resumed=True)
        self.assertNotIn(_HINTS["soul_subtext_two"],context_hint("Цитата: «"+q+"»",past))
        self.assert_hint("soul_repair","Мне кажется, ты меня не поняла",past)
        self.assertNotIn(_HINTS["soul_repair"],context_hint("Проверь код",past))

    def test_reasoned_disagreement_and_revision(self):
        prior=history("Какой вариант выбрать?","Я бы выбрала первый, потому что он проще.")
        self.assert_hint("soul_disagree","А если я всё-таки выберу иначе?",prior)
        self.assert_hint("soul_opinion_update","Уточню: у нас очень мало времени",prior)
        for q,key in (("А если я всё-таки выберу иначе?","soul_disagree"),
                      ("Уточню: у нас очень мало времени","soul_opinion_update")):
            self.assertNotIn(_HINTS[key],context_hint(q,[]))
            self.assertNotIn(_HINTS[key],context_hint(q,prior,resumed=True))
            self.assertNotIn(_HINTS[key],context_hint("Она спросила: «"+q+"»",prior))
        self.assertNotIn(_HINTS["soul_opinion_update"],context_hint("Уточню: у нас очень мало времени",
                         history("Что выбрать?","Можно первый или второй.")))

    def test_scene_shift_becomes_real_continuation_route_then_expires(self):
        q="В этой сцене: пусть королева постепенно оттает"
        self.assertEqual(scene_intent(q),"start")
        self.assert_hint("scene_shift",q)
        prior=history(q,"Королева поправила плащ.")
        self.assertEqual(scene_intent("Дальше",prior),"continue")
        self.assert_hint("soul_shift_follow","Дальше",prior)
        for other in ("Проверь код","Стоп","На самом деле ты можешь меня обнять?"):
            self.assertNotIn(_HINTS["soul_shift_follow"],context_hint(other,prior))
        self.assertNotIn(_HINTS["soul_shift_follow"],context_hint("Дальше",prior,resumed=True))
        self.assertNotIn(_HINTS["soul_shift_follow"],context_hint("Дальше",prior+
                         history("Проверь код","Код проверен.")))

    def test_scene_care_and_mixed_emotion_remain_fiction(self):
        for q,key in (("В этой сцене ты улыбаешься, хотя всё ещё сердишься","soul_mixed_beat"),
                      ("Покажи заботу в этой сцене поступком, а не словами","soul_care_beat")):
            self.assertEqual(scene_intent(q),"start")
            self.assert_hint(key,q)
            for other in ("Цитата: «"+q+"»", q+". Проверь код.", "Не "+q):
                self.assertNotIn(_HINTS[key],context_hint(other))
        q="Покажи заботу поступком, а не словами"
        self.assertNotIn(_HINTS["soul_care_beat"],context_hint(q))
        self.assert_hint("soul_care_beat",q,history("Давай сыграем сцену","Королева ждёт у ворот."))

    def test_wit_quiet_and_real_affection(self):
        self.assert_hint("soul_self_wit","Пошути про себя как королеву")
        self.assertNotIn(_HINTS["soul_self_wit"],context_hint("Не шути про себя как королеву"))
        q="Ответь спокойно, но без встречных вопросов"
        self.assert_hint("soul_quiet_reply",q)
        a="Мне понятно, почему эта деталь важна."
        self.assertEqual(review_reply(q,a+" Хочешь, я расскажу подробнее?"),a)
        self.assertEqual(review_reply("Привет",a+" Хочешь, я расскажу подробнее?"),a+" Хочешь, я расскажу подробнее?")
        question=a+" Какую именно деталь ты имел в виду?"
        self.assertEqual(review_reply(q,question),question)
        real="Ты действительно скучаешь по мне?"
        self.assert_hint("reality",real)
        self.assertIn("не испытываю",review_reply(real,"Да, я действительно скучаю по тебе."))
        self.assertEqual(review_reply("В этой сцене: ты скучаешь по мне?","Я скучаю по тебе."),"Я скучаю по тебе.")
        for invalid in ("Я не скучаю по тебе.", "В вымышленной истории я скучаю по тебе."):
            self.assertEqual(review_reply(real,invalid),invalid)


class Soul3DialogueHTTP(unittest.TestCase):
    setUp = test_chat.ChatTests.setUp
    api = test_chat.ChatTests.api

    def send(self,cid,q,model="test/model",**opts):
        return self.api("send",id=cid,text=q,model=model,confirmed=True,requestId=str(uuid4()),**opts)

    def test_profile_cross_model_exact_consent_and_revocation(self):
        q="Какие общие моменты ты помнишь в нашей истории?"
        self.assertTrue(character_recall_requested(q))
        self.assertFalse(character_recall_requested("Цитата: «"+q+"»"))
        a="По замыслу Тэнмиюка особенно дорожит воспоминанием о танце на площади."
        cid=self.db.append_turn("",a,"Принято.","test/model")
        rows=self.api("experience-list",conversationId=cid)["entries"]
        self.assertEqual(len(rows),1)
        self.assertFalse(self.api("recall-preview",id="",text=q,model="test/other")["memories"])
        saved=self.api("experience-accept",experienceId=rows[0]["experienceId"])["entry"]
        (row,)=self.api("recall-preview",id="",text=q,model="test/other")["memories"]
        self.assertEqual(row["memoryId"],saved["memoryId"])
        self.assertIn(a,row["text"])
        self.assertEqual(row["matchType"],"character_profile")
        self.assertFalse(self.api("recall-preview",id="",text="Составь рабочий план о танце на площади",model="test/other")["memories"])
        self.assertFalse(self.calls)
        self.api("connect",key=test_chat.KEY)
        ref={k:row[k] for k in ("memoryId","version")}
        with patch("cloudru.complete",return_value="Ответ") as provider:
            self.send(cid,q,"test/other")
            sent=provider.call_args.args[-1]
            self.assertNotIn(a,str(sent))
            self.assertIn("Не приписывай себе неуказанный опыт",sent[0]["content"])
            with self.assertRaises(HTTPError) as err:
                self.send(cid,q,"test/other",memory=[ref])
            err.exception.close()
            self.assertEqual(provider.call_count,1)
            self.send(cid,q,"test/other",memory=[ref],memoryConfirmed=True)
            sent=provider.call_args.args[-1]
            self.assertIn(a,sent[-1]["content"])
            self.assertNotIn("Принято.",str(sent))
            self.assertEqual(provider.call_count,2)
            self.api("memory-revoke",**ref)
            self.assertFalse(self.api("recall-preview",id="",text=q,model="test/other")["memories"])
            with self.assertRaises(HTTPError) as err:
                self.send(cid,q,"test/other",memory=[ref],memoryConfirmed=True)
            err.exception.close()
            self.assertEqual(provider.call_count,2)

    def test_scene_resume_and_task_actual_model_request(self):
        self.api("connect",key=test_chat.KEY)
        first=self.send("","В этой сцене: пусть королева постепенно оттает")
        cid=first["id"]
        self.send(cid,"Дальше")
        self.send(cid,"Проверь код")
        self.assertIn(_HINTS["scene_shift"],self.calls[0]["messages"][0]["content"])
        self.assertIn(_HINTS["soul_shift_follow"],self.calls[1]["messages"][0]["content"])
        self.assertNotIn(_HINTS["soul_shift_follow"],self.calls[2]["messages"][0]["content"])
        self.assertNotIn(_HINTS["scene_shift"],self.calls[2]["messages"][0]["content"])


if __name__=="__main__":unittest.main()
