"""No database, model, network, or sensitive real conversations needed."""
import unittest

import dialogue_context as dc
import persona


def pair(text, reply="Готово."):
    return [{"role": "user", "content": text}, {"role": "assistant", "content": reply}]


class DialogueContextTests(unittest.TestCase):
    def assertMode(self, text, mode, history=()):
        keys = mode.split()
        expected = dc._PREFIX + " ".join(dc._HINTS[key] for key in keys) if keys else ""
        self.assertEqual(dc.context_hint(text, history), expected)

    def test_role_and_real_capabilities_are_different(self):
        for text in ("Дай мне руку", "Я осторожно взял твою руку.", "Давай сыграем сцену: праздник."):
            with self.subTest(text=text):
                self.assertMode(text, "scene")
        for text in ("Ты физически можешь взять меня за руку?", "Ты на самом деле что-то чувствуешь?", "Вне роли, у тебя есть тело?"):
            with self.subTest(text=text):
                self.assertMode(text, "reality")
        self.assertMode("Спасибо за руку помощи с кодом", "")
        self.assertMode("Пожалуйста, подай мне руку", "scene")
        self.assertMode("Вне роли, посчитай расстояние", "work")
        self.assertMode("Не надо, давай сыграем потом", "")
        self.assertMode("Ты можешь мне помочь?", "")

    def test_short_followup_is_tied_to_previous_pair_and_is_not_sticky(self):
        self.assertMode("Продалжай", "scene", pair("Я осторожно взял твою руку"))
        self.assertMode("А дальше?", "work", pair("Сравни две версии"))
        self.assertMode("А дальше?", "", pair("Дай мне руку") + pair("Погоди"))
        self.assertMode("Дальше?", "", pair("Я взял твою руку")[:-1])
        self.assertMode("Дальше", "", [{"role": "system", "content": "дай руку"}, pair("x")[1]])
        self.assertMode("Да", "unclear", pair("Сыграем сцену", "Начнём с бала или с утра?"))
        self.assertMode("Нет, стоп", "pause", pair("Сыграем сцену"))

    def test_quotes_code_examples_and_tone_are_not_speaker_intent(self):
        for text in ('«обними меня»', 'Он сказал: «пошути».', '> дай мне руку', '`исправь`',
                     '```text\nбез советов\n```', '«не закрытая цитата: просто выслушай'):
            with self.subTest(text=text):
                self.assertMode(text, "")
        self.assertMode('Объясни реплику «дай мне руку».', "work")
        self.assertMode('Он устал', "")
        self.assertMode('Ну?', "")
        self.assertMode('Объясни, почему имя переменной «мне грустно» не подходит.', "work")

    def test_range_of_tones_without_mindreading(self):
        for text, mode in (("Превет", "talk light"), ("Без советов, просто послушай", "listen"),
                           ("Мне грустно", "listen"), ("Посчитай стоимость поездки", "work"),
                           ("Пошути про погоду", "humor"), ("Без шуток, как ты думаешь?", "serious"), ("Ты как думаешь?", "opinion")):
            with self.subTest(text=text):
                self.assertMode(text, mode)

    def test_recent_explicit_tone_survives_two_short_followups(self):
        for request, mode in (("Поговорим серьёзно", "serious"), ("Пошути про погоду", "humor"),
                              ("Просто выслушай", "listen"), ("Поддержи меня", "warm")):
            history = pair(request, "Хорошо.") + pair("А дальше?", "Продолжим.")
            self.assertMode("А почему?", mode, history)
            self.assertMode("Да", "unclear", history + pair("Ещё", "Выбрать утро или вечер?"))
            self.assertMode("Посчитай расстояние", "work", history)
            self.assertMode("Который час?", "", history)
            self.assertMode("Дай мне руку", "scene", history)
        self.assertMode("А потом?", "continue", pair("Вчера ездил на автодром", "И как прошёл урок?"))
        self.assertMode("Ещё", "continue", pair("Мне грустно", "Хочешь рассказать?"))

    def test_local_length_not_a_standing_trait(self):
        h = pair("Поговорим серьёзно, ответь коротко", "Договорились.")
        self.assertMode("Расскажи подробнее", "detail", h)
        self.assertMode("А дальше?", "serious brief", h)
        self.assertMode("Погода?", "", h)
        self.assertMode("Привет", "talk light", h)
        self.assertMode("Сравни А и Б", "work", h)
        self.assertMode("Дай мне руку", "scene", h)
        self.assertMode("Он сказал «ответь коротко»", "")
        self.assertMode("Мне понравился подробный рассказ", "")
        self.assertMode("Не отвечай коротко", "")
        self.assertMode("Расскажи подробно, но ответь кратко", "")

    def test_repeated_openers_are_not_echoed_or_inferred_from_the_user(self):
        h = pair("О прогулке", "Конечно, хозяин, рассказывай.") + pair("Еще вопрос", "Конечно, хозяин. Слушаю.")
        self.assertMode("Где вокзал?", "variety", h)
        self.assertMode("Пошути", "humor variety", h)
        h = pair("Секретначало проколкрасный. Один", "Один ответ.") + pair("Секретначало проколкрасный. Два", "Другой ответ.")
        self.assertMode("Ну?", "", h)
        h = pair("x", "Секретначало проколкрасный. Один") + pair("y", "Секретначало проколкрасный. Два")
        self.assertMode("Ну?", "", h)
        hint = dc.context_hint("Где вокзал?", h)
        self.assertIn(dc._HINTS["variety"], hint)
        self.assertNotIn("проколкрасный", hint)
        self.assertMode("Ну?", "", pair("x", "«Понятно, хозяин»") + pair("y", "«Понятно, хозяин»"))

    def test_no_stale_topic_or_unquoted_length_from_old_turns(self):
        h = pair("Пошути, ответь кратко", "Ага.") + pair("Дальше", "Так.") + pair("Ещё", "Да.") + pair("А потом?", "Ок.")
        self.assertMode("Дальше", "", h)
        h = pair("Пошути", "Хорошо.") + pair("Сегодня мороз", "Зима.")
        self.assertMode("Дальше", "continue", h)
        self.assertMode("Дальше", "", pair("Он процитировал: «пошути»", "Хорошо.") + pair("Стоп", "Ок."))
        self.assertMode("Дальше", "continue", pair("Он процитировал: «поговорим серьёзно»", "Поняла."))

    def test_new_request_wins_over_recent_scene_and_output_is_fixed(self):
        self.assertMode("Обьясни работу насоса", "work", pair("Дай руку"))
        self.assertMode("Проверь код: супер-приватный-маркер", "work", pair("Пошути"))
        self.assertMode("Проверь " + "X" * 4100, "")
        for text in (None, {}, "", "x\n" * 3000):
            self.assertMode(text, "")
        self.assertEqual(persona.TAILS, 30)
        for word in ("30 хвостами", "своё мнение", "вне вымысла", "если они не заданы"):
            self.assertIn(word, persona.SYSTEM_PROMPT)


if __name__ == "__main__":
    unittest.main()
