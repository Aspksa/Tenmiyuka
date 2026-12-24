"""Bounded goal threads and actual chat request safety, with no external model."""
import unittest
from uuid import uuid4

import test_chat
from dialogue_context import _HINTS, context_hint

GOAL="Цель: выбрать ноутбук Вереск. Бюджет: до 50000 рублей; срок: до 2 дней."
PLAN="План:\n1. Узнать параметры\n2. Сравнить\n3. Проверить"
ANSWER="Перейдём к следующей детали."


def pair(q,a=ANSWER):
    return [dict(role="user",content=q),dict(role="assistant",content=a)]


class GoalThreadTests(unittest.TestCase):
    def assert_hint(self,key,q,h=(),**kwargs):
        self.assertIn(_HINTS[key],context_hint(q,h,**kwargs))

    def assert_no_goal(self,q,h=(),**kwargs):
        out=context_hint(q,h,**kwargs)
        for key in ("mind_goal","mind_progress","mind_goal_done","mind_constraint_clash",
                    "mind_constraint_update","mind_constraint_added","mind_missing"):
            self.assertNotIn(_HINTS[key],out,(q,h))

    def test_long_chain_uses_author_goal_and_progress_not_generated_completion(self):
        h=pair(GOAL,PLAN)
        self.assert_hint("mind_goal","Что дальше?",h)
        # A generated claim alone cannot count as user-reported completion.
        h+=pair("Дальше","Я всё выполнила.")
        h+=pair("Дальше")+pair("Еще")+pair("Дальше")
        self.assert_hint("mind_goal","Ну чё там дальше-то?",h)
        self.assertNotIn("Вереск",context_hint("Что дальше?",h))
        self.assertNotIn("50000",context_hint("Что дальше?",h))
        self.assert_hint("mind_progress","Шаг 1 готов, что дальше?",h)
        h+=pair("Шаг 1 готов")+pair("Дальше")
        self.assert_hint("mind_progress","Что дальше?",h)
        # Completion is individual, not a prefix assigned by step number.
        h+=pair("Шаг 3 готов")
        self.assert_hint("mind_progress","Дальше",h)
        self.assert_hint("mind_goal_done","Выполнил шаг 2.",h)
        self.assert_hint("mind_unknown_step","Шаг 9 готов.",pair(GOAL,PLAN))

    def test_bounds_and_topic_change_or_unframed_content(self):
        h=pair(GOAL,PLAN)+pair("Дальше")*5
        for interrupted in (
            pair("Другая тема: проверь код."),
            pair("Стоп"),
            pair("Хочу отдохнуть."),
            pair("В нашей сцене мы в саду."),
            pair("Сколько времени во Владивостоке?"),
            pair('Он сказал: «Дальше».'),
        ):
            self.assert_no_goal("Что дальше?",h+interrupted)
        self.assert_no_goal("Что дальше?",h,resumed=True)
        self.assert_no_goal("Да",h)
        self.assert_no_goal("Дальше",pair("Просто поговорим.",GOAL)+pair("Дальше"))
        self.assert_no_goal("Дальше",pair("Цель: написать сцену встречи."))
        self.assert_no_goal("Дальше",pair("Цель: выбрать ноутбук; допустим, это выбор персонажа."))
        self.assert_no_goal("Дальше",pair(GOAL,PLAN)+pair("Дальше")*10)
        self.assert_no_goal("Дальше",h[:-1])
        self.assert_no_goal("Дальше",pair("[… начало пропущено …]\n"+GOAL,PLAN))
        self.assert_no_goal("«Дальше»",h)

    def test_closed_plan_vs_actual_choice_or_question(self):
        for response in ("Оставить синий или белый?", "Какой бюджет нужен?", "1. А\n2. Б"):
            self.assert_hint("mind_boundary_choice","Дальше",pair(GOAL,response))
        self.assert_hint("mind_goal","Дальше",pair(GOAL,PLAN))
        self.assert_hint("mind_unknown_step","Шаг 1 готов",pair(GOAL,"В списке 1. А и 2. Б"))
        self.assert_hint("mind_scope_unknown","Шаг 1 готов",[])
        self.assert_no_goal("Шаг 1 готов?",pair(GOAL,PLAN))
        self.assert_no_goal("Не выполнил шаг 1.",pair(GOAL,PLAN))

    def test_constraints_same_slot_explicit_correction_and_missing(self):
        h=pair(GOAL,PLAN)
        self.assert_hint("mind_constraint_added","Срок: до 48 часов",h)
        self.assert_hint("mind_constraint_clash","Бюджет до 60000 рублей",h)
        self.assert_hint("mind_constraint_clash","Новое условие: бюджет до 60000 рублей",h)
        self.assert_hint("mind_constraint_update","Поправка: бюджет до 60000 рублей",h)
        h+=pair("Бюджет до 60000 рублей")
        self.assert_hint("mind_constraint_clash","Дальше",h)
        h+=pair("Поправка: бюджет до 60000 рублей")
        self.assert_hint("mind_goal","Дальше",h)
        h+=pair("Поправка: срок ровно 1 день")
        self.assert_hint("mind_goal","Дальше",h)
        self.assert_hint("mind_missing","Не знаю бюджет",h)
        h+=pair("Не знаю бюджет")
        self.assert_hint("mind_missing","Дальше",h)
        self.assert_hint("mind_constraint_update","Поправка: бюджет до 55000 рублей",h)
        self.assert_no_goal("Бюджет до 60000 рублей?",h)
        self.assert_no_goal("Гипотеза: бюджет до 60000 рублей",h)
        self.assert_no_goal("Бюджет равен 50000 долларов",h)

    def test_one_question_depth_and_own_view_are_turn_local(self):
        self.assert_hint("mind_depth_first","Быстрый вопрос: сколько это стоит?")
        self.assert_hint("mind_depth_plan","Сначала сравни варианты, затем составь порядок действий.")
        self.assert_hint("mind_stance","Какой вариант ты рекомендуешь и почему?")
        for key in ("mind_depth_first","mind_depth_plan","mind_stance"):
            self.assertNotIn(_HINTS[key],context_hint("А дальше",pair("Привет","Привет")))
        for key,q in (("mind_stance",'Он сказал: «Какой вариант ты рекомендуешь и почему?»'),
                      ("mind_depth_plan","Не надо сначала сравнивать варианты, потом делать план.")):
            self.assertNotIn(_HINTS[key],context_hint(q))


class GoalThreadHTTP(unittest.TestCase):
    setUp=test_chat.ChatTests.setUp
    api=test_chat.ChatTests.api

    def send(self,cid,q,model="test/model"):
        return self.api("send",id=cid,text=q,model=model,confirmed=True,requestId=str(uuid4()))

    def test_visible_same_model_goal_hint_in_actual_request_no_old_model_transfer(self):
        self.api("connect",key=test_chat.KEY)
        cid=self.db.append_turn("",GOAL,PLAN,"test/model")
        for _ in range(5):self.db.append_turn(cid,"Дальше",ANSWER,"test/model")
        q="Ну чё там дальше-то?"
        self.send(cid,q)
        msg=self.calls[-1]["messages"]
        self.assertIn(_HINTS["mind_goal"],msg[0]["content"])
        self.assertNotIn("Вереск",msg[0]["content"])
        self.assertEqual(msg[-1],{"role":"user","content":q})
        self.assertIn(GOAL,[m["content"] for m in msg[1:-1]])
        # No implicit transfer, including when returning to the earlier model.
        self.send(cid,"Другая тема: проверь код.","test/other")
        self.send(cid,q)
        msg=self.calls[-1]["messages"]
        self.assertNotIn(_HINTS["mind_goal"],msg[0]["content"])
        self.assertNotIn(GOAL,[m["content"] for m in msg[1:]])

    def test_expired_notes_not_automatic_but_deliberate_search(self):
        self.api("memory-save",kind="fact",text="Актуально до 2000-01-01: Склад Вереск закрывается в восемь.")
        current=self.api("memory-save",kind="fact",text="Склад Вереск закрывается в девять.")["entry"]
        automatic=self.api("recall-preview",id="",text="Когда закрывается склад Вереск?",model="test/model")["memories"]
        self.assertEqual({row["memoryId"] for row in automatic},{current["memoryId"]})
        deliberate=self.api("recall-preview",id="",text="Найди в памяти: Склад Вереск закрывается",model="test/model")["memories"]
        self.assertTrue(any(row.get("freshness",{}).get("state")=="expired" for row in deliberate))
        self.assertEqual(self.calls,[])


if __name__=="__main__":unittest.main()
