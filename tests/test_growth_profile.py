"""Finite local portrait: actual reviewed SQLite sources, no network/LLM."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cloudru import ChatError
from experience import Experience
from growth_profile import growth_profile
from memory import Memory
from storage import Database


class GrowthProfile(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup);self.db=Database(Path(tmp.name));self.db.initialize()
        self.x=Experience(self.db);self.m=Memory(self.db)

    def put(self,user,cid="",reply="Хорошо."):
        return self.db.append_turn(cid,user,reply,"test/a")

    def get(self,cid):
        return self.x.handle("experience-list",{"conversationId":cid})["entries"]

    def review(self,e,**kw):
        return self.x.handle("experience-accept",{"experienceId":e["experienceId"],**kw})["entry"]

    def profile(self,cid="",secret=None):
        with self.db._connect() as con:
            con.execute("PRAGMA query_only=ON");con.execute("BEGIN")
            return growth_profile(con,cid,secret)

    @staticmethod
    def facet(profile,k):
        return next(f for f in profile["facets"] if f["key"]==k)

    def test_confirmed_is_not_unreviewed_work_or_emotions_and_private_never_escapes(self):
        cid=self.put("Мне интересно обсуждать музыку.")
        before=self.profile(cid);f=self.facet(before,"understanding")
        self.assertEqual((f["confirmed"],f["pending"],f["confidence"]),(0,1,"proposed"))
        self.assertNotIn("музыку",str(before));e=self.review(self.get(cid)[0])
        f=self.facet(self.profile(cid),"understanding")
        self.assertEqual((f["confirmed"],f["pending"],f["confidence"]),(1,0,"confirmed"))
        self.assertEqual(f["sources"][0]["memoryId"],e["memoryId"]);self.assertEqual(f["sources"][0]["version"],1)
        self.assertEqual(self.facet(self.profile(cid,secret="музыку"),"understanding")["confirmed"],0)
        self.m.save(dict(text="Личное произвольное утверждение.",kind="fact"))
        self.put("Завтра проверишь?",reply="Завтра проверю отчет.")
        self.assertEqual(self.facet(self.profile(),"initiative")["confidence"],"none")
        self.assertNotIn("проверю отчет",str(self.profile()))
        self.m.revoke({"memoryId":e["memoryId"],"version":1})
        self.assertFalse(self.facet(self.profile(cid),"understanding")["sources"])
        self.assertFalse(self.profile()["links"])
        self.assertTrue(self.profile()["canon"]["protected"]);self.assertEqual(self.profile()["canon"]["tails"],30)

    def test_conflict_requires_same_slot_and_current_version_and_scope(self):
        cid=self.put("Обычно отвечай не подробно, а коротко.")
        old=self.review(self.get(cid)[0]);cid2=self.put("Обычно отвечай не коротко, а подробно.")
        other=self.put("Пусть Тэнмиюка предпочитает чай.")
        self.assertFalse(self.profile(cid2)["conflicts"]);self.assertFalse(self.profile(other)["conflicts"])
        f,=self.profile()["conflicts"]
        self.assertEqual((f["current"]["value"],f["proposed"]["value"],f["slot"]),("Коротко","Подробно","length"))
        self.assertEqual(f["current"]["memoryId"],old["memoryId"])
        self.m.save(dict(kind="fact",text="Другой ручной текст.",memoryId=old["memoryId"],version=1))
        self.assertFalse(self.profile()["conflicts"])
        self.assertFalse(self.facet(self.profile(cid),"communication")["confirmed"])

    def test_habit_and_corrections_share_evidence_not_just_the_topic(self):
        cid=self.put("Обсудим кофе? ",reply="Что взять? Что взять?")
        self.put("Ты повторила вопрос.",cid)
        self.put("Обсудим музыку?",cid,reply="Что взять? Что взять?")
        self.put("Ты снова повторила вопрос.",cid)
        habit=next(e for e in self.get(cid) if e["detail"]=="observed-habit");h=self.review(habit)
        data=self.profile(cid)
        self.assertTrue(any({x["from"],x["to"]}=={"style-feedback","reviewed-habit"} and
                        x["reason"]=="Общая исходная реплика" for x in data["links"]))
        self.assertNotIn("Обсудим кофе",str(data));self.assertNotIn("Что взять?",str(data))
        with self.db._write() as c:
            c.execute("UPDATE messages SET content='Новый вопрос?' WHERE id=?",(habit["habitSources"][0]["priorMessageId"],))
        data=self.profile(cid)
        self.assertNotIn(h["memoryId"],str(data));self.assertFalse(data["links"])
        self.assertEqual(self.facet(data,"communication")["confirmed"],0)
        with self.assertRaises(ChatError):self.profile("not-a-thread")

    def test_fiction_separate_from_user_and_single_choice_not_a_proven_skill(self):
        c=self.put("В нашей сцене королева решила проверить карту.")
        one=self.review(self.get(c)[0]);self.assertEqual(self.facet(self.profile(c),"scene")["confirmed"],1)
        self.assertEqual(self.facet(self.profile(c),"story-reasoning")["confidence"],"none")
        self.put("В этой сцене после её решения проверить карту путники нашли дорогу.",c)
        self.review(self.get(c)[0]);data=self.profile(c)
        self.assertEqual(self.facet(data,"story-reasoning")["confirmed"],1)
        self.assertTrue(any(x["reason"]=="Общая исходная реплика" for x in data["links"]))
        self.assertFalse(self.facet(data,"understanding")["sources"])
        self.db.delete_conversation(c);self.assertFalse(self.profile()["links"])
        self.assertNotIn(one["memoryId"],str(self.profile()))

    def test_bounded_and_no_global_rows_in_scoped_view(self):
        cid=self.put("Пусть Тэнмиюка предпочитает кофе.")
        for _ in range(98):self.put("Пусть Тэнмиюка предпочитает чай.")
        data=self.profile();self.assertTrue(data["limited"])
        self.assertEqual(self.facet(data,"character")["pending"],96)
        self.assertEqual(len(self.facet(data,"character")["sources"]),3)
        scoped=self.profile(cid);self.assertFalse(scoped["limited"])
        self.assertEqual(self.facet(scoped,"character")["pending"],1)
