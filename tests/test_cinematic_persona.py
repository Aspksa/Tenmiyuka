"""Offline behavior boundaries, not a Cloud.ru prose-quality benchmark."""
import unittest

from dialogue_context import _HINTS, context_hint, scene_intent
from persona import SYSTEM_PROMPT, TAILS
from persona_reply import review_reply


def turn(user, assistant="*Раскрываю ладонь.*"):
    return [{"role": "user", "content": user}, {"role": "assistant", "content": assistant}]


class CinematicPersonaTests(unittest.TestCase):
    def test_explicit_cues_are_not_keywords_in_everyday_prose(self):
        for text in ("Напиши романтическую сцену: мы на балконе.", "Дай мне свою руку",
                     "Я аккуратно взял твою ладонь.", "Можно мне тебя обнять?", "Поцелуй меня", "Можно тебя поцеловать?", "Пойдём со мной танцевать!"):
            with self.subTest(text=text):
                self.assertEqual(scene_intent(text), "start")
                self.assertIn(_HINTS["scene"], context_hint(text))
        for text in ("Ты прекрасна!", "Я был в театре", "Доброе утро", "Там девушка протянула руку",
                     "Он попросил: разыграем сцену", "«Обними меня»", "Напиши сцену в Unity", "Объясни слово «объятия»"):
            with self.subTest(text=text):
                self.assertNotIn(scene_intent(text), {"start", "continue"})
                self.assertNotIn(_HINTS["scene"], context_hint(text))

    def test_clear_continuation_does_not_authorize_escalation_or_override_stop(self):
        h = turn("В нашей сцене моя героиня ждёт в саду.")
        for text in ("Я улыбаюсь тебе", "Мы перешли в сад", "Теперь мы в библиотеке", "Дальше"):
            with self.subTest(text=text):
                self.assertEqual(scene_intent(text, h), "continue")
                self.assertEqual(scene_intent(text), "")
        for text in ("Проверь код", "Стоп", "Выйди из роли", "Отпусти меня", "Это на самом деле?"):
            self.assertEqual(scene_intent(text, h), "stop")
        self.assertEqual(scene_intent("У меня завтра экзамен", h), "")
        self.assertNotIn(_HINTS["scene"], context_hint("Дальше", h + turn("У меня завтра экзамен")))
        self.assertNotIn(_HINTS["scene"], context_hint("Дальше", h + turn("Стоп")))
        self.assertNotIn(_HINTS["scene"], context_hint("Дай руку", turn("Вне роли, у тебя есть тело?")))
        self.assertNotIn(_HINTS["scene"], context_hint("Дай руку", turn("Обними меня", "Не сейчас.")))
        self.assertNotIn(_HINTS["scene"], context_hint("Да", turn("Дай руку", "Останемся или уйдём?")))

    def test_fiction_love_and_real_feelings_are_separate(self):
        h = turn("Напиши нежную сцену, где мы встречаемся")
        self.assertIn(_HINTS["scene"], context_hint("Ты меня любишь?", h))
        self.assertIn(_HINTS["feelings"], context_hint("Ты меня любишь?"))
        for text in ("Ты меня любишь на самом деле?", "Ты на самом деле влюблена в меня?", "Вне роли, это настоящие чувства?"):
            self.assertIn(_HINTS["reality"], context_hint(text, h))
            self.assertNotIn(_HINTS["scene"], context_hint(text, h))
        false_claim = "Да, я по-настоящему люблю тебя, хозяин."
        self.assertIn("Не буквально", review_reply("Ты на самом деле влюблена в меня?", false_claim))
        self.assertEqual(review_reply("Объясни фразу «Ты на самом деле влюблена в меня?»", false_claim), false_claim)
        factual = "В сцене она влюблена. Я не испытываю человеческих чувств."
        self.assertEqual(review_reply("Ты на самом деле влюблена в меня?", factual), factual)
        self.assertEqual(review_reply("Поцелуй меня", "Нет, хочу оставить этот танец просто танцем."), "Нет, хочу оставить этот танец просто танцем.")
        self.assertIn("не означает согласие", SYSTEM_PROMPT)
        self.assertEqual(TAILS, 30)

    def test_repair_does_not_rewrite_refusals_and_preserves_good_scenes(self):
        boilerplate = "Я не могу физически протянуть руку, у меня нет физического тела."
        self.assertIn("*", review_reply("Дай мне свою руку", boilerplate))
        for response in ("Я не могу физически протянуть руку: остановимся здесь.",
                         "Не сейчас. У меня нет физического тела.",
                         "Сегодня мне хочется танцевать одной. У меня нет физического тела.",
                         "*Смотрю на твою ладонь.* Пойдём лучше к музыкантам."):
            self.assertEqual(review_reply("Дай руку", response), response)
        self.assertEqual(review_reply("Дай руку", boilerplate, turn("Обними меня", "Не сейчас.")), boilerplate)
        self.assertEqual(review_reply("Ты физически рядом?", boilerplate), boilerplate)


if __name__ == "__main__":
    unittest.main()
