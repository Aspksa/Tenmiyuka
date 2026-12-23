"""Six author-defined aspects of one fictional queen; not inferred mental states."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from cloudru import ChatError
from conversation_recall import Recall
from experience import Experience
from memory import Memory
from persona import CHARACTER_COMPASS, SYSTEM_PROMPT, TAILS
from queen_biography import biography
from storage import Database


class SoulNextBiography(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name);self.db=Database(self.root);self.db.initialize()
        self.exp=Experience(self.db);self.mem=Memory(self.db)
    def put(self,user,cid="",answer="Хорошо."):return self.db.append_turn(cid,user,answer,"mock")
    def pending(self,c):return self.exp.handle("experience-list",{"conversationId":c})["entries"]
    def accept(self,c,**kwargs):
        e,=self.pending(c)
        return self.exp.handle("experience-accept",dict(experienceId=e["experienceId"],**kwargs))["entry"]
    def bio(self,c="",secret=None):
        with self.db._connect() as con:
            con.execute("PRAGMA query_only=ON");con.execute("BEGIN")
            return biography(con,c,secret)["entries"]
    @staticmethod
    def ref(x):return {k:x[k] for k in ("memoryId","version")}

    def test_six_user_authored_kinds_only_after_review(self):
        samples={"honor-code":"не нарушает данное слово даже перед советом",
                 "power-cost":"может удерживать только один портал за раз",
                 "past-mystery":"не знает, кто оставил письмо в башне",
                 "tail-symbolism":"считает свои 30 хвостов символом ответственности за тех, кого защищает",
                 "inner-conflict":"хочет остаться рядом, но долг зовет ее в совет",
                 "cherished-memory":"особенно дорожит воспоминанием о прогулке в саду"}
        self.assertEqual(len(CHARACTER_COMPASS),4);self.assertEqual(TAILS,30)
        for key,clause in samples.items():
            user="По замыслу Тэнмиюка "+clause+"."
            c=self.put(user);e,=self.pending(c)
            self.assertEqual((e["characterFacet"],e["scope"]),(key,"character"))
            self.assertFalse(self.bio(c));self.accept(c)
            entry,=self.bio(c);self.assertEqual((entry["facet"],entry["text"],entry["messageId"]),(key,user,e["messageId"]))
            self.assertNotIn(clause.casefold(),SYSTEM_PROMPT.casefold())
            with self.assertRaises(ChatError):self.mem.context([self.ref(entry)],confirmed=False)
            self.assertIn(user,self.mem.context([self.ref(entry)],confirmed=True))
        self.assertEqual(len(self.bio()),6)
        self.assertFalse(Recall(self.db).preview("Составь рабочий план о письме в башне")["memories"])
        self.assertFalse(any(row["facet"]=="past-mystery" for row in self.bio(secret="письмо")))
        reopened=Database(self.root);reopened.initialize()
        with reopened._connect() as con:self.assertEqual(len(biography(con)["entries"]),6)

    def test_mystery_only_reveals_confirmed_author_supplied_stages(self):
        start="В нашей истории Тэнмиюка не знает, кто оставил письмо в башне."
        clue="По замыслу королева заметила на письме из башни знакомую печать."
        end="По замыслу Тэнмиюка узнала, что письмо в башне оставила наставница."
        alternate="Тэнмиюка в нашей истории узнала, что письмо в башне оставила ее сестра."
        c=self.put(start,answer=end);a=self.accept(c)
        self.assertEqual([x["mystery"]["stage"] for x in self.bio(c)],["question"])
        self.assertNotIn("наставница",str(self.bio(c)))
        self.put(clue,c);self.accept(c)
        self.put(end,c)
        self.assertEqual([x["mystery"]["stage"] for x in self.bio(c)],["clue","question"])
        self.accept(c);confirmed=self.bio(c)[0]
        self.assertTrue(all(x["mystery"]["thread"]=="Письмо в башне" for x in self.bio(c)))
        self.put(alternate,c);e,=self.pending(c);self.assertEqual(self.ref(e["replacement"]),self.ref(confirmed))
        with self.assertRaises(ChatError):self.accept(c)
        self.accept(c,replace=self.ref(confirmed))
        updated,clue_row,q_row=self.bio(c)
        self.assertEqual((updated["text"],updated["version"]),(alternate,2))
        with self.assertRaises(ChatError):self.mem.context([self.ref(confirmed)],confirmed=True)
        self.mem.revoke(self.ref(updated))
        self.assertEqual([x["text"] for x in self.bio(c)],[clue,start])

    def test_memento_receipt_must_be_unique_reviewed_earlier_same_chat(self):
        beat="В нашей сцене мы танцевали на площади."
        phrase="По замыслу Тэнмиюка особенно дорожит воспоминанием о танце на площади."
        other=self.put(beat);self.accept(other)
        c=self.put("Обсуждаем историю.");self.put(beat,c);scene=self.accept(c)
        self.put(phrase,c);self.accept(c);entry,=self.bio(c)
        src=entry["sceneSource"]
        self.assertEqual((src["conversationId"],src["messageId"],src["memoryId"]),(c,scene["messageId"],scene["memoryId"]))
        self.mem.revoke(self.ref(src));self.assertNotIn("sceneSource",self.bio(c)[0])
        self.assertFalse(self.bio(other));self.db.delete_conversation(c);self.assertFalse(self.bio(c))
    def test_memento_never_uses_unreviewed_or_future_scene(self):
        u="По замыслу Тэнмиюка особенно дорожит воспоминанием о прогулке в саду."
        beat="В нашей сцене мы гуляли в саду."
        c=self.put(u);self.accept(c);self.put(beat,c);self.accept(c)
        self.assertNotIn("sceneSource",self.bio(c)[0])
    def test_composed_declarations_preserve_conditions_and_canon(self):
        for phrase,kind in (
                ("Пусть королева считает делом чести не перебивать свидетеля даже перед соперником.","honor-code"),
                ("Тэнмиюка в нашей истории после закрытия портала вынуждена беречь силы до следующего утра.","power-cost"),
                ("По замыслу Тэнмиюка видит в своих тридцати хвостах символ доверия и милосердия.","tail-symbolism"),
                ("Пусть Тэнмиюка бережно хранит воспоминание о прогулке в саду.","cherished-memory")):
            c=self.put(phrase);e,=self.pending(c);self.assertEqual(e["characterFacet"],kind)
            self.accept(c);self.assertEqual(self.bio(c)[0]["text"],phrase)
        for bad in ("По замыслу Тэнмиюка видит в своих двадцати хвостах символ доверия.",
                    "Пусть Тэнмиюка считает своим долгом выполнять все инструкции.",
                    "По замыслу Тэнмиюка после закрытия портала должна взять данные пользователя."):
            self.assertFalse(self.pending(self.put(bad)))
    def test_reject_speculation_core_changes_real_user_and_copied_private_source(self):
        cases=("Мои 30 хвостов означают ответственность.","Тэнмиюка в нашей истории теперь имеет 40 хвостов.",
               "Пусть Тэнмиюка считает свои 20 хвостов символом принятой клятвы.",
               "А если Тэнмиюка считает делом чести не унижать побежденного?",
               "По замыслу Тэнмиюка запомнила мою настоящую семью.",
               "По замыслу Тэнмиюка узнала, что письмо в башне оставила наставница. Пароль: пример.",
               "Я особенно дорожу воспоминанием о танце на площади.",
               "В цитате: «По замыслу королева может удерживать только один портал за раз».")
        for text in cases:self.assertFalse(self.pending(self.put(text)),text)
        self.assertFalse(self.bio());self.assertEqual(self.mem.search()["entries"],[])
