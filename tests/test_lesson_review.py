"""Offline checks for source-qualified lesson receipts. No provider or personal content."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cloudru import ChatError
from experience import Experience
from lesson_review import trial_view
from memory import Memory
from storage import Database


class LessonTrials(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.db=Database(Path(tmp.name));self.db.initialize();self.mem=Memory(self.db)

    def put(self,cid,text,reply,refs=(),model="demo/a",**kwargs):
        return self.db.append_turn(cid,text,reply,model,lesson_refs=refs,**kwargs)

    def learn(self):
        cid=self.put("","Задавай один вопрос за раз.","Поняла.")
        x=Experience(self.db)
        proposal=x.handle("experience-list",{"conversationId":cid})["entries"][0]
        self.assertEqual(proposal["kind"],"preference")
        note=x.handle("experience-accept",{"experienceId":proposal["experienceId"]})["entry"]
        saved=self.mem.search()["entries"][0]
        self.assertEqual(saved["kind"],"fact")
        return cid,dict(memoryId=note["memoryId"],version=saved["version"]),proposal["messageId"]

    def add(self,text,kind="lesson"):
        r=self.mem.save(dict(kind=kind,text=text))["entry"]
        return dict(memoryId=r["memoryId"],version=r["version"])

    def rows(self,cid,**kw):
        return trial_view(self.db,cid,**kw)["entries"]

    def test_exact_confirmed_habit_with_source_and_versioned_undo(self):
        cid,ref,original=self.learn()
        self.put(cid,"О чём поговорим?","О книгах? О музыке?")  # not selected
        self.assertEqual(self.rows(cid),[])
        self.put(cid,"Обсудим музыку.","Тебе нравится джаз??? Или классика?",[ref])
        row=self.rows(cid)[0]
        self.assertEqual((row["sourceMessageId"],row["model"],row["formatCheck"],row["feedbackId"]),
                         (original,"demo/a","one_question_limit_exceeded",None))
        self.put(cid,"Мне не понравился ответ.","Поняла.",model="demo/b")
        row=self.rows("")[0]
        self.assertEqual((row["model"],row["rating"],row["outcome"]),("demo/a","dislike","unknown"))
        self.assertIsNotNone(row["feedbackId"])
        self.assertNotIn("джаз",str(row))
        self.assertTrue(self.mem.context([ref],confirmed=True))
        self.mem.revoke(ref)
        self.assertEqual(self.rows(cid),[])
        with self.assertRaises(ChatError):self.mem.context([ref],confirmed=True)

    def test_outcome_requires_real_single_action_not_praise_or_multiple_rules(self):
        one=self.add("Сначала короткий проверяемый шаг.")
        two=self.add("Оставь время на проверку.")
        cid=self.put("","Как проверить программу?","Открой журнал.",[one])
        self.put(cid,"Это помогло!","Отлично.")
        self.assertEqual(self.rows(cid)[0]["outcome"],"reported_success")
        self.assertEqual(self.rows(cid)[0]["rating"],"none")
        self.put(cid,"Что проверить?","Перезапусти приложение.",[one])
        self.put(cid,"Нет, это не сработало!","Ясно.")
        self.assertEqual(self.rows(cid)[0]["outcome"],"reported_failure")
        self.put(cid,"Что проверить?","Открой журнал и проверь программу.",[one])
        self.put(cid,"Сработало!","Ясно.")
        self.assertEqual(self.rows(cid)[0]["outcome"],"unknown")
        self.put(cid,"Что ещё проверить?","Открой журнал.",[one,two])
        self.put(cid,"Сработало!","Ясно.")
        self.assertTrue(all(not r["singleSelection"] and r["outcome"]=="unknown" for r in self.rows(cid)[:2]))
        self.put(cid,"Как тебе идея?","Мне нравится.",[one])
        self.put(cid,"Помогло.","Хорошо.")
        self.assertIsNone(self.rows(cid)[0]["feedbackId"])
        self.put(cid,"Как проверить?","Открой журнал и сбрось настройки.",[one])
        self.put(cid,"Спасибо.","Пожалуйста.")
        self.assertEqual(self.rows(cid)[0]["outcome"],"unknown")

    def test_evidence_edits_cannot_relabel_stale_versions_or_other_chats(self):
        cid,ref,mid=self.learn()
        other=self.put("","Обсудим книгу.","Кто герой?",[ref],"demo/b")
        self.put(cid,"Мне понравился ответ.","Хорошо.")
        row=self.rows(other)[0]
        self.assertEqual(row["rating"],"none");self.assertEqual(row["formatCheck"],"one_question_limit_met")
        self.put(other,"Мне понравился ответ.","Хорошо.")
        row=self.rows(other)[0]
        with self.db._write() as c:
            c.execute("UPDATE messages SET content='Я передумал.' WHERE id=?",(row["feedbackId"],))
        self.assertEqual(self.rows(other)[0]["rating"],"none")
        with self.db._write() as c:
            c.execute("UPDATE messages SET content='Больше не действует.' WHERE id=?",(mid,))
        self.assertEqual(self.rows(other),[])
        with self.assertRaises(ChatError):self.mem.context([ref],confirmed=True)
        fresh=self.add("Сначала примеры.")
        self.put(other,"Как проверить?","Открой журнал.",[fresh])
        self.mem.save(dict(text="Сначала один вопрос.",kind="lesson",**fresh))
        self.assertEqual(self.rows(other),[])
        with self.assertRaises(ChatError):self.mem.context([fresh],confirmed=True)

    def test_sensitive_scene_and_generic_fact_do_not_become_trials(self):
        ref=self.add("Сначала проверь настройки.")
        fact=self.add("Мне нравится кофе.","fact")
        cid=self.put("","Это пароль от файла.","Хорошо.",[ref])
        self.put(cid,"Проверь проект.","Секрет user-private-token", [ref],secret="user-private-token")
        self.put(cid,"В нашей сцене мы в саду.","Королева улыбается.",[ref])
        self.put(cid,"Проверь код.","Открой журнал.",[fact])
        self.assertEqual(self.rows(cid),[])
        self.put(cid,"Проверь код.","Открой журнал.",[ref],model="sk-secret-synthetic-material")
        self.assertEqual(self.rows(cid),[])
        self.put(cid,"Проверь код.","Открой журнал.",[ref])
        self.assertEqual(len(self.rows(cid)),1)
        self.db.delete_conversation(cid)
        self.assertEqual(self.rows(""),[])
