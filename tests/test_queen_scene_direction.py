"""One fictional line only: author inputs vs a director cue vs a finished scene."""
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from uuid import uuid4

import test_chat
from persona_reply import review_reply
from scene_checkpoints import SceneCheckpoints
from scene_continuity import scene_hint


def pair(text,answer="Хорошо."):
    return [{"role":"user","content":text},{"role":"assistant","content":answer}]


class Direction(unittest.TestCase):
    def test_reader_metadata_uses_same_author_daypart_as_checkpoint(self):
        h=pair("Сцена: в саду.\nВремя сцены: вечер")
        self.assertIn("Время внутри сцены: вечер.",scene_hint("Дальше",h))
        self.assertIn("Место: сад.",scene_hint("Дальше",h))
        self.assertNotIn("Время внутри сцены",scene_hint("В реальности время сцены: вечер",h))
        self.assertNotIn("рассвет",scene_hint("Дальше",pair("Сцена: в саду.","Время сцены: рассвет")))

    def test_only_authored_feeling_survives_cut_and_only_as_past(self):
        h=pair("Сцена: мы в саду. Королева насторожилась. У меня ключ.")
        cut=scene_hint("Началась следующая встреча.",h)
        self.assertIn("автор описал: Тэнмиюка насторожилась",cut)
        self.assertIn("согласие из этого не следуют",cut)
        self.assertNotIn("Ключ:",cut)
        for forbidden in (pair("Стоп."),pair("Новая сцена: мы в зале."),pair("Вне роли, у меня встреча.")):
            self.assertNotIn("насторожилась",scene_hint("Дальше",h+forbidden))
        generated=pair("Сцена: мы в саду.","Я смутилась.")
        for transition in ("Мы перешли в зал.","Началась следующая встреча."):
            self.assertNotIn("смутилась",scene_hint(transition,generated))
        h+=pair("Началась следующая встреча.")
        self.assertNotIn("насторожилась",scene_hint("Покажи сцену со стороны",h))

    def test_direction_does_not_invent_action_or_an_inner_monologue(self):
        h=pair("Сцена: мы в саду. Фонарь погас. Шаги стихли.")
        for command,token in (("Покажи сцену через звук","не утверждай, что человек ушёл"),
                              ("Покажи сцену через свет","другой свет нужно показать"),
                              ("Покажи сцену через движение","Не передвигай"),
                              ("Покажи сцену через тишину","Не считай молчание согласием"),
                              ("Отдели мысль королевы от реплики","Тэнмиюка подумала: «…»"),
                              ("Оставь только мою авторскую мысль","Если её нет"),
                              ("Сначала реплика, затем проза","Не пересказывай реплику"),
                              ("Сначала проза, затем короткий диалог","Не придумывай ответ собеседника")):
            self.assertIn(token,scene_hint(command,h))
            self.assertFalse(scene_hint(command))
            self.assertFalse(scene_hint("Стоп, "+command,h))
        self.assertNotIn("Мысль",scene_hint("Покажи сцену со стороны.",h))
        opening=scene_hint("Начни новую сцену с действия",h)
        self.assertIn("Начни с действия",opening); self.assertNotIn("сад.",opening)
        p="Королева сняла перчатку и заметила тонкий след воска на кольце, которого прежде не замечала."
        q="Сначала реплика, затем проза"
        self.assertEqual(review_reply(q,"— Нет.\n\n"+p+"\n\n"+p,h),"— Нет.\n\n"+p)
        self.assertEqual(review_reply(q,p+"\n\n"+p),p+"\n\n"+p)
        self.assertEqual(review_reply(q,"— Не хочу.\n\n— Не хочу.",h),"— Не хочу.\n\n— Не хочу.")

    def test_objects_and_story_clock_are_local_not_real(self):
        h=pair("В нашей сцене мы в библиотеке. Наступил вечер. Я держу ключ. Книга лежит на столе.")
        h+=pair("Мы перешли в сад.","Наступила ночь.")
        s=scene_hint("Где ключ?",h)
        self.assertIn("Ключ: у персонажа пользователя.",s)
        self.assertIn("Время внутри сцены: вечер.",s)
        self.assertNotIn("Книга:",s)
        self.assertIn("Книга: на столе.",scene_hint("Мы вернулись в библиотеку.",h))
        self.assertIn("Последний такт",scene_hint("Мягко заверши сцену",h))
        self.assertFalse(scene_hint("Где ключ?",h+pair("Мягко заверши сцену")))
        self.assertFalse(scene_hint("Где ключ?",h+pair("Дальше","— Не хочу.")))


class DirectionHTTP(unittest.TestCase):
    setUp=test_chat.ChatTests.setUp
    api=test_chat.ChatTests.api

    def send(self,cid,text,**extra):
        return self.api("send",id=cid,text=text,model="test/model",confirmed=True,requestId=str(uuid4()),**extra)

    def test_pause_resume_source_consent_and_real_finish_reason(self):
        self.api("connect",key=test_chat.KEY)
        cid=self.send("","В нашей сцене открой линию ключа: мы в саду. Наступил вечер. Я держу ключ.")["id"]
        cp=SceneCheckpoints(self.db)
        self.send(cid,"Поставь эту сцену на паузу")
        line,=cp.lines(cid)
        self.assertEqual((line["status"],line["place"],line["timeOfDay"]),("paused","сад","вечер"))
        self.assertIsNone(cp.preview(cid,"Дальше")["checkpoint"])
        q="Вернись к прерванной линии ключа"
        point=self.api("recall-preview",id=cid,text=q)["checkpoint"]
        self.assertIn("Ключ: у персонажа пользователя",point["text"])
        self.assertIsNone(cp.preview(cid,"Вернись к прерванной линии письма")["checkpoint"])
        ref={k:point[k] for k in ("conversationId","firstMessageId","lastMessageId","version","digest")}
        n=len(self.calls)
        with self.assertRaises(HTTPError) as e:self.send(cid,q,checkpoint=ref)
        e.exception.close(); self.assertEqual(len(self.calls),n)
        self.send(cid,q,checkpoint=ref,checkpointConfirmed=True)
        self.assertIn(point["text"],self.calls[-1]["messages"][-1]["content"])
        self.assertEqual(cp.lines(cid)[0]["status"],"active")
        h=self.api("history",id=cid)["messages"]
        with patch("cloudru.request",return_value={"choices":[{"finish_reason":"length","message":{"content":"Последняя фраза обрыва"}}]}) as request:
            with self.assertRaises(HTTPError) as e:self.send(cid,"Мягко заверши сцену")
            e.exception.close(); self.assertEqual(request.call_count,1)
        self.assertEqual(self.api("history",id=cid)["messages"],h)
        self.assertEqual(cp.lines(cid)[0]["status"],"active")
        self.send(cid,"Мягко заверши сцену")
        line,=cp.lines(cid)
        self.assertEqual((line["status"],line["place"],line["timeOfDay"]),("closed","",""))
        self.assertIsNone(cp.preview(cid,q)["checkpoint"])
        with self.assertRaises(HTTPError) as e:self.send(cid,q,checkpoint=ref,checkpointConfirmed=True)
        e.exception.close()
