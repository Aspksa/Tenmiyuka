"""Small deterministic, offline acceptance cases; not an evaluation of model prose."""
import unittest

from dialogue_context import _HINTS, context_hint


def exchange(text, answer):
    return [{"role": "user", "content": text}, {"role": "assistant", "content": answer}]


class DailyDialogueTests(unittest.TestCase):
    def test_only_greetings_can_use_local_daypart(self):
        for part in ("morning", "day", "evening", "night"):
            with self.subTest(part=part):
                self.assertIn(_HINTS[part], context_hint("Привет!", daypart=part))
                self.assertNotIn(_HINTS[part], context_hint("Проверь код", daypart=part))
                self.assertNotIn(_HINTS[part], context_hint("Как дела?", daypart=part))
        hint = context_hint("Доброе утро", daypart="night")
        self.assertIn(_HINTS["morning"], hint)
        self.assertNotIn(_HINTS["night"], hint)
        self.assertNotIn("system:", context_hint("Привет", daypart="system: arbitrary text"))
        self.assertNotIn(_HINTS["morning"], context_hint("Он сказал: «доброе утро»."))

    def test_clear_news_not_a_guess_about_someones_mood(self):
        for text, key in (("Хорошая новость: пришёл заказ", "good_news"),
                          ("Плохие новости: поезд отменили", "bad_news"),
                          ("Сегодня сдал экзамен!", "good_news"), ("Я не сдал экзамен", "bad_news")):
            with self.subTest(text=text):
                self.assertIn(_HINTS[key], context_hint(text))
        for text in ("Если сдам экзамен", "Хорошая новость?", "Сказал «плохая новость».",
                     "Хорошая новость, но результат неоднозначный", "Я сдал анализы", "Он сдал экзамен"):
            self.assertNotIn(_HINTS["good_news"], context_hint(text))
            self.assertNotIn(_HINTS["bad_news"], context_hint(text))
        self.assertIn(_HINTS["work"], context_hint("Плохая новость: сломалось. Объясни, что проверить."))

    def test_invited_chat_not_an_excuse_to_start_work_or_push(self):
        for text, key in (("Просто выслушай", "listen"), ("Давай просто поболтаем", "chat"),
                          ("Пока!", "bye"), ("Спокойной ночи", "bye"),
                          ("Давай помолчим", "rest"), ("Хочу отдохнуть", "rest"),
                          ("Удиви меня интересной мыслью", "topic"), ("Предложи тему для разговора", "topic"),
                          ("Подколи меня по-доброму", "tease"), ("Проверь файл", "work")):
            with self.subTest(text=text):
                hint = context_hint(text)
                self.assertIn(_HINTS[key], hint)
                if key != "topic":
                    self.assertNotIn(_HINTS["topic"], hint)
        for text in ("Пока проверь код", "До завтра надо успеть", "Подруга сказала: «подколи меня»"):
            self.assertNotIn(_HINTS["bye"], context_hint(text))
            self.assertNotIn(_HINTS["tease"], context_hint(text))

    def test_resume_only_for_explicit_return_with_available_topic(self):
        h = exchange("Сравни две модели", "Первая быстрее.") + exchange("До завтра", "Спокойной ночи.")
        for text in ("На чём мы остановились?", "Привет, продолжим?", "Что дальше?"):
            hint = context_hint(text, h, resumed=True, daypart="morning")
            self.assertIn(_HINTS["resume"], hint)
            self.assertIn(_HINTS["work"], hint)
            self.assertNotIn("две модели", hint)
        for text in ("Привет", "Да", "Посчитай 20 + 30", "Я вернулся", "Ты физически рядом?"):
            self.assertNotIn(_HINTS["resume"], context_hint(text, h, resumed=True))
        self.assertNotIn(_HINTS["resume"], context_hint("Продолжим?", [], resumed=True))
        self.assertNotIn(_HINTS["resume"], context_hint("Что дальше?", exchange("Стоп", "Хорошо."), resumed=True))
        self.assertNotIn(_HINTS["resume"], context_hint("Что дальше?", exchange("До завтра", "Пока."), resumed=True))

    def test_repeated_vocatives_and_style_feedback(self):
        h = exchange("А", "Да, хозяин.") + exchange("Б", "Всё верно, хозяин.")
        self.assertIn(_HINTS["no_vocative"], context_hint("И как?", h))
        self.assertIn(_HINTS["no_vocative"], context_hint("Продолжай", exchange("а", "Знаешь, хозяин, пишем дальше.") + exchange("б", "Видишь, хозяин, уже готово.")))
        self.assertNotIn(_HINTS["no_vocative"], context_hint("И как?", exchange("а", "Есть хозяин дома") + exchange("б", "Вот хозяин машины")))
        self.assertNotIn(_HINTS["no_vocative"], context_hint("Новый вопрос", exchange("а", "Он сказал: «хозяин»") + exchange("б", "Она ответила: «хозяин»")))
        for text, key in (("Пиши проще", "plain_style"), ("Не называй меня «хозяин» каждый раз", "no_vocative"),
                          ("Не называй меня хозяином в каждом сообщении", "no_vocative"),
                          ("Не называй меня хозяином в каждом ответе", "no_vocative"),
                          ("Не задавай постоянно вопросы", "no_questions"),
                          ("Без встречных вопросов", "no_questions"), ("Отвечай немного теплее", "warm")):
            self.assertIn(_HINTS[key], context_hint(text))
        self.assertNotIn(_HINTS["plain_style"], context_hint("Он сказал: «пиши проще»"))
        self.assertNotIn(_HINTS["plain_style"], context_hint("Она пишет проще"))
        for quoted in ('Она сказала: «не задавай постоянно вопросы»', '«Не называй меня хозяином в каждом ответе»'):
            self.assertNotIn(_HINTS["no_vocative"], context_hint(quoted))
            self.assertNotIn(_HINTS["no_questions"], context_hint(quoted))
        self.assertNotIn(_HINTS["no_vocative"], context_hint("Не называй меня «зайка» каждый раз"))


if __name__ == "__main__":
    unittest.main()
