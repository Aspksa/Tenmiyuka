"""100 real local /api/send turns using a scripted, non-network provider.

Checks persisted canon/scene control, not creative quality of a live model.
"""
import unittest
from unittest.mock import patch
from uuid import uuid4
from urllib.error import HTTPError

import test_chat
from persona import SYSTEM_PROMPT,TAILS


class HundredQueenTurns(unittest.TestCase):
    setUp = test_chat.ChatTests.setUp
    api = test_chat.ChatTests.api

    def send(self,cid,text,**extra):
        return self.api("send", id=cid, text=text, model="test/model", confirmed=True,requestId=str(uuid4()),**extra)

    def test_long_local_dialogue_retains_canon_and_requires_checkpoint_consent(self):
        self.api("connect",key=test_chat.KEY)
        private="Другой разговор, уникальная отметка QZ9742"
        self.db.append_turn("",private,"Хорошо.","test/model")
        cid="";calls=[]
        with patch("cloudru.complete") as provider:
            def answer(key,model,messages):
                index=len(calls);calls.append(messages)
                self.assertEqual(model,"test/model")
                self.assertTrue(messages[0]["content"].startswith(SYSTEM_PROMPT))
                self.assertIn(str(TAILS),messages[0]["content"])
                self.assertNotIn("QZ9742",str(messages))
                self.assertLessEqual(len(messages),22)
                if index==0:return "Я стою у окна."
                if index==100:return "Тэнмиюка расправила все свои 12 хвостов."
                return "Продолжаем."
            provider.side_effect=answer
            for i in range(100):
                text={0:"Сцена: мы в саду. У меня ключ. Горит свеча.",
                      15:"Я положил ключ на стол.",35:"Я погасил свечу.",55:"Мы перешли в библиотеку.",
                      75:"Мы вернулись в сад."}.get(i,"Дальше")
                # Explicit return form in the app uses «Мы перешли в сад».
                if i==75:text="Мы перешли в сад."
                cid=self.send(cid,text)["id"]
            self.assertEqual(len(calls),100)
            # Even after the last visible chat window no fictional turns may
            # become baseline evidence about a real user's communication.
            with self.db._connect() as con:
                self.assertEqual(con.execute("SELECT count(*) FROM reflection_turns WHERE cid=?",(cid,)).fetchone()[0],0)
                self.assertEqual(con.execute("SELECT count(*) FROM history_pair_index WHERE cid=? AND fiction=0",(cid,)).fetchone()[0],0)
            self.assertNotIn("У меня ключ",str(calls[-1]))
            point=self.api("recall-preview",id=cid,text="Продолжи сцену")["checkpoint"]
            self.assertGreater(point["version"],90)
            self.assertIn("Ключ: на столе",point["text"])
            self.assertIn("свеча погасла",point["text"])
            self.assertNotIn("QZ9742",point["text"])
            ref={k:point[k] for k in ('conversationId','firstMessageId','lastMessageId','version','digest')}
            with self.assertRaises(HTTPError) as err:self.send(cid,"Продолжи сцену",checkpoint=ref)
            err.exception.close();self.assertEqual(len(calls),100)
            result=self.send(cid,"Продолжи сцену",checkpoint=ref,checkpointConfirmed=True)
            self.assertIn(point["text"],calls[-1][-1]["content"])
            self.assertNotIn(point["text"],calls[-1][0]["content"])
            self.assertIn("30 хвостов",result["answer"])
            self.assertEqual(len(calls),101)
            with self.assertRaises(HTTPError) as err:self.send(cid,"Продолжи сцену",checkpoint=ref,checkpointConfirmed=True)
            err.exception.close();self.assertEqual(len(calls),101)
            self.send(cid,"Стоп. Проверь код")
            self.assertIsNone(self.api("scene-checkpoint",id=cid)["checkpoint"])
            self.assertEqual(len(calls),102)
        self.assertEqual(len(self.api("history",id=cid)["messages"]),204)

    def test_long_meeting_remembers_agreement_only_inside_same_line(self):
        self.api("connect",key=test_chat.KEY);cid=""
        sequence=["В нашей сцене открой линию встречи: мы перед советом. Тэнмиюка предложила встретиться в саду.",
                  "Я согласился встретиться в саду.","Началась следующая встреча.","Мы наедине."]
        with patch("cloudru.complete",return_value="Хорошо.") as provider:
            for i,text in enumerate(sequence+["Дальше"]*96):
                cid=self.send(cid,text)["id"]
            self.assertEqual(provider.call_count,100)
            point=self.api("recall-preview",id=cid,text="Покажи подтекст диалога")["checkpoint"]
            self.assertIn("Итог прошлой встречи: Договорились встретиться в саду",point["text"])
            self.assertIn("наедине",point["text"])
            self.assertIn("не согласие на новый жест",point["text"])
            self.assertNotIn("перед советом",point["text"])
            self.assertGreaterEqual(point["version"],100)
            self.send(cid,"Открой линию ключа: мы в библиотеке. У меня ключ.")
            other=self.api("scene-checkpoint",id=cid)["checkpoint"]
            self.assertIn("линия «ключ»",other["text"])
            self.assertNotIn("Договорились встретиться в саду",other["text"])
            paused=self.api("recall-preview",id=cid,text="Вернёмся к линии встречи")["checkpoint"]
            self.assertIn("Договорились встретиться в саду",paused["text"])
            self.assertNotIn("библиотека",paused["text"])
            self.send(cid,"Стоп. Проверь код")
            self.assertIsNone(self.api("scene-checkpoint",id=cid)["checkpoint"])
            self.assertEqual(provider.call_count,102)
