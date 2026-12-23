"""Model-free semantic joins between concrete confirmed local receipts."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cloudru import ChatError
from experience import Experience
from growth_profile import growth_profile
from memory import Memory
from storage import Database


CHOICE="В нашей сцене королева решила действовать без плана, потому что она не хотела торопиться."
AFTER="В этой сцене после её решения действовать без плана они пропустили деталь; поэтому она решила пересмотреть свой подход."
SHIFT="По замыслу Тэнмиюка теперь предпочитает чёткий план, потому что в прошлой сцене они пропустили деталь."
class Paths(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
        self.db=Database(self.root);self.db.initialize();self.x=Experience(self.db);self.m=Memory(self.db)
    def put(self,q,c="",a="Хорошо.",refs=()):return self.db.append_turn(c,q,a,"mock/model",lesson_refs=list(refs))
    def pending(self,c):return self.x.handle("experience-list",{"conversationId":c})["entries"]
    def approve(self,c,q=None,**extra):
        e=next(i for i in self.pending(c) if q is None or i["quote"]==q)
        return self.x.handle("experience-accept",dict(experienceId=e["experienceId"],**extra))["entry"]
    def view(self,c="",secret=None):
        with self.db._connect() as con:
            con.execute("PRAGMA query_only=ON");con.execute("BEGIN")
            return growth_profile(con,c,secret)
    def paths(self,c="",secret=None):return self.view(c,secret)["development"]["paths"]
    def ref(self,e):
        if "version" in e:return {k:e[k] for k in ("memoryId","version")}
        # experience-accept deliberately reports an observation, not a note ref.
        return next({k:n[k] for k in ("memoryId","version")} for n in self.m.search()["entries"] if n["memoryId"]==e["memoryId"])

    def test_requires_review_of_each_original_dedicated_report(self):
        c=self.put(CHOICE);self.put(AFTER,c);self.put(SHIFT,c)
        self.approve(c,SHIFT);self.approve(c,AFTER)
        self.assertFalse(self.paths(c));self.approve(c,CHOICE)
        path,=self.paths(c);self.assertEqual(path['kind'],'decision-conviction')
        self.assertEqual([x["label"] for x in path["steps"]],["Решение","Названная причина","Последствие","Вывод героини","Принятая позиция"])
        self.assertEqual(len(path["sources"]),3);self.assertFalse(self.paths(c,"не хотела"))
        with self.db._write() as con:
            con.execute("UPDATE messages SET content='По другой причине' WHERE id=?",(path["sources"][0]["messageId"],))
        self.assertFalse(self.paths(c))
    def test_different_council_outcomes_cannot_be_substituted_for_evidence(self):
        old="По замыслу Тэнмиюка предпочитает короткое голосование."
        new="В нашей истории королева теперь предпочитает открытое обсуждение, потому что в прошлой сцене совет услышал обе стороны."
        wrong="В нашей сцене королева решила дать советнику слово. В итоге совет нашёл ошибку."
        right="В нашей сцене королева решила дать советнику слово. В итоге совет услышал обе стороны."
        c=self.put(old);e=self.approve(c,old)
        self.put(wrong,c);self.approve(c,wrong);self.put(new,c);self.assertFalse(self.pending(c))
        self.put(right,c);self.approve(c,right);self.put(new,c)
        self.assertEqual(self.view(c)["conflicts"][0]["proposed"]["value"],"Открытое обсуждение")
        self.approve(c,new,replace=self.ref(e))
        path,=self.paths(c);self.assertEqual(path["kind"],"decision-conviction")
        self.assertEqual([s["label"] for s in path["steps"]],["Решение","Последствие","Принятая позиция"])
        self.assertEqual(len(path["sources"]),2)
        restart=Database(self.root);restart.initialize()
        with restart._connect() as con:self.assertEqual(growth_profile(con,c)["development"]["paths"],[path])

    def test_choice_alone_or_praise_not_development_and_declared_revision_remains_distinct(self):
        c=self.put(CHOICE,a=AFTER);self.approve(c,CHOICE)
        self.put("Мне понравился ответ.",c)
        self.assertFalse(self.paths(c))
        c=self.put(CHOICE);decision=self.approve(c,CHOICE);self.put(AFTER,c);self.approve(c,AFTER)
        row,=self.paths(c);self.assertEqual(row["kind"],"decision-reflection");self.assertEqual(row["steps"][-1]["text"],"она решила пересмотреть свой подход")
        self.m.revoke(self.ref(decision));self.assertFalse(self.paths(c))

    def test_named_tradition_and_memento_need_same_confirmed_episode(self):
        b="В нашей сцене мы гуляли в саду."
        nom="По замыслу наша с Тэнмиюкой общая традиция: прогулка в саду."
        memoir="По замыслу Тэнмиюка особенно дорожит воспоминанием о прогулке в саду."
        c=self.put(b);e=self.approve(c,b);self.put(nom,c);self.approve(c,nom)
        other=self.put(memoir);elsewhere=self.approve(other,memoir);self.assertFalse(self.paths())
        self.m.revoke(self.ref(elsewhere));self.put(memoir,c);self.approve(c,memoir)
        row,=self.paths(c);self.assertEqual(row["kind"],"remembered-custom")
        self.assertEqual(len(row["sources"]),3);self.assertEqual(row["sources"][0]["messageId"],e["messageId"])
        self.m.revoke(self.ref(e));self.assertFalse(self.paths(c))

    def test_new_spoken_register_is_choice_not_automatic_feeling(self):
        q1="По замыслу Тэнмиюка в споре обычно отвечает сухой шуткой о ситуации."
        q2="В нашей истории Тэнмиюка теперь в споре обычно отвечает прямо и без подколов, потому что так проще услышать возражения."
        c=self.put(q1);e=self.approve(c,q1);self.put(q2,c)
        self.assertEqual(self.view(c)["conflicts"][0]["label"],"Манера спора")
        with self.assertRaises(ChatError):self.approve(c,q2)
        new=self.approve(c,q2,replace=self.ref(e));row,=self.view(c)["development"]["diary"]
        self.assertEqual(row["reason"],"так проще услышать возражения");self.assertEqual(row["before"],q1)
        self.assertFalse(self.view(c,"возражения")["development"]["diary"])
        self.assertFalse(self.paths(c));self.m.revoke(self.ref(new))
        self.assertFalse(self.view(c)["development"]["diary"])
    def test_actual_application_not_a_rating_or_a_hypothetical_score(self):
        c=self.put("Обсудим кофе?",a="Что возьмем? Какой сорт?")
        self.put("Ты задала сразу несколько вопросов.",c)
        self.put("Обсудим книгу?",c,a="Какую выбрать? Какой жанр?")
        self.put("Ты снова задала сразу несколько вопросов.",c)
        h=next(i for i in self.pending(c) if i["detail"]=="observed-habit")
        self.x.handle("experience-accept",dict(experienceId=h["experienceId"]))
        rule=self.view(c)["development"]["habits"][0]["sources"][0]
        self.assertFalse(self.paths(c))
        self.put("Что сначала обсудим?",c,"Какой жанр взять?",[self.ref(rule)])
        result,=self.paths(c)
        self.assertEqual((result["kind"],result["steps"][-1]["text"]),("habit-practice","Не больше одного вопроса."))
        self.assertIn("mock/model",result["detail"]);self.assertNotIn("Какой жанр",str(result))
        self.m.revoke(self.ref(rule));self.assertFalse(self.paths(c))
    def test_canon_conflict_not_an_accepted_experience(self):
        c=self.put("В нашей истории у Тэнмиюки 20 хвостов.")
        self.assertFalse(self.pending(c));self.assertFalse(self.paths(c))
        self.assertEqual(len(self.view(c)["development"]["canonWarnings"]),1)
        c=self.put("В этой сцене видны два хвоста.")
        self.assertFalse(self.view(c)["development"]["canonWarnings"])
