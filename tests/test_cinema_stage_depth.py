"""Finite scene ledger tests; these check grounding, not the quality of a live model's prose."""
import unittest

from dialogue_context import _HINTS, context_hint
from persona import TAILS
from scene_continuity import has_active_scene, scene_hint


def pair(user, assistant="Хорошо."):
    return [{"role":"user","content":user},{"role":"assistant","content":assistant}]


class CinemaDepthTests(unittest.TestCase):
    def test_props_costume_and_ownership_not_user_agency(self):
        h=pair("В нашей сцене мы в библиотеке. На тебе чёрное платье. Я держу ключ. На столе лежит письмо.",
               "Я беру ключ. Ты надел белый плащ. Мы поцеловались.")
        s=scene_hint("Где ключ?",h)
        self.assertIn("Ключ: у персонажа пользователя.",s)
        self.assertIn("Письмо: на столе.",s)
        self.assertIn("Одежда, Тэнмиюка: платье (цвет: чёрный).",s)
        for word in ("белый","плащ","поцеловались"):
            self.assertNotIn(word,s)
        h+=pair("Я передал тебе ключ.","*Кладу ключ на стол.*")
        self.assertIn("Ключ: на столе.",scene_hint("Где ключ?",h))
        h+=pair("Ты сняла платье. Теперь на тебе белая мантия.")
        h+=pair("Мы перешли на балкон.")
        s=scene_hint("Что на тебе?",h)
        self.assertIn("Одежда, Тэнмиюка: мантия (цвет: белый).",s)
        for word in ("чёрный","платье","Ключ:","Письмо:","библиотека"):
            self.assertNotIn(word,s)
        self.assertEqual(TAILS,30)

    def test_light_sound_and_chronological_consequences(self):
        h=pair("В нашей сцене мы в зале. Горит свеча. Слышна музыка.")
        h+=pair("Сначала мы пили чай, а потом мы танцевали.","Я погасила свечу.")
        s=scene_hint("Музыка стихла.",h)
        self.assertIn("свеча погасла",s)
        self.assertIn("музыка стихла",s)
        self.assertNotIn("свеча горит",s)
        self.assertNotIn("слышна музыка",s)
        self.assertIn("совместное чаепитие; совместный танец; свеча погасла",s)
        self.assertNotIn("страх",s)
        h+=pair("Музыка стихла.")
        s=scene_hint("Мы перешли в библиотеку.",h)
        self.assertIn("библиотека",s)
        self.assertNotIn("Сейчас в кадре:",s)
        self.assertIn("свеча погасла",s[s.index("Уже описано"):])  # past, not current lighting

    def test_ten_pairs_but_no_revival_of_stale_stage(self):
        h=pair("Давай сыграем сцену: мы в тронном зале. На мне темный плащ. У тебя ключ.")
        for turn in ("Я сижу у окна.","Мы пили чай.","Мы зажгли фонарь.","Я стою у стены.",
                     "Мы танцевали.","Книга лежит на столе.","Мы перешли в сад.","Слышны шаги.","Я стою у двери."):
            h+=pair(turn)
        s=scene_hint("Продолжи сцену как в книге.",h)
        for token in ("Место: сад.","плащ","Ключ: у Тэнмиюки.","шаги","книжной прозой"):
            self.assertIn(token,s)
        self.assertNotIn("тронный зал",s)
        self.assertFalse(scene_hint("Дальше", h+pair("Завтра у меня экзамен.")))
        for boundary in ("Стоп","Проверь код","Скажи, можешь ли ты физически стоять рядом?",
                         "Опиши сцену в Unity: мы в библиотеке."):
            self.assertFalse(scene_hint(boundary,h))
            self.assertFalse(scene_hint("Дальше",h+pair(boundary)))
        self.assertFalse(scene_hint("Что на тебе?",[]))
        # Recovering the stage never re-reads the older original when it is outside of the authorized suffix.
        s=scene_hint("Где ключ?", h+pair("Мы стоим рядом."))
        self.assertNotIn("Ключ: у Тэнмиюки.",s)
        self.assertNotIn("плащ",s)

    def test_only_named_safe_sources_no_suggestion_quote_or_ambiguous_prop(self):
        h=pair("В нашей сцене мы в саду. На мне тёмный плащ. У меня ключ. Скрытое_имя_0987.",
               "«Ты взял фонарь и убежал». Я держу письмо.")
        self.assertTrue(has_active_scene(h))
        s=scene_hint("Дальше",h)
        self.assertNotIn("0987",s)
        self.assertNotIn("фонарь",s)
        self.assertIn("Ключ: у персонажа пользователя.",s)
        self.assertFalse(scene_hint("Если бы я передал тебе ключ?",h))
        s=scene_hint("Я держу ключ.",h+pair("На столе лежат два ключа."))
        self.assertNotIn("Ключ:",s)
        s=scene_hint("У кого ключ?",h+pair("Ключ уже не у меня."))
        self.assertNotIn("Ключ:",s)
        self.assertFalse(scene_hint("Дальше",h+pair("Я ничего не выбирал.", "В нашей сцене я на троне.")))
        self.assertFalse(scene_hint("Дальше",h+pair("Дальше","«Не хочу, остановимся.»")))

    def test_quoted_dialogue_keeps_staging_not_quoted_props(self):
        h=pair("В нашей сцене мы в библиотеке.", "*Я держу книгу.* — «Добрый вечер». «Я держу ключ.»")
        s=scene_hint("Продолжи сцену",h)
        self.assertIn("Место: библиотека.",s)
        self.assertIn("Книга: у Тэнмиюки.",s)
        self.assertNotIn("Ключ:",s)
        self.assertNotIn("Добрый вечер",s)
        other_voice=pair("В нашей сцене мы в зале.","Гость вдруг крикнул: «Стоп!»")
        self.assertIn("зал.",scene_hint("Продолжи сцену",other_voice))
        longer=pair("В нашей сцене мы в зале.","Тихий вечер. "*400)
        self.assertIn("зал.",scene_hint("Продолжи сцену",longer))

    def test_unmarked_motif_and_subtext_are_scene_only(self):
        h=pair("В нашей сцене мы в саду.","Я расправляю хвосты и смотрю на дверь.")
        h+=pair("Я улыбаюсь тебе.","Я распускаю хвосты.")
        self.assertIn(_HINTS["fresh_scene"],context_hint("Дальше",h))
        self.assertIn(_HINTS["implied_scene"],context_hint("Передай подтекст без слов",h))
        for text in ("Проверь код","А физически ты тут?"):
            self.assertNotIn(_HINTS["fresh_scene"],context_hint(text,h))
            self.assertNotIn(_HINTS["implied_scene"],context_hint(text,h))
        self.assertNotIn(_HINTS["implied_scene"],context_hint("Передай подтекст без слов",[]))

    def test_cinematic_controls_only_in_scene(self):
        h=pair("В нашей сцене мы на балконе.")
        for text, key in (("Замедли этот момент","close_scene"),("Ускорь сцену","quick_scene"),
                          ("Продолжи сцену как в книге","book_scene")):
            self.assertIn(_HINTS[key],context_hint(text,h))
        self.assertNotIn(_HINTS["close_scene"],context_hint("Замедли этот момент"))
        self.assertNotIn(_HINTS["close_scene"],context_hint("Замедли этот момент", h+pair("Проверь код")))
        self.assertNotIn(_HINTS["book_scene"],context_hint("Напиши длинную сцену в Unity"))
        self.assertNotIn(_HINTS["book_scene"],context_hint("Он сказал: «напиши длинную сцену»."))
        self.assertNotIn("книжной прозой",scene_hint("Напиши длинную сцену в Unity",h))
