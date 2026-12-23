"""Ephemeral fixed delivery hints and local, evidence-backed receipt actions."""
import unittest
from unittest.mock import patch
from uuid import uuid4

import test_chat
from dialogue_context import _HINTS,context_hint
from experience import Experience
from lesson_review import evolution_view
from memory import Memory


def pair(user,reply="Первая причина — в распределении нагрузки."):
    return [{"role":"user","content":user},{"role":"assistant","content":reply}]


class TransientDelivery(unittest.TestCase):
    def test_change_reverse_cancel_and_expire(self):
        old=pair("Слишком длинно, давай короче!")
        self.assertIn(_HINTS["brief"],context_hint("А почему именно так?",old))
        hist=old+pair("Теперь отвечай подробно.")
        hint=context_hint("Можно пример?",hist)
        self.assertIn(_HINTS["detail"],hint);self.assertNotIn(_HINTS["brief"],hint)
        reset=hist+pair("Дальше пиши как обычно.")
        self.assertNotIn(_HINTS["detail"],context_hint("Можно пример?",reset))
        self.assertNotIn(_HINTS["brief"],context_hint("Можно пример?",old+pair("Расскажи о музыке.")))
        self.assertNotIn(_HINTS["brief"],context_hint("Проверь код.",old))
        self.assertNotIn(_HINTS["brief"],context_hint("А почему именно так?",old,resumed=True))
        self.assertNotIn(_HINTS["brief"],context_hint("А почему именно так?",old+pair("Можно пример?")*3))

    def test_scope_and_no_raw_interpolation(self):
        form=_HINTS["one_at_once"]
        self.assertIn(form,context_hint("Ты снова задала сразу несколько вопросов!"))
        self.assertIn(form,context_hint("А на примере?",pair("Задавай один вопрос за раз.")))
        for h in (pair("Мирай пишет: «Задавай один вопрос за раз»."),pair("В этой сцене задавай один вопрос за раз."),
                  pair("Только сегодня задавай один вопрос за раз."),pair("Хорошо.","Задавай один вопрос за раз."),
                  pair("Задавай один вопрос за раз.","О выборе или о механике?")):
            self.assertNotIn(form,context_hint("Продолжи",h))
        self.assertNotIn(form,context_hint("Начни сцену.",pair("Задавай один вопрос за раз.")))
        self.assertNotIn("нагрузки",context_hint("Можно пример?",pair("Задавай один вопрос за раз.")))


class AppliedGrowth(unittest.TestCase):
    setUp=test_chat.ChatTests.setUp
    api=test_chat.ChatTests.api
    def accept(self,rule):
        x=Experience(self.db)
        cid=self.db.append_turn("",rule,"Поняла.","test/model")
        item=next(e for e in x.handle("experience-list",{"conversationId":cid})["entries"] if e["quote"]==rule)
        ref=x.handle("experience-accept",{"experienceId":item["experienceId"]})["entry"]
        return {"memoryId":ref["memoryId"],"version":1}

    def test_provider_sees_authorized_delivery_not_permanent_private_note(self):
        self.api("connect",key=test_chat.KEY)
        q="А почему именно так?"
        cid=self.db.append_turn("","Слишком официально, давай проще.","Скажу по-другому.","test/model")
        self.assertEqual(Memory(self.db).search()["entries"],[])
        with patch("cloudru.complete",return_value="Потому что это надёжнее.") as complete:
            self.api("send",id=cid,text=q,model="test/model",confirmed=True,requestId=str(uuid4()))
            self.assertEqual(complete.call_count,1)
            sent=complete.call_args.args[-1]
            self.assertIn(_HINTS["plain_style"],sent[0]["content"])
            self.assertNotIn("Слишком официально, давай проще.",sent[0]["content"])
            self.assertEqual(sent[-1],{"role":"user","content":q})
            self.assertEqual(self.api("history",id=cid)["messages"][-2]["content"],q)
        other=self.db.append_turn("","Слишком официально, давай проще.","Скажу по-другому.","other/model")
        with patch("cloudru.complete",return_value="Пример.") as complete:
            self.api("send",id=other,text=q,model="test/model",confirmed=True,requestId=str(uuid4()))
            sent=complete.call_args.args[-1]
            self.assertNotIn(_HINTS["plain_style"],sent[0]["content"]);self.assertNotIn("Слишком официально",str(sent))

    def test_feedback_after_model_change_is_not_outcome_or_rating_of_prior_trial(self):
        ref=self.accept("Задавай один вопрос за раз.")
        c=self.db.append_turn("","Что дальше?","Открой журнал.","test/model",lesson_refs=[ref])
        self.db.append_turn(c,"Сработало!","Хорошо.","other/model")
        group,=evolution_view(self.db,c)["trials"]
        self.assertEqual(group["after"]["success"],0)
        self.assertEqual(group["sources"][0]["feedbackId"],None)

    def test_review_action_tracks_only_verified_same_slot_and_is_reversible(self):
        ref=self.accept("Обычно отвечай без официоза.");c=""
        for q in ["О книгах?","О путешествиях?","О музыке?"]:
            c=self.db.append_turn(c,q,"Информирую о готовности к обсуждению.","test/model",lesson_refs=[ref])
            self.db.append_turn(c,"Ты "+("повторила вопрос." if q=="О музыке?" else "ответила слишком официально."),"Поправлю.","test/model")
        g,=evolution_view(self.db,c)["trials"]
        self.assertTrue(g["review"])
        self.assertEqual((g["styleReports"],g["after"]["failure"],g["reviewAdvice"]["kind"]),(2,0,"style-feedback"))
        ids=[r["feedbackId"] for r in g["reviewAdvice"]["evidence"]]
        self.assertEqual(len(set(ids)),2)
        self.assertNotIn("Информирую",str(g["reviewAdvice"]))
        with self.db._write() as con:con.execute("UPDATE messages SET content='Другая реплика.' WHERE id=?",(ids[0],))
        g,=evolution_view(self.db,c)["trials"];self.assertFalse(g["review"]);self.assertIsNone(g["reviewAdvice"])
        self.assertEqual(g["styleReports"],1)
        self.assertTrue(Memory(self.db).search()["entries"])

if __name__=="__main__":unittest.main()
