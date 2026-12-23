"""Private, read-only cross-dialogue retrieval; no provider connection."""
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cloudru import ChatError
from conversation_recall import Recall
from memory import Memory
from storage import Database


class ConversationRecallTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = Database(self.root)
        self.db.initialize()
        self.rec = Recall(self.db)
        clock = patch("conversation_recall._now",return_value=datetime(2026,12,23,16,30,tzinfo=timezone.utc))
        clock.start()
        self.addCleanup(clock.stop)

    def put(self, user, reply, date, cid=""):
        cid = self.db.append_turn(cid,user,reply,"fake")
        with self.db._write() as c:
            c.execute("""UPDATE messages SET created_utc=? WHERE id IN (SELECT id FROM messages
                         WHERE conversation_id=? ORDER BY id DESC LIMIT 2)""",(date,cid))
        return cid

    def note(self, text):
        return Memory(self.db).save({"text":text,"kind":"fact"})["entry"]

    def test_timezone_correct_day_and_no_substitute(self):
        # 16:30 UTC Dec 23 is 02:30 Dec 24 at UTC+10.
        before = self.put("Предыдущий день","Первый","2026-12-22T13:59:59+00:00")
        match = self.put("Иллюстрация к главе","Готов эскиз","2026-12-22T14:00:00+00:00")
        self.put("Обсуждение сцены","Договорились","2026-12-23T13:59:59+00:00",match)
        self.put("Это сегодня","Не вчера","2026-12-23T14:00:00+00:00")
        (turn,) = self.rec.preview("О чём вчера говорили?", "",600)["turns"]
        self.assertEqual(turn["conversationId"],match)
        self.assertEqual(turn["localDate"],"2026-12-23")
        self.assertIn("Обсуждение сцены",turn["text"])
        self.assertIn("2026-12-23 13:59 UTC",turn["text"])
        # Exclude selected thread even if other chats are on different dates.
        self.assertEqual(self.rec.preview("Продолжим вчерашний разговор",match,600)["turns"],[])
        (utc_turn,) = self.rec.preview("Вспомни вчерашний диалог","",0)["turns"]
        self.assertIn("Готов эскиз",utc_turn["text"])
        self.assertNotEqual(before,utc_turn["conversationId"])

    def test_last_turn_reproducible_after_restart_but_changed_pair_rejected(self):
        cid = self.put("Не лишняя реплика","Ответ из прошлого диалога","2026-12-10T00:00:00+00:00")
        current = self.put("Совсем другая тема","Ответ текущего чата","2026-12-09T15:00:00+00:00")
        self.assertFalse(self.rec.preview("Напомни, на чём мы остановились?",current)["turns"])
        other = self.rec.preview("На чём мы остановились в прошлом диалоге?",current)["turns"]
        self.assertEqual(other[0]["conversationId"],cid)
        (turn,) = self.rec.preview("На чём мы остановились?")["turns"]
        shortref = {k:turn[k] for k in ("conversationId","userId","assistantId","digest")}
        restarted = Recall(Database(self.root))
        self.assertEqual(restarted.context([shortref],"",True),turn["text"])
        self.assertEqual(self.rec.context([],"",False),"")
        with self.assertRaises(ChatError):
            self.rec.context([shortref],"",False)
        with self.assertRaises(ChatError):
            self.rec.context([shortref],cid,True)
        with self.assertRaises(ChatError):
            self.rec.context([shortref,shortref],"",True)
        with self.assertRaises(ChatError):
            self.rec.context([{**shortref,"userId":shortref["assistantId"]}],"",True)
        with self.db._write() as con:
            con.execute("UPDATE messages SET content='Изменённый ответ' WHERE id=?",(shortref["assistantId"],))
        with self.assertRaises(ChatError):
            restarted.context([shortref],"",True)
        self.db.delete_conversation(cid)
        with self.assertRaises(ChatError):
            restarted.context([shortref],"",True)

    def test_no_uncertain_or_unrelated_history_and_no_private_preview(self):
        a = self.put("Новая глава","Антон пришёл домой.","2026-12-22T08:00:00+00:00")
        for text in ("Вчера мы читали", "Что скажешь?", "Продолжай", "Он спросил: «О чём вчера говорили?»",
                     "Если я напишу: на чём мы остановились?", "Обсудим завтра", "Антон"):
            self.assertEqual(self.rec.preview(text)["turns"],[])
        source=self.rec.preview("О чём мы говорили вчера?")["turns"][0]
        self.assertFalse(self.rec.preview("О чём мы говорили вчера?",secret="Антон")["turns"])
        with self.assertRaises(ChatError):
            self.rec.context([source],"",True,secret="Антон")
        for bad in ("api_key=abcdefgh","СНИЛС", "test@example.com", "телефон +7 (999) 111-22-33"):
            with self.db._write() as con:
                con.execute("UPDATE conversations SET title=? WHERE id=?",(bad,a))
            self.assertEqual(self.rec.preview("О чём вчера говорили?")["turns"],[])
        with self.assertRaises(ChatError):
            self.rec.preview("Привет","",True)
        with self.assertRaises(ChatError):
            self.rec.preview("Привет","","600")

    def test_specific_relevant_confirmed_notes_only(self):
        good=self.note("Для машины ведём жёлтый журнал.")
        self.note("Любимый напиток: чай.")
        self.note("Пароль от машины написан в журнале.")
        self.note("Журнал: marker-private машины.")
        self.put("Мне нравится чай","Завтра проверю проект.","2026-12-22T10:00:00+00:00")
        self.assertEqual(self.rec.preview("подскажи, что записано о машинах и желтых журналах?",secret="marker-private")["memories"],[good])
        for value in ("Что у меня?", "Добрый день!","", "погода на завтра","чай и машина и шрифт"):
            self.assertFalse(self.rec.preview(value)["memories"])
        for n in range(5):
            self.note("Закладки редактора номер "+str(n))
        self.assertEqual(len(self.rec.preview("Закладки редактора")["memories"]),3)
        self.assertEqual(self.rec.preview("файл")["turns"],[])

    def test_time_and_size_guard_ignore_without_leaking_unrelated_pair(self):
        self.put("Более ранняя запись","Ответ","2026-12-22T03:00:00+00:00")
        self.put("Слишком длинная","А"*1501,"2026-12-22T04:00:00+00:00")
        self.assertFalse(self.rec.preview("Что мы обсуждали вчера?")["turns"])


if __name__=="__main__":
    unittest.main()
