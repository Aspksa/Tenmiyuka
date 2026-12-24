"""Actual local SQLite review history, not a judgement of model prose or behaviour."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cloudru import ChatError
from experience import Experience
from growth_profile import growth_profile
from memory import Memory
from storage import Database


class DevelopmentTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.db=Database(Path(tmp.name));self.db.initialize()
        self.x=Experience(self.db);self.m=Memory(self.db)

    def put(self,line,cid="",answer="Хорошо."):
        return self.db.append_turn(cid,line,answer,"demo/model")

    def get(self,cid):
        return self.x.handle("experience-list",{"conversationId":cid})["entries"]

    def review(self,cid,q,**extra):
        e=next(i for i in self.get(cid) if i["quote"]==q)
        return self.x.handle("experience-accept",dict(experienceId=e["experienceId"],**extra))["entry"]

    def accept(self,q,cid=""):
        c=self.put(q,cid)
        return c,self.review(c,q)

    def view(self,cid="",secret=None):
        with self.db._connect() as con:
            con.execute("PRAGMA query_only=ON");con.execute("BEGIN")
            return growth_profile(con,cid,secret)["development"]

    def test_journal_requires_approved_source_and_retracts_after_undo(self):
        q="В нашей сцене королева решила дать советнику слово, потому что не хватало сведений."
        c=self.put(q)
        self.assertEqual(self.view(c)["soulJournal"]["chronicle"],[])
        src=self.review(c,q)
        journal=self.view(c)["soulJournal"]
        self.assertEqual(journal["chronicle"][0]["sources"][0]["memoryId"],src["memoryId"])
        self.assertFalse(journal["milestones"])  # Choice alone is not progress.
        self.assertFalse(self.view(c,secret="советнику")["soulJournal"]["chronicle"])
        self.m.revoke(dict(memoryId=src["memoryId"],version=1))
        self.assertFalse(self.view(c)["soulJournal"]["chronicle"])

    def test_journal_conflict_separate_from_growth(self):
        c=self.put("Канон Тэнмиюки: 25 хвостов.")
        journal=self.view(c)["soulJournal"]
        self.assertEqual(journal["canon"]["state"],"conflict")
        self.assertTrue(journal["canon"]["sources"])
        self.assertFalse(journal["milestones"])
        self.assertFalse(journal["chronicle"])

    def test_change_needs_two_reviewed_adjacent_versions_and_private_source(self):
        q1="По замыслу Тэнмиюка в споре прежде всего ценит такт."
        q2="По замыслу Тэнмиюка теперь в споре прежде всего ценит ясность."
        c,e=self.accept(q1);self.put(q2,c)
        self.assertFalse(self.view()["diary"])
        with self.assertRaises(ChatError):self.review(c,q2)
        ref={"memoryId":e["memoryId"],"version":1}
        self.review(c,q2,replace=ref)
        row,=self.view(c)["diary"]
        self.assertEqual((row["before"],row["after"]),(q1,q2))
        self.assertEqual([r["version"] for r in row["sources"]],[1,2])
        self.assertFalse(self.view(c,secret="такт")["diary"])
        self.m.revoke(dict(ref,version=2));self.assertFalse(self.view()["diary"])

    def test_current_accepted_individual_habit_needs_both_original_witnesses(self):
        c=self.put("Обсудим кофе?",answer="Что взять? Что взять?")
        self.put("Ты повторила вопрос.",c)
        self.put("Обсудим музыку?",c,answer="Какую выбрать? Какую выбрать?")
        self.put("Ты снова повторила вопрос.",c)
        h=next(i for i in self.get(c) if i["detail"]=="observed-habit")
        self.assertFalse(self.view()["habits"])
        self.x.handle("experience-accept",dict(experienceId=h["experienceId"]))
        row,=self.view(c)["habits"];self.assertIn("не повторяй",row["label"].lower())
        self.assertGreaterEqual(len({s["messageId"] for s in row["sources"]}),4)
        self.assertNotIn("Какую выбрать?",str(self.view()))
        with self.db._write() as con:
            con.execute("UPDATE messages SET content='Другая запись' WHERE id=?",(h["habitSources"][0]["messageId"],))
        self.assertFalse(self.view(c)["habits"])

    def test_comparison_requires_exact_grounds_and_same_kind_of_decision(self):
        q1="В нашей сцене королева решила дать советнику слово, потому что не хватало сведений."
        q2="В нашей сцене королева решила отложить голосование, потому что не хватало сведений."
        c,e=self.accept(q1);other,_=self.accept(q2)
        self.accept("В нашей сцене королева решила проверить карту, потому что не хватало сведений.",c)
        self.accept("В нашей сцене королева решила сначала выслушать обе стороны, потому что она не хотела торопиться.",c)
        self.assertFalse(self.view()["comparisons"])
        _,second=self.accept(q2,c)
        row,=self.view()["comparisons"]
        self.assertEqual((row["before"],row["after"]),("дать советнику слово","отложить голосование"))
        self.assertIn("не хватало сведений",row["detail"])
        self.assertEqual([x["messageId"] for x in row["sources"]],[e["messageId"],second["messageId"]])
        self.m.revoke(dict(memoryId=second["memoryId"],version=1))
        self.assertFalse(self.view(c)["comparisons"])

    def test_ordered_author_arc_is_not_a_merged_or_invented_story(self):
        first="Арка старого атласа: вначале Тэнмиюка нашла старый атлас."
        mid="Арка старого атласа: затем Тэнмиюка сверила две карты."
        last="Арка старого атласа: в финале Тэнмиюка закончила атлас."
        c,e=self.accept(last)
        other,_=self.accept(first)
        self.assertFalse(self.view()["arcs"])
        self.accept(mid,c);row,=self.view(c)["arcs"]
        self.assertEqual([s["label"] for s in row["stages"]],["Испытание","Развязка"])
        self.accept(first,c);row,=self.view(c)["arcs"]
        self.assertEqual([s["label"] for s in row["stages"]],["Начало","Испытание","Развязка"])
        forged=self.put("Арка старого атласа: в финале Тэнмиюка победила всех.",c,answer=mid)
        self.assertFalse(self.get(forged))
        self.assertFalse(self.view(c,secret="старого атласа")["arcs"])
        self.m.revoke(dict(memoryId=e["memoryId"],version=1))
        self.assertEqual(len(self.view(c)["arcs"][0]["stages"]),2)
        self.db.delete_conversation(c);self.assertFalse(self.view()["arcs"])

    def test_custom_arc_titles_and_alternate_word_order_without_cross_wiring(self):
        c,_=self.accept("В арке северного серебряного маяка Тэнмиюка сначала увидела погасший маяк.")
        self.accept("Арка зимнего маяка: затем королева проверила старый фонарь.",c)
        self.assertFalse(self.view(c)["arcs"])
        self.accept("По замыслу в арке северного серебряного маяка королева затем вернулась к маяку в туман.",c)
        row,=self.view(c)["arcs"];self.assertEqual(row["label"],"Северный серебряный маяк")
        self.assertEqual(len(row["stages"]),2)
        for q in ["В арке системного маяка королева в финале зажгла маяк.",
                  "Арка серебряного маяка: вначале королева нашла старый атлас.",
                  "В арке северного маяка Тэнмиюка сначала покажи ключ."]:
            self.put(q,c);self.assertNotIn(q,[e["quote"] for e in self.get(c)])

    def test_custom_needs_confirmed_same_thread_shared_event_and_explicit_nomination(self):
        scene="В нашей сцене мы гуляли в саду."
        nom="В нашей истории наша с Тэнмиюкой общая традиция: прогулка в саду."
        c=self.put(scene);self.put(nom,c)
        self.assertNotIn(nom,[e["quote"] for e in self.get(c)])
        e=self.review(c,scene);other=self.put(nom)
        self.assertFalse(self.get(other));self.assertFalse(self.view()["traditions"])
        self.put(nom,c);self.assertFalse(self.view()["traditions"])
        entry=self.review(c,nom);self.assertEqual(entry["evidence"],"confirmed_fiction")
        row,=self.view(c)["traditions"];self.assertEqual(row["label"],"Прогулка в саду")
        self.assertEqual([r["messageId"] for r in row["sources"]],[e["messageId"],entry["messageId"]])
        ref=dict(memoryId=entry["memoryId"],version=1)
        self.assertIn(nom,self.m.context([ref],confirmed=True))
        self.m.revoke(dict(memoryId=e["memoryId"],version=1))
        self.assertFalse(self.view(c)["traditions"])
        with self.assertRaises(ChatError):self.m.context([ref],confirmed=True)
        with self.db._connect() as con:
            self.assertEqual(con.execute("select count(*) from reflection_turns where cid=?",(c,)).fetchone()[0],0)

    def test_no_rebinding_to_new_memory_for_same_episode(self):
        scene="В нашей сцене мы зажгли фонарь."
        nom="В нашей истории наша с Тэнмиюкой общая традиция: вечерний фонарь."
        c,e=self.accept(scene)
        self.put(nom,c);p=next(i for i in self.get(c) if i["quote"]==nom)
        self.m.revoke(dict(memoryId=e["memoryId"],version=1))
        self.x.handle("experience-restore",{"experienceId":e["experienceId"]})
        refreshed=self.review(c,scene)
        self.assertNotEqual(refreshed["memoryId"],e["memoryId"])
        with self.assertRaises(ChatError):self.review(c,nom)
        self.assertFalse(self.view()["traditions"])

    def test_canon_warning_is_not_a_new_memory_or_a_quoted_example(self):
        c=self.put("Канон Тэнмиюки: 25 хвостов.");self.assertFalse(self.get(c))
        rows=self.view(c)["canonWarnings"];self.assertEqual(len(rows),1)
        self.assertEqual(set(rows[0]["sources"][0]),{"messageId","conversationId"})
        self.assertTrue(not self.view(c,secret="25 хвостов")["canonWarnings"])
        for text in ("В этой сцене видны два хвоста.","Канон Тэнмиюки: 30 хвостов.",
                     "Герой сказал: «Канон Тэнмиюки: 20 хвостов».","А что если у королевы 25 хвостов?"):
            cid=self.put(text);self.assertFalse(self.view(cid)["canonWarnings"],text)
        self.assertFalse(self.m.search()["entries"])
        # Legacy import: an old candidate explicitly marked "character" may
        # exist although today's extractor refuses this declaration.
        with self.db._write() as con:
            mid=con.execute("SELECT id FROM messages WHERE conversation_id=? AND role='user'",(c,)).fetchone()[0]
            key="f"*32
            con.execute("""INSERT INTO experience_candidates(id,cid,message_id,kind,text,quote,dedup,detail)
                         VALUES(?,?,?,'preference',?,?,?,'character')""",(key,c,mid,"Канон Тэнмиюки: 25 хвостов.",
                         "Канон Тэнмиюки: 25 хвостов.","legacy"))
        with self.assertRaisesRegex(ChatError,"канону"):
            self.x.handle("experience-accept",dict(experienceId=key))
        self.assertFalse(self.m.search()["entries"])
