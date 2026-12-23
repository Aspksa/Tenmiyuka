"""Finite choices, fictional provenance and scope, not a prose-quality benchmark."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scene_checkpoints import SceneCheckpoints
from scene_continuity import has_active_scene, scene_hint
from storage import Database


def turn(user,reply="Хорошо."):
    return [{"role":"user","content":user},{"role":"assistant","content":reply}]


class GroundedBeats(unittest.TestCase):
    def test_one_consequence_at_a_time_not_a_default_gimmick_or_new_fact(self):
        h=turn("В нашей сцене мы в библиотеке. Письмо запечатано. Горит свеча.")
        h+=turn("Музыка стихла.")
        beat=scene_hint("Дальше",h)
        self.assertIn("полушёпот может стать слышен",beat)
        self.assertNotIn("Печать на письме ещё цела.",beat)
        self.assertNotIn("полушёпот",scene_hint("Дальше",h+turn("Дальше")))
        self.assertNotIn("полушёпот",scene_hint("Где письмо?",h))
        self.assertIn("Печать на письме ещё цела.",scene_hint("Усиль напряжение",h))
        self.assertNotIn("Печать на письме ещё цела.",scene_hint("Добавь неожиданный поворот",h+turn("Я вскрыл письмо.")))
        self.assertFalse(scene_hint("Усиль напряжение",turn("Где моё письмо?","Оно запечатано.")))

    def test_choice_reaction_are_fiction_only_and_do_not_steal_user_reactions(self):
        h=turn("Сцена: мы в саду. Королева насторожилась. Тэнмиюка решила сказать правду.",
               "Ты обрадовалась. Я смутилась.")
        b=scene_hint("Смени настроение сцены",h)
        self.assertIn("Тэнмиюки: смутилась",b);self.assertNotIn("обрадовалась",b)
        self.assertIn("решила сказать правду",b)
        self.assertIn("Не назначай переживаний",b)
        self.assertNotIn("насторожилась",b)
        branch=h+turn("Мы перешли в зал.","Я успокоилась.")
        b=scene_hint("Продолжи только диалогом",branch)
        self.assertIn("Тэнмиюки: успокоилась",b);self.assertIn("без ремарки",b)
        self.assertIn("решила сказать правду",b)
        self.assertFalse(scene_hint("Продолжи только диалогом"))
        for boundary in ("Без отыгрыша: ты тут со мной?", "Проверь код", "Стоп", "Вне роли, ты физически рядом?"):
            self.assertFalse(scene_hint(boundary,h))
            self.assertFalse(scene_hint("Смени настроение сцены",h+turn(boundary)))
        self.assertFalse(has_active_scene(turn("Тэнмиюка насторожилась.")))

    def test_consent_revalidation_and_subplots_long_term(self):
        with TemporaryDirectory() as td:
            db=Database(Path(td));db.initialize();c=SceneCheckpoints(db)
            cid=db.append_turn("","В нашей сцене открой линию встречи: мы в саду. Тэнмиюка решила выслушать гостя.","Я удивилась.","test")
            for _ in range(14):db.append_turn(cid,"Дальше","Продолжаем.","test")
            self.assertEqual(scene_hint("Дальше",db.messages(cid,limit=20)),"")
            cp=c.preview(cid,"Дальше")["checkpoint"]
            self.assertIn("решила выслушать гостя",cp["text"]);self.assertIn("удивилась",cp["text"])
            self.assertEqual(c.context(None,cid),"")
            db.append_turn(cid,"Открой линию ключа: мы в зале.","Хорошо.","test")
            self.assertNotIn("гостя",c.preview(cid)["checkpoint"]["text"])
            self.assertIn("гостя",c.preview(cid,"Вернёмся к линии встречи")["checkpoint"]["text"])
            db.append_turn(cid,"Без ролевой игры: доброе утро","Привет.","test")
            self.assertEqual(c.lines(cid),[])

    def test_do_not_guess_uncertain_reactions_or_make_literal_claims(self):
        for text in ("В нашей сцене королева, наверное, смутилась.", "Она сказала «Тэнмиюка смутилась».","Я обрадовалась."):
            b=scene_hint("Дальше",turn(text))
            self.assertNotIn("прямо описанная реакция",b)
        h=turn("В нашей сцене мы в саду.","Ты решила выслушать гостя. «Я смутилась».")
        b=scene_hint("Дальше",h)
        self.assertNotIn("выбор Тэнмиюки",b);self.assertNotIn("реакция Тэнмиюки",b)
        self.assertFalse(scene_hint("А в реальности ты можешь меня обнять?",h))
