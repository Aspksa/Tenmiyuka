"""A reported result is a scoped lead, not proof of cause or global permission."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cloudru import ChatError
from conversation_recall import Recall
from local_retrieval import model_history, situation_key
from memory import Memory
from storage import Database


class SituationSelection(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.db=Database(Path(tmp.name));self.db.initialize()
        self.notes=Memory(self.db);self.lookup=Recall(self.db)
        self.ref=self.create("Начни с одного проверяемого действия.")
        self.topic="Не запускается проект Atlas."
        self.again="Снова не стартует программа Atlas?"

    def create(self,text):
        r=self.notes.save(dict(kind="lesson",text=text))["entry"]
        return {k:r[k] for k in ("memoryId","version")}

    def trial(self,feedback="Это помогло.",model="cloud/A",refs=None,prompt=None):
        cid=self.db.append_turn("",prompt or self.topic,"Открой журнал.",model,
                              lesson_refs=[self.ref] if refs is None else refs)
        if feedback:self.db.append_turn(cid,feedback,"Поняла.",model)
        return cid

    def get(self,query=None,model="cloud/A",secret=None):
        got=self.lookup.preview(query or self.again,model=model,secret=secret)
        self.assertFalse(got["turns"])
        return got["memories"]

    def test_selects_current_note_not_old_history_and_needs_exact_consent(self):
        self.trial()
        got=self.get()
        self.assertEqual([(r["memoryId"],r["matchType"]) for r in got],[(self.ref["memoryId"],"reported_result")])
        self.assertEqual(got[0]["text"],"Начни с одного проверяемого действия.")
        self.assertNotIn("Открой журнал.",str(got));self.assertNotIn(self.topic,str(got))
        with self.assertRaises(ChatError):self.notes.context([self.ref],confirmed=False)
        self.assertIn(got[0]["text"],self.notes.context([self.ref],confirmed=True))
        self.assertFalse(self.get(model="cloud/B"));self.assertFalse(self.get(model=None))
        self.assertFalse(self.get(model="cloud/a"));self.assertFalse(self.get(model={"id":"cloud/A"}))
        for query in ("Не запускается проект Beta.","Запускается проект Atlas.",
                      "Что в сцене с проектом Atlas?","Как проверить лог приложения Atlas?",
                      "Не запускается проект Atlas или Beta?","Если не запускается проект Atlas?",
                      "Как настроение?","Что делать?"):
            self.assertFalse(self.get(query),query)
        self.assertFalse(self.get(secret="журнал"))

    def test_no_claim_from_approval_multi_selection_or_later_reported_failure(self):
        self.trial(feedback="Мне понравился ответ.");self.assertFalse(self.get())
        self.trial(refs=[self.ref,self.create("Другое правило.")]);self.assertFalse(self.get())
        self.trial(model="cloud/B");self.assertFalse(self.get());self.assertEqual(len(self.get(model="cloud/B")),1)
        self.trial();self.assertEqual(len(self.get()),1)
        self.trial(feedback="Не помогло.");self.assertFalse(self.get())
        self.assertEqual(len(self.get(model="cloud/B")),1)

    def test_edited_or_revoked_source_removes_selection(self):
        cid=self.trial()
        with self.db._write() as c:
            c.execute("UPDATE messages SET content='Я не об этом говорил.' WHERE id=(SELECT max(id) FROM messages WHERE role='user' AND conversation_id=?)",(cid,))
        self.assertFalse(self.get())
        cid=self.trial();self.db.delete_conversation(cid);self.assertFalse(self.get())
        self.trial();self.notes.save(dict(kind="lesson",text="Совсем другой урок.",**self.ref));self.assertFalse(self.get())
        new={**self.ref,"version":2}
        self.trial(refs=[new]);self.assertEqual(self.get()[0]["version"],2)
        self.notes.revoke(new);self.assertFalse(self.get())

    def test_reviewed_direct_result_is_preserved_and_lexical_cannot_bypass_failure(self):
        from experience import Experience
        q="перезапустить приложение"
        cid=self.db.append_turn("","Что сделать с приложением?","Сначала перезапусти приложение.","cloud/A")
        self.db.append_turn(cid,"Перезапустил приложение, заработало.","Хорошо.","cloud/B")
        x=Experience(self.db)
        proposal=x.handle("experience-list",{"conversationId":cid})["entries"][0]
        self.assertFalse(self.get(q))
        picked=x.handle("experience-accept",{"experienceId":proposal["experienceId"]})["entry"]
        ref={"memoryId":picked["memoryId"],"version":1}
        for target in ("cloud/A",None):
            row=self.get(q,target)[0]
            self.assertEqual(row["memoryId"],ref["memoryId"])
            self.assertNotEqual(row.get("matchType"),"reported_result")
        self.assertFalse(self.get(q,"cloud/B"))
        # Later single-note feedback overrides lexical matching. A new success
        # can still be considered via the situation-scoped pathway.
        self.trial(feedback="Это не помогло.",refs=[ref],prompt=q)
        self.assertFalse(self.get(q));self.assertFalse(self.get(q,None))
        self.trial(refs=[ref],prompt=q)
        self.assertEqual(self.get(q)[0]["matchType"],"reported_result")
        self.notes.revoke(ref)
        self.assertFalse(self.get(q))

    def test_explicit_search_differs_from_success_and_changes_no_consent(self):
        ref=self.create("Проверить настройки Сатурна.")
        self.assertFalse(self.get("Проверить настройки Сатурна."))
        got=self.get("Найди в памяти про настройки Сатурна.")
        self.assertIn(ref["memoryId"],[r["memoryId"] for r in got])
        self.assertTrue(all(r.get("matchType")!="reported_result" for r in got))

    def test_model_suffix_cannot_jump_an_intervening_unknown_or_mixed_model(self):
        def pair(model,name):
            return [dict(role=role,model=model,content=name+role) for role in ("user","assistant")]
        a=pair("cloud/A","early");b=pair("cloud/B","middle");c=pair("cloud/A","latest")
        self.assertEqual(model_history(a+b+c,"cloud/A"),c)
        self.assertEqual(model_history(a+b+c,"cloud/B"),[])
        self.assertEqual(model_history(a+b,"cloud/B"),b)
        self.assertEqual(model_history(a+c,"cloud/A"),a+c)
        for bad in ([a[0],b[1]], [a[0],a[0]], [{}], pair(None,"old"),[a[0],dict(role="assistant",content="",model="cloud/A")]):
            self.assertEqual(model_history(a+bad+c,"cloud/A"),c)
        self.assertFalse(model_history(a,None))
        self.assertIsNone(situation_key("Если можно проверить программу?"))
