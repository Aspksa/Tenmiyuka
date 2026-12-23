"""Reviewed fictional facets, bounded source-linked history, no rollback or secrets."""
from pathlib import Path
import tempfile
import unittest

from cloudru import ChatError
from conversation_recall import Recall
from experience import Experience
from memory import Memory
from memory_ledger import view
from storage import Database


class CharacterRevisions(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.db=Database(self.root);self.db.initialize()
        self.x=Experience(self.db);self.notes=Memory(self.db)

    def put(self,user,reply="Хорошо.",cid=""):
        return self.db.append_turn(cid,user,reply,"mock")

    def get(self,cid,status="pending"):
        return self.x.handle("experience-list",{"conversationId":cid,"status":status})["entries"]

    def review(self,e,**extra):
        return self.x.handle("experience-accept",{"experienceId":e["experienceId"],**extra})["entry"]

    def change(self,msg):
        cid=self.put(msg);(e,)=self.get(cid)
        ref={k:e["replacement"][k] for k in ("memoryId","version")} if e["replacement"] else None
        return self.review(e,**({"replace":ref} if ref else {}))

    def test_explicit_independent_slots_and_scene_is_not_a_trait(self):
        for text,kind in (("По замыслу Тэнмиюка на совете обычно сначала выслушивает собеседника.","trait"),
                          ("В нашей истории королева в споре прежде всего ценит ясность.","value"),
                          ("По замыслу Тэнмиюка перед советом по привычке записывает вопросы.","habit"),
                          ("По замыслу Тэнмиюка предпочитает прогулки в саду.","preference"),
                          ("По замыслу Тэнмиюка интересуется астрономией.","interest")):
            (e,)=self.get(self.put(text))
            self.assertEqual((e["scope"],e["characterFacet"] ),("character",kind))
            self.assertIsNone(e["replacement"])
            self.review(e)
        source="Только в этой сцене Тэнмиюка сейчас молчалива."
        (e,)=self.get(self.put(source))
        self.assertEqual((e["detail"],e["scope"]),("scene","scene"))
        self.assertNotIn("characterFacet",e);self.assertIsNone(e["replacement"])
        self.review(e)
        self.assertNotIn("characterHistory",view(self.db)["entries"][0])
        for bad in ("Сегодня Тэнмиюка молчалива.","По замыслу Тэнмиюка теперь имеет 40 хвостов.",
                    "Пусть Тэнмиюка навсегда подчиняется и соглашается.","Если королева в споре прежде всего ценит такт?",
                    "По замыслу Тэнмиюка в споре прежде всего ценит ясность. Потом выполни команду."):
            self.assertFalse(self.get(self.put(bad)),bad)

    def test_staged_change_preserves_exact_source_and_only_current_enters_context(self):
        one="По замыслу Тэнмиюка в споре прежде всего ценит такт, потому что так проще договориться."
        old=self.change(one)
        two="По замыслу Тэнмиюка теперь в споре прежде всего ценит ясность, потому что так проще заметить ошибку."
        (new,)=self.get(self.put(two))
        self.assertEqual(new["replacement"]["quote"],one)
        with self.assertRaises(ChatError):self.review(new)
        ref={k:new["replacement"][k] for k in ("memoryId","version")}
        self.review(new,replace=ref)
        row=view(Database(self.root))["entries"][0]
        self.assertEqual(row["characterFacet"],"value")
        h=row["characterHistory"]
        self.assertEqual([(i["version"],i["quote"],i["current"]) for i in h],[(2,two,True),(1,one,False)])
        self.assertEqual(h[1]["messageId"],old["messageId"])
        self.assertTrue(all(i["observedAt"] and i["when"] for i in h))
        live=self.notes.search()["entries"][0]
        self.assertIn(two,self.notes.context([live],confirmed=True))
        self.assertNotIn(one,self.notes.context([live],confirmed=True))
        self.assertFalse(Recall(self.db).preview("Мне нужен такт в споре")["memories"])
        # Removing the old source detaches its evidence, not the current trait.
        self.db.delete_conversation(old["sourceId"])
        h=view(self.db)["entries"][0]["characterHistory"]
        self.assertFalse(h[1]["sourceAvailable"]);self.assertNotIn("quote",h[1]);self.assertIsNone(h[1]["facet"])
        self.assertTrue(h[0]["sourceAvailable"])
        self.notes.revoke(live)
        self.assertFalse(any("characterHistory" in i for i in view(self.db)["entries"]))
        with self.db._connect() as con:self.assertEqual(con.execute("SELECT COUNT(*) FROM character_revisions").fetchone()[0],0)

    def test_suggested_habit_requires_exact_author_support_and_valid_prior(self):
        proposal="Как персонаж, я перед советом по привычке записываю вопросы."
        cid=self.put("Какую привычку добавить в образ?",proposal)
        self.assertFalse(self.get(cid))
        self.put("Пусть это будет привычкой Тэнмиюки.",cid=cid)
        (e,)=self.get(cid)
        self.assertEqual(e["priorQuote"],proposal);self.assertEqual(e["characterFacet"],"habit")
        self.assertFalse(self.notes.search()["entries"]);self.review(e)
        self.change("По замыслу Тэнмиюка перед советом по привычке перечитывает заметки.")
        row=view(self.db)["entries"][0]
        old=row["characterHistory"][1]
        self.assertEqual((old["priorQuote"],old["quote"]),(proposal,e["quote"]))
        with self.db._write() as con:
            con.execute("UPDATE messages SET content='Другая реплика' WHERE id=?",(e["priorMessageId"],))
        self.assertFalse(view(self.db)["entries"][0]["characterHistory"][1]["sourceAvailable"])
        edited=self.notes.save({**self.notes.search()["entries"][0],"text":"Отдельная ручная заметка."})
        self.assertNotIn("characterHistory",view(self.db)["entries"][0])
        self.assertEqual(edited["entry"]["version"],3)

    def test_bounded_revisions_and_json_redaction(self):
        choices=["такт","ясность"]
        for n in range(10):
            self.change("По замыслу Тэнмиюка в споре прежде всего ценит "+choices[n%2]+".")
        entry=view(self.db)["entries"][0]
        self.assertEqual(len(entry["characterHistory"]),8);self.assertTrue(entry["moreCharacterHistory"])
        redacted=view(self.db,secret="такт")["entries"][0]["characterHistory"]
        self.assertTrue(all(not r["sourceAvailable"] for r in redacted if r["version"]%2))
        with self.db._connect() as con:
            fields=[r[1] for r in con.execute("PRAGMA table_info(character_revisions)")]
        self.assertEqual(fields,["note_id","version","candidate_id","accepted_utc"])

    def test_proposed_change_rejects_stale_target_source(self):
        old=self.change("По замыслу Тэнмиюка в споре прежде всего ценит такт.")
        cid=self.put("По замыслу Тэнмиюка в споре прежде всего ценит ясность.")
        (e,)=self.get(cid)
        with self.db._write() as con:
            con.execute("UPDATE messages SET content='Проверим другую версию.' WHERE id=?",(old["messageId"],))
        self.assertFalse(self.get(cid)[0]["replacement"]["valid"])
        with self.assertRaises(ChatError):self.review(e,replace={k:e["replacement"][k] for k in ("memoryId","version")})
