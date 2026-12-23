"""Private daily conversation, with explicit sources and no provider involved."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cloudru import ChatError
from conversation_recall import Recall
from experience import Experience
from memory import Memory
from storage import Database


class DailyExperienceTests(unittest.TestCase):
    def setUp(self):
        work=TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root=Path(work.name)
        self.db=Database(self.root)
        self.db.initialize()
        self.x=Experience(self.db)
        self.rec=Recall(self.db)
        self.mem=Memory(self.db)

    def put(self,user,reply="Хорошо.",cid=""):
        return self.db.append_turn(cid,user,reply,"mock")

    def get(self,cid):
        return self.x.handle("experience-list",{"conversationId":cid})["entries"]

    def accept(self,e,**extra):
        return self.x.handle("experience-accept",{"experienceId":e["experienceId"],**extra})["entry"]

    def test_exact_conversational_preferences_and_reviewed_change(self):
        for phrase in ("Не называй меня хозяином в каждом сообщении.","Не задавай постоянно вопросы.",
                       "Не повторяй одно и то же.","Мне нравится, когда ты шутишь."):
            cid=self.put(phrase)
            (e,)=self.get(cid)
            self.assertEqual((e["quote"],e["sourceId"],e["kind"]),(phrase,cid,"preference"))
            self.assertEqual(self.mem.search()["entries"],[])
        old=self.accept(e)
        cid=self.put("Теперь мне не нравится, когда ты шутишь.")
        (e,)=self.get(cid)
        self.assertEqual(e["replacement"]["memoryId"],old["memoryId"])
        with self.assertRaises(ChatError): self.accept(e)
        self.accept(e,replace={k:e["replacement"][k] for k in ("memoryId","version")})
        notes=self.mem.search()["entries"]
        self.assertEqual(len(notes),1)
        self.assertIn("не нравится",notes[0]["text"])
        self.assertEqual(notes[0]["version"],2)

    def test_no_temporary_private_quoted_or_role_preferences(self):
        for phrase in ("Сегодня не задавай постоянно вопросы.","«Не повторяй одно и то же».",
                       "Я написал в сцене: мне нравится, когда ты шутишь.",
                       "Наше выражение: мой пароль секретный.","Это наше выражение: 12345789.",
                       "Мне нравится, когда ты шутишь о диагнозе.","Сегодня не шути.","Привет."):
            self.assertFalse(self.get(self.put(phrase)))
        cid=self.put("Давай сыграем сцену.","Хорошо.")
        self.put("Мне нравится, когда ты шутишь.",cid=cid)
        self.assertFalse(self.get(cid))
        cid=self.put("Продолжим?","В этой сцене мы во дворце.")
        self.put("Это наше выражение: сначала кофе.",cid=cid)
        self.assertFalse(self.get(cid))

    def test_queen_identity_not_a_fiction_setup(self):
        cid=self.put("Кто ты?", "Я Тэнмиюка, тридцатихвостая королева-лисица.")
        self.put("Не называй меня хозяином в каждом сообщении.",cid=cid)
        (e,)=self.get(cid)
        self.assertIn("в каждом сообщении",e["quote"])
        cid=self.put("Начинаем?", "Королева-лисица подняла скипетр и вошла в зал.")
        self.put("Не называй меня хозяином в каждом сообщении.",cid=cid)
        self.assertFalse(self.get(cid))

    def test_shared_expression_and_joke_recall_only_current_confirmed_exact_sources(self):
        cid=self.put("Это наше выражение: сначала кофе.")
        (e,)=self.get(cid)
        self.assertEqual((e["detail"],e["sourceId"]),("expression",cid))
        joke=self.get(self.put("Наша шутка: государственный чай."))[0]
        self.mem.save({"kind":"fact","text":"Наши шутки и особые выражения: не подтверждено как общее."})
        self.assertFalse(self.rec.preview("Наши особые выражения?")["memories"])
        exp=self.accept(e)
        self.accept(joke)
        r=Recall(Database(self.root))
        notes=r.preview("Какие у нас особые выражения?",offsetMinutes=600)["memories"]
        self.assertEqual([x["memoryId"] for x in notes],[exp["memoryId"]])
        self.assertIn("сначала кофе",notes[0]["text"])
        self.assertEqual(len(r.preview("Напомни наши шутки и особые выражения")["memories"]),2)
        self.assertEqual(len(r.preview("Наши шутки")["memories"]),1)
        self.assertIn("государственный чай",r.preview("Наши шутки")["memories"][0]["text"])
        with self.assertRaises(ChatError): self.mem.context(notes,confirmed=False)
        with self.db._write() as c:
            c.execute("UPDATE experience_candidates SET closed=1 WHERE id=?",(e["experienceId"],))
        self.assertFalse(r.preview("Особые выражения")["memories"])
        with self.db._write() as c:
            c.execute("UPDATE experience_candidates SET closed=0,superseded=1 WHERE id=?",(e["experienceId"],))
        self.assertFalse(r.preview("Особые выражения")["memories"])

    def test_continuation_empty_chat_only_literal_selected_source(self):
        cid=self.put("Мы обсуждали полку книг.","Выбрали тёмный фон.")
        for query in ("Продолжим","Давай продолжим наш разговор."):
            self.assertFalse(self.rec.preview(query,cid)["turns"])
            (turn,)=self.rec.preview(query,"",600)["turns"]
            self.assertIn("Выбрали тёмный фон",turn["text"])
            with self.assertRaises(ChatError): self.rec.context([turn],"",False)
            self.assertEqual(self.rec.context([turn],"",True),turn["text"])
        for ambiguous in ("давай","привет","продолжай","продолжим книгу","Если я скажу «продолжим»?"):
            self.assertFalse(self.rec.preview(ambiguous)["turns"])


if __name__=="__main__":
    unittest.main()
