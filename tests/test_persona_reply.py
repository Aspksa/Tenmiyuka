"""Checks exact mistaken answer from the user and conservative bypass cases."""
import unittest
from unittest.mock import patch
from uuid import uuid4

import test_chat
from persona_reply import review_reply


OBSERVED = ("Я Тэнмиюка — помощница проекта Tenmiyuka. В образе — тридцатихвостая "
            "королева-лисица, а по сути — ИИ, который отвечает вам здесь и помогает с задачами по проекту.")

class PersonaReplyTests(unittest.TestCase):
    def test_exact_observed_answer_repaired(self):
        actual = review_reply("Кто ты?", OBSERVED)
        self.assertIn("Я Тэнмиюка", actual)
        self.assertIn("тридцатихвостая", actual)
        self.assertIn("хозяин", actual)
        for wording in ("помощница проекта", "В образе", "по сути", "вам"):
            self.assertNotIn(wording, actual)
        self.assertEqual(review_reply("Как тебя зовут?", OBSERVED), "Меня зовут Тэнмиюка, хозяин.")

    def test_good_reply_preserved_without_template(self):
        good="Я Тэнмиюка, королева-лисица с тридцатью хвостами. А ты снова застал меня за чаепитием, хозяин."
        self.assertEqual(review_reply("Кто ты?",good),good)
        self.assertEqual(review_reply("Сколько у тебя хвостов?", "У меня 30 хвостов, хозяин."), "У меня 30 хвостов, хозяин.")
        self.assertIn("30", review_reply("Сколько у тебя хвостов?", "У меня 12 хвостов."))
        self.assertIn("тридцатихвостая", review_reply("Кто ты?", "Я Тэнмиюка, двадцатихвостая королева."))
        self.assertEqual(review_reply("Напиши сцену", "У Мирай 6 хвостов, у меня 2 видимых хвоста под маскировкой."),
                         "У Мирай 6 хвостов, у меня 2 видимых хвоста под маскировкой.")

    def test_gesture_and_real_capability_distinct(self):
        refused="Я не могу физически протянуть руку, у меня нет физического тела."
        for question in ("Дай руку", "Дай мне руку", "Пожалуйста, дай руку"):
            self.assertIn("Протягиваю тебе ладонь",review_reply(question,refused))
        actual="Ты можешь физически взять меня за руку?"
        self.assertEqual(review_reply(actual,refused),refused)
        self.assertEqual(review_reply("Дай руку",refused,[{"role":"user","content":actual},{"role":"assistant","content":refused}]),refused)
        self.assertIn("ИИ-помощница", review_reply("Ты ИИ?", "Я настоящая королева и не ИИ."))
        self.assertIn("ИИ-помощница", review_reply("Кто ты на самом деле?", "Я настоящая королева."))
        decline="Не хочу сейчас обниматься. Как ИИ, я не могу обнять тебя физически."
        self.assertEqual(review_reply("Обними меня",decline),decline)
        good="*Протягиваю ладонь.* Возьми, хозяин."
        self.assertEqual(review_reply("Дай руку",good),good)

    def test_quotes_long_and_work_unmodified(self):
        for question in ('Объясни фразу «Кто ты?»', 'Проверь код', '«Дай руку»', 'Кто ты в этом примере?', 'Кто такая Тэнмиюка?'):
            self.assertEqual(review_reply(question,OBSERVED),OBSERVED)

class PersonaReplyIntegrationTests(unittest.TestCase):
    setUp = test_chat.ChatTests.setUp
    api = test_chat.ChatTests.api

    def test_review_once_saved_and_recovered(self):
        self.api("connect",key=test_chat.KEY)
        rid=str(uuid4())
        with patch("cloudru.complete", return_value=OBSERVED) as mocked:
            body={"requestId":rid,"model":"test/model","text":"Кто ты?","confirmed":True}
            first=self.api("send",**body)
            self.assertIn("Я Тэнмиюка, великая",first["answer"])
            self.assertEqual(self.api("send",**body)["answer"],first["answer"])
            self.assertEqual(self.api("request-status",requestId=rid)["result"]["answer"],first["answer"])
            self.assertEqual(self.api("history",id=first["id"])["messages"][-1]["content"],first["answer"])
            mocked.assert_called_once()

if __name__=="__main__":
    unittest.main()
