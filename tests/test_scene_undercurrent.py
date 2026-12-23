"""Finite fictional cues, ephemeral and separately consented. No live model."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cloudru import ChatError
from scene_checkpoints import SceneCheckpoints
from scene_continuity import scene_hint
from storage import Database


def pair(author, reply="Хорошо."):
    return [{"role":"user","content":author},{"role":"assistant","content":reply}]


class UndercurrentTests(unittest.TestCase):
    def test_explicit_lens_preserves_place_not_someone_elses_mind(self):
        h=pair("Сцена: мы в библиотеке. Слышен звон колокола. Королева насторожилась. Королева отвела взгляд.")
        outer=scene_hint("Покажи сцену со стороны.",h)
        for word in ("библиотека","звон колокола","отвела взгляд","Внешняя точка зрения"):
            self.assertIn(word,outer)
        self.assertNotIn("насторожилась",outer)
        inner=scene_hint("Покажи сцену глазами королевы.",h)
        for word in ("библиотека","насторожилась","предположение","Не сообщай, что думает"):
            self.assertIn(word,inner)
        self.assertFalse(scene_hint("Покажи сцену со стороны."))
        self.assertFalse(scene_hint("Что она подумала обо мне?",pair("У меня был сложный день.")))
        self.assertFalse(scene_hint("Покажи сцену глазами королевы",h+pair("Стоп.")))
        self.assertNotIn("отвела взгляд",scene_hint("Дальше",h+pair("Мы перешли в сад.")))

    def test_two_distinct_reactions_and_author_only_reason(self):
        h=pair("Сцена: мы в библиотеке. Королева насторожилась.",
               "Ты смутилась. Я успокоилась после возвращения письма.")
        note=scene_hint("Покажи эмоциональный переход",h)
        for word in ("насторожилась","успокоилась","Причина перемены не установлена"):
            self.assertIn(word,note)
        self.assertNotIn("возвращения письма",note)
        self.assertNotIn("смутилась",note)
        h+=pair("Королева обрадовалась возвращению медальона.")
        note=scene_hint("Покажи эмоциональный переход",h)
        self.assertIn("при возвращении медальона",note)
        self.assertIn("автор назвал причину",note)
        self.assertNotIn("насторожилась",note)

    def test_alternate_shot_is_restatement_not_a_second_event(self):
        h=pair("Сцена: мы в саду. Королева выдержала паузу. Вопрос о письме остался без ответа.")
        repeated=scene_hint("Повтори этот момент глазами королевы.",h)
        self.assertIn("второй ракурс прежнего момента",repeated)
        h+=pair("Повтори этот момент глазами королевы.","Я взяла письмо. Я успокоилась. Ты отвернулся.")
        seen=scene_hint("Дальше",h)
        self.assertIn("выдержала паузу",seen)
        self.assertNotIn("Письмо: у Тэнмиюки",seen);self.assertNotIn("успокоилась",seen)
        self.assertNotIn("отвернулся",seen)
        self.assertIn("молчание не доказывает",scene_hint("Добавь неожиданный поворот",h))
        seen=scene_hint("Дальше",h+pair("Ответ на вопрос о письме прозвучал."))
        self.assertIn("ответ на вопрос о письме прозвучал",seen)
        self.assertNotIn("остался без ответа",seen)
        other=pair("Сцена: мы в саду.","Вопрос о письме остался без ответа. Ты отвёл взгляд.")
        self.assertNotIn("вопрос о письме",scene_hint("Дальше",other))
        self.assertFalse(scene_hint("Проверь код",h))

    def test_two_open_questions_unrelated_answer_does_not_close_or_evict_either(self):
        h=pair("Сцена: мы в саду. Вопрос о ключе остался без ответа. Вопрос о причине ухода остался без ответа.")
        h+=pair("Ответ на вопрос о карте прозвучал.")
        s=scene_hint("Добавь неожиданный поворот",h)
        self.assertIn("два разных вопроса",s)
        for topic in ("о ключе","о причине ухода"):
            self.assertIn("вопрос "+topic+" остался без ответа",s)
        self.assertNotIn("о карте",s)
        h+=pair("Ответ на вопрос о причине ухода прозвучал.")
        s=scene_hint("Началась следующая встреча.",h)
        self.assertIn("вопрос о ключе остался без ответа",s)
        self.assertNotIn("причине ухода",s)
        h+=pair("Вопрос об обещании остался без ответа.","Вопрос о встрече остался без ответа.")
        s=scene_hint("Дальше",h)
        self.assertIn("вопрос об обещании остался без ответа",s)
        self.assertIn("вопрос о ключе остался без ответа",s)
        self.assertNotIn("вопрос о встрече",s)

    def test_open_questions_are_scoped_to_the_named_line(self):
        with TemporaryDirectory() as td:
            db=Database(Path(td));db.initialize();snap=SceneCheckpoints(db)
            cid=db.append_turn("","В нашей сцене открой линию поиска: вопрос о карте остался без ответа. Вопрос о ключе остался без ответа.","Хорошо.","fixture")
            db.append_turn(cid,"Открой линию встречи: вопрос о встрече остался без ответа.","Хорошо.","fixture")
            db.append_turn(cid,"Ответ на вопрос о ключе прозвучал.","Хорошо.","fixture")
            ref=snap.preview(cid,"Вернёмся к линии поиска")["checkpoint"]
            self.assertIn("вопрос о ключе остался без ответа",ref["text"])
            self.assertIn("вопрос о карте остался без ответа",ref["text"])
            self.assertNotIn("вопрос о встрече",ref["text"])
            self.assertNotIn("ответ на вопрос о ключе прозвучал",ref["text"])
            self.assertEqual(ref["text"],snap.context(ref,cid,True,text="Вернёмся к линии поиска"))

    def test_old_question_requires_exact_consent_and_not_other_physical_details(self):
        with TemporaryDirectory() as td:
            db=Database(Path(td));db.initialize()
            cid=db.append_turn("","Сцена: мы в библиотеке. Вопрос о письме остался без ответа. Королева отвела взгляд.","Хорошо.","fixture")
            for _ in range(13):
                db.append_turn(cid,"В нашей сцене королева стоит у стола.","Хорошо.","fixture")
            cp=SceneCheckpoints(db)
            db.append_turn(cid,"В нашей сцене королева насторожилась.","Хорошо.","fixture")
            public=cp.preview(cid,"Покажи сцену со стороны")["checkpoint"]
            self.assertNotIn("насторожилась",public["text"])
            db.append_turn(cid,"Покажи сцену со стороны.","Я отвела взгляд.","fixture")
            self.assertIn("вопрос о письме",cp.preview(cid)["checkpoint"]["text"])
            q="Началась следующая встреча."
            self.assertFalse(scene_hint(q,db.messages(cid,limit=20)))
            ref=cp.preview(cid,q)["checkpoint"]
            self.assertIn("вопрос о письме остался без ответа",ref["text"])
            self.assertNotIn("взгляд",ref["text"]);self.assertNotIn("стола",ref["text"])
            with self.assertRaises(ChatError): cp.context(ref,cid,text=q)
            self.assertEqual(cp.context(ref,cid,True,text=q),ref["text"])
            other=db.append_turn("","Сцена: мы в саду.","Хорошо.","fixture")
            with self.assertRaises(ChatError): cp.context(ref,other,True,text=q)
            db.append_turn(cid,"Ответ на вопрос о письме прозвучал.","Хорошо.","fixture")
            with self.assertRaises(ChatError): cp.context(ref,cid,True,text=q)
            self.assertIsNone(cp.preview(cid,q)["checkpoint"])
