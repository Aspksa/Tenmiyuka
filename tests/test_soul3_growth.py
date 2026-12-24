"""Soul 3.0 only attributes reviewed changes to exact, distinct evidence."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from experience import Experience
from growth_profile import growth_profile
from memory import Memory
from storage import Database


ADVICE = "По замыслу Тэнмиюка после неуместного совета вместо готового ответа сначала спрашивает, нужна ли помощь."
ASK = "В нашей сцене Тэнмиюка решила сначала спросить, нужна ли помощь."
REPLY = "В этой сцене после её решения сначала спросить, нужна ли помощь собеседник хотел выговориться."
DIRECT = "В нашей сцене королева решила сразу дать совет."
MAP = "По замыслу Тэнмиюка после ошибки в маршруте вместо догадки сверяет дорогу по карте."
ROUTE = "В нашей сцене королева решила сверить дорогу по карте."
FOUND = "В этой сцене после её решения сверить дорогу по карте путники нашли дорогу."
LISTEN = "По замыслу Тэнмиюка раньше предпочитала быстро завершать спор, а теперь предпочитает выслушивать возражения, потому что она упустила важную деталь."
OPINION = "В нашей сцене королева решила выслушать возражения. В итоге совет услышал обе стороны."


class SoulChecks(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
        self.db=Database(self.root);self.db.initialize();self.exp=Experience(self.db);self.memory=Memory(self.db)

    def put(self,q,c="",a="Хорошо.",refs=(),model="mock/model"):
        return self.db.append_turn(c,q,a,model,lesson_refs=list(refs))

    def pending(self,c):
        return self.exp.handle("experience-list",{"conversationId":c})["entries"]

    def review(self,c,q=None,**extra):
        e=next(i for i in self.pending(c) if q is None or i["quote"]==q)
        return self.exp.handle("experience-accept",dict(experienceId=e["experienceId"],**extra))["entry"]

    def accept(self,q,c="",**kw):
        c=self.put(q,c,**kw);return c,self.review(c,q)

    def revoke(self,entry):
        self.memory.revoke(dict(memoryId=entry["memoryId"],version=1))

    def checks(self,c="",secret=None):
        with self.db._connect() as con:
            con.execute("PRAGMA query_only=ON");con.execute("BEGIN")
            return growth_profile(con,c,secret)["development"]["soulJournal"]["practiceChecks"]

    def test_later_separate_accepted_choice_then_reviewed_exact_outcome(self):
        c=self.put(ADVICE)
        self.assertEqual(self.checks(c),[])
        p=self.review(c,ADVICE)
        check,=self.checks(c);self.assertEqual(check["status"],"pending")
        self.put(ASK,c)
        self.assertEqual(self.checks(c)[0]["status"],"pending")
        d=self.review(c,ASK)
        check,=self.checks(c);self.assertEqual(check["status"],"applied")
        self.assertEqual([x["messageId"] for x in check["sources"]],[p["messageId"],d["messageId"]])
        self.put(REPLY,c)
        self.assertEqual(self.checks(c)[0]["status"],"applied")
        o=self.review(c,REPLY)
        check,=self.checks(c);self.assertEqual(check["status"],"reviewed")
        self.assertEqual(check["steps"][-1]["text"],"собеседник хотел выговориться")
        self.assertEqual([x["messageId"] for x in check["sources"]],[p["messageId"],d["messageId"],o["messageId"]])
        self.assertNotIn("успеш",str(check).casefold())
        r=Database(self.root);r.initialize()
        with r._connect() as con:
            self.assertEqual(growth_profile(con,c)["development"]["soulJournal"]["practiceChecks"],[check])
        self.revoke(o);self.assertEqual(self.checks(c)[0]["status"],"applied")
        self.revoke(d);self.assertEqual(self.checks(c)[0]["status"],"pending")
        self.revoke(p);self.assertFalse(self.checks(c))

    def test_older_different_dialogue_unreviewed_and_assistant_examples_do_not_count(self):
        c,_=self.accept(ASK)
        self.accept(ADVICE,c,a=ASK)
        self.assertEqual(self.checks(c)[0]["status"],"pending")
        self.put("Как дела?",c,a=ASK)
        self.accept(ASK)
        self.assertEqual(self.checks()[0]["status"],"pending")
        self.accept("В нашей сцене королева решила проверить карту.",c)
        self.assertEqual(self.checks(c)[0]["status"],"pending")
        for q in ("Она сказала: «"+DIRECT+"»", "А что если "+DIRECT, "В нашей сцене Тэнмиюка решила показать пароль."):
            self.put(q,c)
            self.assertNotIn(q,[e["quote"] for e in self.pending(c)])
        self.assertEqual(self.checks(c)[0]["sources"][0]["conversationId"],c)

    def test_latest_opposite_choice_is_not_hidden_by_older_application(self):
        c,_=self.accept(ADVICE)
        self.accept(ASK,c)
        self.assertEqual(self.checks(c)[0]["status"],"applied")
        _,opposite=self.accept(DIRECT,c)
        row,=self.checks(c)
        self.assertEqual(row["status"],"pending")
        self.assertIn("не подтверждает",row["state"])
        self.assertEqual(row["sources"][-1]["messageId"],opposite["messageId"])
        self.revoke(opposite)
        self.assertEqual(self.checks(c)[0]["status"],"applied")

    def test_explicit_cause_and_separate_outcome_privacy_and_choice_edit(self):
        c,_=self.accept(MAP)
        _,d=self.accept(ROUTE,c)
        self.accept(FOUND,c)
        check,=self.checks(c)
        self.assertEqual(check["status"],"reviewed")
        self.assertEqual(check["steps"][-1]["text"],"путники нашли дорогу")
        self.assertEqual(self.checks(c,secret="путники нашли")[0]["status"],"applied")
        with self.db._write() as con:
            con.execute("UPDATE messages SET content='Другая запись' WHERE id=?",(d["messageId"],))
        self.assertEqual(self.checks(c)[0]["status"],"pending")
        self.assertEqual(len(self.checks(c)[0]["sources"]),1)

    def test_combined_authored_scene_with_outcome_and_conflicting_replacement(self):
        c,p=self.accept(LISTEN)
        self.accept(OPINION,c)
        self.assertEqual(self.checks(c)[0]["status"],"reviewed")
        opposite="По замыслу Тэнмиюка раньше предпочитала выслушивать возражения, а теперь предпочитает быстро завершать спор, потому что она поспешила с решением."
        self.put(opposite,c)
        self.review(c,opposite,replace=dict(memoryId=p["memoryId"],version=1))
        row,=self.checks(c)
        self.assertEqual(row["status"],"pending")
        self.assertEqual(row["sources"][0]["version"],2)

    def test_unrelated_or_unlinked_result_is_not_reviewed(self):
        c,_=self.accept(ADVICE)
        self.accept(ASK,c)
        # Choice text matches but outcome belongs to a different domain.
        off="В этой сцене после её решения сначала спросить, нужна ли помощь путники нашли дорогу."
        self.accept(off,c)
        self.assertEqual(self.checks(c)[0]["status"],"applied")
        self.assertNotIn("путники нашли дорогу",str(self.checks(c)))

    def test_accepted_communication_habit_and_current_trial_rating_are_distinct(self):
        c=self.put("Обсудим кофе?",a="Что возьмем? Какой сорт?")
        self.put("Ты задала сразу несколько вопросов.",c)
        self.put("Обсудим книгу?",c,a="Какую выбрать? Какой жанр?")
        self.put("Ты снова задала сразу несколько вопросов.",c)
        candidate=next(i for i in self.pending(c) if i["detail"]=="observed-habit")
        self.exp.handle("experience-accept",dict(experienceId=candidate["experienceId"]))
        rule=self.checks(c)[0]["sources"][0]
        self.assertEqual(self.checks(c)[0]["status"],"pending")
        self.put("Что сначала обсудим?",c,"Какой жанр выбрать?",[{"memoryId":rule["memoryId"],"version":rule["version"]}])
        row,=self.checks(c)
        self.assertEqual(row["status"],"applied")
        self.assertEqual(row["state"],"Формат соблюдён")
        self.assertNotIn("Какой жанр выбрать?",str(row))
        self.put("Мне понравился ответ.",c)
        row,=self.checks(c)
        self.assertEqual(row["status"],"reviewed")
        self.assertEqual(row["state"],"Автор оценил ответ, не результат")
        self.assertNotIn("memoryId",row["sources"][-1])
        with self.db._write() as con:
            con.execute("UPDATE messages SET content='Другая запись' WHERE id=?",(candidate["habitSources"][0]["messageId"],))
        self.assertFalse(self.checks(c))

    def test_trial_failure_is_literal_and_new_model_unqualified_result_not_attributed(self):
        c=self.put("Обсудим кофе?",a="Что возьмем? Какой сорт?")
        self.put("Ты задала сразу несколько вопросов.",c)
        self.put("Обсудим книгу?",c,a="Какую выбрать? Какой жанр?")
        self.put("Ты снова задала сразу несколько вопросов.",c)
        candidate=next(i for i in self.pending(c) if i["detail"]=="observed-habit")
        self.exp.handle("experience-accept",dict(experienceId=candidate["experienceId"]))
        rule=self.checks(c)[0]["sources"][0]
        ref={"memoryId":rule["memoryId"],"version":rule["version"]}
        self.put("Почему программа не работает?",c,"Проверь журнал.",[ref])
        self.put("Не помогло.",c)
        row,=self.checks(c)
        self.assertEqual(row["status"],"reviewed")
        self.assertEqual(row["steps"][-1]["text"],"Автор сообщил, что совет не помог.")
        self.put("Почему программа все еще не работает?",c,"Проверь настройки.",[ref])
        self.put("Помогло.",c,model="mock/other")
        row,=self.checks(c)
        self.assertEqual(row["status"],"applied")
        self.assertFalse(any("помог" in step["text"] for step in row["steps"]))

    def test_generic_map_check_requires_route_context(self):
        c,_=self.accept(MAP)
        self.accept("В нашей сцене королева решила проверить карту.",c)
        self.assertEqual(self.checks(c)[0]["status"],"pending")
        self.accept("В нашей сцене королева решила проверить карту, потому что дорога была незнакомой.",c)
        self.assertEqual(self.checks(c)[0]["status"],"applied")
