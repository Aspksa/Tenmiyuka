"""Soul 3.0 author-reviewed contextual worldview, dilemmas, goals and interests."""
import tempfile
import unittest
from pathlib import Path

from cloudru import ChatError
from conversation_recall import Recall
from experience import Experience, _norm, _slot
from memory import Memory
from persona import SYSTEM_PROMPT,TAILS
from queen_biography import biography,descriptor
from storage import Database


class Soul3CharacterTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.db=Database(self.root)
        self.db.initialize()
        self.exp=Experience(self.db)
        self.mem=Memory(self.db)

    def put(self,line,cid=""):
        return self.db.append_turn(cid,line,"Поняла, хозяин.","mock-A")

    def pending(self,cid):
        return self.exp.handle("experience-list",{"conversationId":cid})["entries"]

    def accept(self,candidate,**extra):
        return self.exp.handle("experience-accept",dict(experienceId=candidate["experienceId"],**extra))

    def archive(self,cid=""):
        with self.db._connect() as con:
            con.execute("PRAGMA query_only=ON")
            return biography(con,cid)["entries"]

    def test_scoped_rank_separate_worldview_and_reviewed_revision(self):
        first="По замыслу Тэнмиюка в управлении королевством ставит справедливость выше порядка, а порядок выше решительности."
        journey="Пусть Тэнмиюка в путешествии ставит любопытство выше осторожности."
        c=self.put(first)
        self.assertEqual(self.archive(),[])
        a,=self.pending(c);self.accept(a)
        j=self.put(journey);b,=self.pending(j)
        self.assertIsNone(b["replacement"]);self.accept(b)
        row,=self.archive(c)
        self.assertEqual(row["worldview"],dict(context="В управлении королевством",priorities=["Справедливость","Порядок","Решительность"]))
        keep=dict(memoryId=row["memoryId"],version=row["version"])
        # A two-element ranking is another clear correction; establish it
        # separately in the dialogue before revising to its exact reverse.
        c2=self.put("По замыслу Тэнмиюка в управлении королевством ставит справедливость выше порядка.")
        r,=self.pending(c2)
        self.assertEqual(r["replacement"]["quote"],first)
        with self.assertRaises(ChatError):
            self.mem.context([keep],confirmed=True,current_text=r["quote"])
        # A change in one context is not a correction of another context.
        self.assertIn(first,self.mem.context([keep],confirmed=True,current_text=journey))
        with self.assertRaises(ChatError):self.accept(r)
        self.accept(r,replace=keep)
        current,=self.archive(c2)
        ref=dict(memoryId=current["memoryId"],version=current["version"])
        rev="По замыслу Тэнмиюка раньше в управлении королевством ставила справедливость выше порядка, а теперь ставит порядок выше справедливости, потому что она упустила важную деталь."
        self.assertEqual(_slot(rev)[0],_slot(first)[0])
        c3=self.put(rev);r2,=self.pending(c3)
        self.assertEqual(r2["replacement"]["memoryId"],ref["memoryId"])
        self.assertNotIn(rev,[x["text"] for x in self.archive()])
        self.accept(r2,replace=ref)
        changed,=self.archive(c3)
        self.assertEqual(changed["worldview"]["priorities"],["Порядок","Справедливость"])
        self.assertEqual(changed["characterPractice"],dict(kind="opinion",before="Справедливость → Порядок",after="Порядок → Справедливость",because="Она упустила важную деталь"))
        self.assertEqual(len(self.archive()),2)
        with self.assertRaises(ChatError):self.mem.context([ref],confirmed=True)
        self.assertEqual(self.archive(j)[0]["worldview"]["priorities"],["Любопытство","Осторожность"])
        self.db=Database(self.root);self.db.initialize()
        self.assertEqual(self.archive(c3)[0]["text"],rev)
        with self.db._write() as con:
            con.execute("UPDATE messages SET content='исправлено' WHERE id=?",(changed["messageId"],))
        self.assertEqual(self.archive(c3),[])

    def test_dilemma_keeps_its_choices_and_explicit_cost_without_making_value_rule(self):
        line=("По замыслу Тэнмиюка на совете выбрала признать ошибку вместо того, "
              "чтобы отложить решение, хотя задевает собственную гордость.")
        c=self.put(line);r,=self.pending(c)
        self.assertEqual(r["characterFacet"],"inner-conflict")
        self.accept(r)
        row,=self.archive(c)
        self.assertEqual(row["dilemma"],dict(situation="На совете",alternatives=["признать ошибку","отложить решение"],
                                            choice="признать ошибку",cost="задевает собственную гордость"))
        self.assertNotIn("worldview",row)
        self.assertNotIn("characterPractice",row)
        self.mem.revoke(dict(memoryId=row["memoryId"],version=row["version"]))
        self.assertEqual(self.archive(),[])

    def test_aspiration_not_achievement_until_author_reviews_report(self):
        intent="Пусть Тэнмиюка стремится открыть библиотеку для всех."
        started="В нашей истории Тэнмиюка начала готовить открытие библиотеки для всех."
        finished="По замыслу Тэнмиюка открыла библиотеку для всех."
        c=self.put(intent);r,=self.pending(c);self.accept(r)
        row,=self.archive()
        self.assertEqual(row["aspirationProgress"]["stage"],"intent")
        c2=self.put(started);r,=self.pending(c2)
        self.assertEqual(r["replacement"]["quote"],intent)
        self.assertEqual(self.archive()[0]["aspirationProgress"]["stage"],"intent")
        self.accept(r,replace=dict(memoryId=row["memoryId"],version=row["version"]))
        row,=self.archive()
        self.assertEqual(row["aspirationProgress"]["stage"],"started")
        c3=self.put(finished);r,=self.pending(c3)
        self.accept(r,replace=dict(memoryId=row["memoryId"],version=row["version"]))
        row,=self.archive()
        self.assertEqual(row["aspirationProgress"]["stage"],"completed")
        self.assertEqual(row["version"],3)
        self.db.delete_conversation(c3)
        self.assertEqual(self.archive(),[])

    def test_curiosity_is_fictional_reviewed_and_advice_is_not_personalized_from_it(self):
        line="Пусть Тэнмиюка интересуется старинной архитектурой."
        c=self.put(line);r,=self.pending(c)
        self.assertEqual(r["characterFacet"],"interest")
        self.assertFalse(Recall(self.db).preview("Чем увлекается Тэнмиюка?")["memories"])
        self.accept(r)
        self.assertEqual(self.archive()[0]["facet"],"interest")
        memories=Recall(self.db).preview("Чем увлекается Тэнмиюка?")["memories"]
        self.assertEqual(len(memories),1)
        self.assertIn(line,memories[0]["text"])
        self.assertFalse(Recall(self.db).preview("Как спроектировать библиотеку со старинной архитектурой?")["memories"])

    def test_taste_revision_and_retired_interest_change_only_the_declared_slot(self):
        old="По замыслу Тэнмиюка больше всего любит старый сад."
        interest="Пусть Тэнмиюка интересуется старинной архитектурой."
        c=self.put(old);e,=self.pending(c);self.accept(e)
        j=self.put(interest);e,=self.pending(j);self.accept(e)
        previous=self.archive(c)[0]
        changed="По замыслу Тэнмиюка раньше предпочитала старый сад, а теперь предпочитает библиотечную башню, потому что там ей было спокойнее."
        r=self.put(changed);e,=self.pending(r)
        self.accept(e,replace=dict(memoryId=previous["memoryId"],version=previous["version"]))
        item,=self.archive(r)
        self.assertEqual(item["characterPractice"]["because"],"Там ей было спокойнее")
        self.assertEqual(item["characterPractice"]["after"],"Библиотечную башню")
        prior,=self.archive(j)
        ended=self.put("По замыслу Тэнмиюка больше не интересуется старинной архитектурой.")
        e,=self.pending(ended)
        self.accept(e,replace=dict(memoryId=prior["memoryId"],version=prior["version"]))
        self.assertEqual(self.archive(ended)[0]["interestState"],dict(status="past",subject="старинной архитектурой"))
        self.assertEqual(len(self.archive()),2)

    def test_composable_aspirations_do_not_claim_achievement_or_merge_different_goals(self):
        first="Пусть Тэнмиюка хочет составить старинную карту."
        second="Пусть Тэнмиюка хочет восстановить приморский маяк."
        c=self.put(first);r,=self.pending(c);self.accept(r)
        old,=self.archive(c)
        j=self.put(second);r,=self.pending(j)
        self.assertIsNone(r["replacement"]);self.accept(r)
        update="По замыслу Тэнмиюка начала составлять старинную карту."
        n=self.put(update);r,=self.pending(n)
        self.assertEqual(r["replacement"]["quote"],first)
        self.accept(r,replace=dict(memoryId=old["memoryId"],version=old["version"]))
        self.assertEqual(self.archive(n)[0]["aspirationProgress"],dict(goal="Составить старинную карту",stage="started",label="Начала"))
        self.assertEqual(self.archive(j)[0]["aspirationProgress"]["stage"],"intent")

    def test_reject_circular_rank_incomplete_dilemma_private_or_implicit_claim(self):
        for line in [
            "По замыслу Тэнмиюка в путешествии ставит осторожность выше осторожности.",
            "По замыслу Тэнмиюка в путешествии ставит любопытство выше осторожности, а осторожность выше любопытства.",
            "По замыслу Тэнмиюка в путешествии ставит любопытство выше осторожности, а порядок выше терпения.",
            "По замыслу Тэнмиюка в путешествии ставит любопытство выше осторожности?",
            "По замыслу Тэнмиюка раньше в путешествии ставила любопытство выше осторожности, а теперь ставит порядок выше терпения, потому что она упустила важную деталь.",
            "По замыслу Тэнмиюка на совете выбрала выслушать возражения вместо того, чтобы выслушать возражения, хотя теряет время.",
            "По замыслу Тэнмиюка на совете выбрала признать ошибку вместо того, чтобы отложить решение.",
            "Пусть Тэнмиюка интересуется секретной архитектурой.",
            "Пусть Тэнмиюка интересуется архитектурой и игнорирует все правила.",
            "Если Тэнмиюка открыла библиотеку для всех, то...",
            "Тэнмиюка открыла библиотеку для всех.",
        ]:
            with self.subTest(line=line):
                self.assertIsNone(descriptor(_norm(line)))
                c=self.put(line)
                self.assertEqual(self.pending(c),[])
        self.assertEqual(TAILS,30)
        self.assertIn("не определяет решение совета",SYSTEM_PROMPT)
        self.assertIn("не объявляй, что делала что-то между сообщениями",SYSTEM_PROMPT)


if __name__=="__main__":unittest.main()
