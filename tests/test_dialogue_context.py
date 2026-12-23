"""No database, model, network, or sensitive real conversations needed."""
import unittest

import dialogue_context as dc
import persona


def pair(text, reply="Готово."):
    return [{"role": "user", "content": text}, {"role": "assistant", "content": reply}]


class DialogueContextTests(unittest.TestCase):
    def assertMode(self, text, mode, history=()):
        expected = dc._PREFIX + dc._HINTS[mode] if mode else ""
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
        for text, mode in (("Превет", "talk"), ("Без советов, просто послушай", "listen"),
                           ("Мне грустно", "listen"), ("Посчитай стоимость поездки", "work"),
                           ("Пошути про погоду", "humor"), ("Без шуток, как ты думаешь?", "serious"), ("Ты как думаешь?", "opinion")):
            with self.subTest(text=text):
                self.assertMode(text, mode)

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
