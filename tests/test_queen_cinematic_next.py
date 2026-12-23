"""Measure grounding and consent with local fixtures, not a model's literary talent."""
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from uuid import uuid4

import test_chat
from scene_checkpoints import SceneCheckpoints
from scene_continuity import scene_hint


def pair(u,a="Хорошо."):
    return [{"role":"user","content":u},{"role":"assistant","content":a}]


class Cinema(unittest.TestCase):
    def test_from_room_to_meaningful_visible_detail_not_offstage_prop(self):
        h=pair("Сцена: мы в библиотеке. Письмо лежит на столе. Печать на письме надломлена. Королева насторожилась.")
        wide=scene_hint("Общий план",h)
        self.assertIn("Место: библиотека",wide);self.assertNotIn("насторожилась",wide)
        detail=scene_hint("От общего плана к крупному",h)
        self.assertIn("задержись на разрыве",detail);self.assertIn("содержимое не установлены",detail)
        self.assertIn("прежде чем ответить",scene_hint("Покажи чувство через поступок",h))
        self.assertNotIn("прежде чем ответить",scene_hint("Покажи чувство через поступок",pair("Сцена: мы в саду.","Я насторожилась.")))
        self.assertNotIn("задержись на разрыве",scene_hint("От общего плана к крупному",h+pair("Мы перешли в сад.")))
        final=scene_hint("Заверши сцену одним кадром",h)
        self.assertIn("задержись на разрыве",final);self.assertIn("без вывода рассказчика",final)
        self.assertFalse(scene_hint("Дальше",h+pair("Заверши сцену одним кадром")))
        for cue in ("Общий план","Покажи чувство через поступок","От общего плана к крупному","Заверши сцену одним кадром"):
            self.assertFalse(scene_hint(cue))
            self.assertFalse(scene_hint("Стоп, "+cue,h))
            self.assertFalse(scene_hint(cue,h+pair("Дальше","— Не хочу.")))

    def test_breaks_atmosphere_and_pov_never_infer_the_other_person(self):
        h=pair("Сцена: мы в зале. Гул зала сменился тишиной. Стук в дверь прервал реплику королевы.")
        s=scene_hint("Продолжи после перебитой реплики",h)
        for t in ("гул зала сменился тишиной","её реплику прервал стук в дверь","дословный конец не установлен"):
            self.assertIn(t,s)
        self.assertIn("не перебивай её вторично",scene_hint("Покажи живую паузу в диалоге",h+pair("Дальше","Королева договорила фразу.")))
        no=scene_hint("Покажи живую паузу в диалоге",pair("Сцена: мы в зале.","Стук в дверь прервал реплику королевы. Ты осёкся. Гул зала сменился тишиной."))
        self.assertNotIn("прервал стук",no);self.assertNotIn("гул зала",no)
        at=scene_hint("Покажи живую паузу в диалоге",h+pair("Мы перешли в сад."))
        self.assertNotIn("гул зала",at);self.assertNotIn("прервал стук",at)
        self.assertIn("Тэнмиюка подумала:",scene_hint("Чередуй мысли королевы и диалог",h))
        self.assertFalse(scene_hint("Чередуй мысли королевы и диалог",h+pair("Вне роли, поговорим.")))

    def test_user_holds_item_missing_transfer_and_authored_transfer_resolves(self):
        h=pair("Сцена: мы в зале. У меня ключ.","Я взяла ключ.")
        self.assertIn("последнее показанное положение у персонажа пользователя",scene_hint("Сверь монтаж сцены",h))
        h+=pair("Сверь монтаж сцены","Я положила ключ на стол.")
        self.assertIn("Ключ: у персонажа пользователя",scene_hint("Где ключ?",h))
        h+=pair("Я передал тебе ключ.")
        self.assertIn("Ключ: у Тэнмиюки",scene_hint("Где ключ?",h))
        self.assertIn("не найдено",scene_hint("Сверь монтаж сцены",h))
        self.assertFalse(scene_hint("Сверь монтаж сцены",h+pair("Стоп.")))


class CinemaHTTP(unittest.TestCase):
    setUp=test_chat.ChatTests.setUp
    api=test_chat.ChatTests.api

    def send(self,cid,text,**extra):
        return self.api("send",id=cid,text=text,model="test/model",confirmed=True,requestId=str(uuid4()),**extra)

    def test_offstage_claim_three_moves_then_other_line_exact_consent(self):
        self.api("connect",key=test_chat.KEY)
        cid=self.send("","Сцена: открой линию письма: мы в библиотеке. Письмо лежит на столе. Письмо запечатано.")["id"]
        with patch("cloudru.complete",return_value="Я взяла письмо. Я вскрыла письмо."):
            self.send(cid,"Мы перешли в сад.")
        q="Сверь монтаж сцены"
        self.send(cid,q)
        prompt=self.calls[-1]["messages"][0]["content"]
        self.assertIn("Письмо: последнее показанное положение в другой локации («библиотека»)",prompt)
        self.assertNotIn("письмо — вскрыто",prompt)
        self.send(cid,"Мы перешли на балкон.")
        self.send(cid,q)
        self.assertIn("в другой локации («библиотека»)",self.calls[-1]["messages"][0]["content"])
        self.send(cid,"Мы вернулись в библиотеку.")
        check=SceneCheckpoints(self.db).preview(cid)["checkpoint"]["text"]
        self.assertIn("Письмо: на столе.",check)
        self.assertIn("письмо — запечатано",check)
        self.send(cid,"Открой линию ключа: мы в саду. У меня ключ.")
        for _ in range(11):self.send(cid,"Дальше")
        self.assertNotIn("библиотек",str(self.calls[-1]["messages"]))
        self.assertNotIn("Письмо:",SceneCheckpoints(self.db).preview(cid)["checkpoint"]["text"])
        rq="Вернись к прерванной линии письма"
        point=self.api("recall-preview",id=cid,text=rq)["checkpoint"]
        self.assertIn("Письмо: на столе.",point["text"])
        self.assertNotIn("Ключ:",point["text"])
        ref={k:point[k] for k in ("conversationId","firstMessageId","lastMessageId","version","digest")}
        n=len(self.calls)
        with self.assertRaises(HTTPError) as e:self.send(cid,rq,checkpoint=ref)
        e.exception.close();self.assertEqual(n,len(self.calls))
        self.send(cid,rq,checkpoint=ref,checkpointConfirmed=True)
        self.assertIn(point["text"],self.calls[-1]["messages"][-1]["content"])
        h=self.api("history",id=cid)["messages"]
        with patch("cloudru.request",return_value={"choices":[{"finish_reason":"length","message":{"content":"Печать на письме…"}}]}) as request:
            with self.assertRaises(HTTPError) as e:self.send(cid,"Заверши сцену одним кадром")
            e.exception.close();self.assertEqual(request.call_count,1)
        self.assertEqual(self.api("history",id=cid)["messages"],h)
        self.send(cid,"Заверши сцену одним кадром")
        self.assertIsNone(self.api("recall-preview",id=cid,text=rq).get("checkpoint"))
