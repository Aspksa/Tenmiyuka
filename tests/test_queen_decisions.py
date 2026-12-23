"""Real SQLite proposals for author-narrated choices; no model, no network."""
from pathlib import Path
import tempfile
import unittest

from cloudru import ChatError
from conversation_recall import Recall
from experience import Experience
from memory import Memory
from memory_ledger import view
from storage import Database


CHOICE="В нашей сцене королева решила действовать без плана, потому что она не хотела торопиться."
AFTER="В этой сцене после её решения действовать без плана они пропустили деталь; поэтому она решила пересмотреть свой подход."
SHIFT="По замыслу Тэнмиюка теперь предпочитает чёткий план, потому что в прошлой сцене они пропустили деталь."
ASK="Какие решения принимала королева в наших сценах?"
RESULT="Чем обернулись решения королевы в нашей истории?"


class QueenDecisions(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.db=Database(self.root);self.db.initialize()
        self.x=Experience(self.db);self.mem=Memory(self.db)

    def put(self,user,cid="",answer="Хорошо."):
        return self.db.append_turn(cid,user,answer,"mock")

    def get(self,cid):
        return self.x.handle("experience-list",{"conversationId":cid})["entries"]

    def latest(self,cid):
        entries=self.get(cid)
        self.assertTrue(entries)
        return entries[0]

    def review(self,e,**extra):
        return self.x.handle("experience-accept",{"experienceId":e["experienceId"],**extra})["entry"]

    def recalled(self,q):
        r=Recall(self.db).preview(q)
        self.assertFalse(r["turns"]);return r["memories"]

    def test_choice_is_not_a_trait_or_a_real_world_event(self):
        cid=self.put(CHOICE,answer="Она была в восторге, и её план помог.")
        (e,)=self.get(cid)
        self.assertEqual((e["kind"],e["scope"],e["detail"]),("event","scene","scene-decision"))
        self.assertEqual(e["decision"],dict(choice="действовать без плана",reason="она не хотела торопиться",outcome=None,revision=None))
        self.assertFalse(self.recalled(ASK));self.review(e)
        row=view(Database(self.root))["entries"][0]
        self.assertEqual((row["evidence"],row["category"],row["decisionKind"]),("confirmed_fiction","event","scene-decision"))
        self.assertFalse(self.recalled(RESULT))
        self.assertEqual([x["text"] for x in self.recalled(ASK)],[e["text"]])
        for q in ("Нужен план для совета.","Каковы наши отношения?","Почему я решил действовать без плана?",
                  "В нашей сцене проверь карту.","Чем закончился рабочий совет?"):
            self.assertFalse(self.recalled(q),q)
        self.assertFalse(any("characterHistory" in x for x in view(self.db)["entries"]))

    def test_single_author_report_never_invents_missing_fields(self):
        msg="В нашей сцене Тэнмиюка решила проверить карту. В итоге путники нашли дорогу."
        e=self.review(self.latest(self.put(msg)))
        self.assertIsNone(e["decision"]["reason"]);self.assertIsNone(e["decision"]["revision"])
        self.assertEqual(e["decision"]["outcome"],"путники нашли дорогу")
        self.assertEqual(self.recalled(RESULT)[0]["memoryId"],e["memoryId"])
        for bad in ("В нашей сцене королева могла бы проверить карту.",
                    "Если бы королева в нашей сцене решила отложить голосование.",
                    "В нашей сцене королева решила проверить карту?",
                    "В нашей сцене королева решила изменить число хвостов на 40.",
                    "В нашей сцене королева решила подчиняться хозяину всегда.",
                    "Я решил проверить карту.","В нашей сцене королева решила проверить карту. Она любит меня."):
            self.assertFalse(self.get(self.put(bad)),bad)

    def test_result_links_only_adjacent_named_choice_and_not_the_assistants_guess(self):
        self.assertFalse(self.get(self.put(AFTER)))
        cid=self.put(CHOICE);self.put("Поговорим о другом.",cid);self.put(AFTER,cid)
        self.assertEqual([e["detail"] for e in self.get(cid)],["scene-decision"])
        cid=self.put("Расскажи о сцене.",answer=CHOICE);self.put(AFTER,cid);self.assertFalse(self.get(cid))
        cid=self.put(CHOICE);self.put(AFTER.replace("действовать без плана","отложить голосование"),cid)
        self.assertEqual(len(self.get(cid)),1)
        cid=self.put(CHOICE);old=self.latest(cid);self.put(AFTER,cid)
        e=self.latest(cid);self.assertEqual((e["priorMessageId"],e["priorQuote"],e["detail"]),(old["messageId"],None,"scene-outcome"))
        self.assertEqual(e["decision"]["revision"],"она решила пересмотреть свой подход")
        self.review(e)
        # Outcome is a separate, independently reviewed report: never send the
        # first utterance's old reason automatically just because they link.
        only=self.recalled(RESULT)[0]
        self.assertIn(AFTER,self.mem.context([only],confirmed=True));self.assertNotIn("не хотела торопиться",only["text"])
        self.mem.revoke(only);self.assertFalse(self.recalled(RESULT))

    def test_preference_develops_only_after_explicit_grounded_authorship_and_cas(self):
        self.assertFalse(self.get(self.put(SHIFT)))
        one=self.review(self.latest(self.put("По замыслу Тэнмиюка предпочитает импровизацию.")))
        cid=self.put(CHOICE);self.put(AFTER,cid);effect=self.latest(cid);self.review(effect)
        self.put(SHIFT,cid);e=self.latest(cid)
        self.assertEqual((e["detail"],e["characterFacet"],e["replacement"]["memoryId"]),("character","preference",one["memoryId"]))
        self.assertEqual(e["priorMessageId"],effect["messageId"])
        self.assertEqual(e["replacement"]["version"],1)
        with self.assertRaises(ChatError):self.review(e)
        self.review(e,replace={"memoryId":one["memoryId"],"version":1})
        r=next(i for i in view(self.db)["entries"] if i.get("characterFacet")=="preference")
        self.assertEqual((r["version"],r["characterHistory"][0]["quote"]),(2,SHIFT))
        # Losing even the earliest linked author source invalidates the dependent
        # inferred linkage; the old preference is NOT silently restored.
        with self.db._write() as con:
            con.execute("UPDATE messages SET content='Другая сцена.' WHERE id=?",(effect["priorMessageId"],))
        self.assertFalse(any(i.get("characterFacet")=="preference" for i in view(self.db)["entries"]))
        self.assertFalse(self.recalled(RESULT))
        bad=self.put(CHOICE);self.put(AFTER,bad);self.put(SHIFT.replace("чёткий план","кофе"),bad)
        self.assertFalse(any(e["detail"]=="character" for e in self.get(bad)))

    def test_review_is_pinned_and_output_is_bounded(self):
        cid=self.put(CHOICE);self.put(AFTER,cid);e=self.latest(cid)
        with self.db._write() as con:
            con.execute("UPDATE messages SET content='В нашей сцене королева решила проверить карту.' WHERE id=?",(e["priorMessageId"],))
        self.assertFalse(self.latest(cid)["sourceValid"])
        with self.assertRaises(ChatError):self.review(e)
        for choice in ("проверить карту","выслушать обе стороны","отложить голосование","дать советнику слово","составить план"):
            literal=("сначала " if choice=="выслушать обе стороны" else "")+choice
            self.review(self.latest(self.put("В нашей сцене королева решила "+literal+".")))
        self.assertEqual(len(self.recalled(ASK)),3)
