"""Actual send-time reasoning receipts, not retrospective inference."""
import sqlite3
import unittest
from unittest.mock import patch
from uuid import uuid4

import test_chat
from mind_journal import journal
from storage import Database

Q="Сравни А и Б. А: 800 ₽, 3 дня. Б: 1000 ₽, 1 день. Приоритет: цена."

class MindJournal(unittest.TestCase):
    api=test_chat.ChatTests.api
    setUp=test_chat.ChatTests.setUp

    def send_body(self,cid,text):
        return dict(id=cid,text=text,model="test/model",confirmed=True,requestId=str(uuid4()))

    def view(self,cid="",secret=None):
        with self.db._connect() as con:
            con.execute("PRAGMA query_only=ON")
            return journal(con,cid,secret)

    def test_sent_receipt_only_and_no_hidden_history_or_replay(self):
        old=self.db.append_turn("",Q,"Выбери А.","test/model")
        self.assertEqual(self.view(old)["history"],[])
        self.api("connect",key=test_chat.KEY)
        body=self.send_body("",Q)
        with patch("cloudru.complete",return_value="Выбери А.") as provider:
            first=self.api("send",**body);cid=first["id"]
            self.assertIn("Локальная сверка",provider.call_args.args[-1][0]["content"])
            self.api("send",**body)
            self.assertEqual(provider.call_count,1)
            got=self.view(cid);row,=got["history"]
            evo=self.api("memory-ledger")["evolution"]
            self.assertEqual(evo["mindJournal"],got)
            self.assertIn("counts",evo["memoryHealth"])
            self.assertIn("groups",evo["lessonLab"]["transfer"])
            self.assertEqual(provider.call_count,1)
            self.assertEqual(row["kind"],"compare")
            self.assertEqual(row["outcome"],"unknown")
            self.assertEqual([x["label"] for x in row["sources"]],["Вопрос","Ответ"])
            self.assertNotIn(Q,str(got));self.assertNotIn("Выбери А.",str(got))
            self.api("send",**self.send_body(cid,"Мне понравился ответ."))
            self.assertEqual(self.view(cid)["history"][0]["outcome"],"unknown")
        # Reloading the database does not fabricate a new receipt.
        self.db=Database(self.db.path.parent.parent);self.db.initialize()
        self.assertEqual(len(self.view(cid)["history"]),1)
        with self.db._write() as con:
            con.execute("UPDATE messages SET content='Исправленный вопрос' WHERE id=?",(row["sources"][0]["messageId"],))
        self.assertEqual(self.view(cid)["history"],[])

    def test_local_optional_receipt_failure_does_not_repeat_generation(self):
        self.api("connect",key=test_chat.KEY)
        body=self.send_body("",Q)
        with patch("cloudru.complete",return_value="Ответ") as provider:
            with patch("mind_journal.record",side_effect=sqlite3.OperationalError):
                r=self.api("send",**body)
            self.api("send",**body)
            self.assertEqual(provider.call_count,1)
        self.assertEqual(self.view(r["id"])["history"],[])

    def test_scope_and_current_secret(self):
        self.api("connect",key=test_chat.KEY)
        with patch("cloudru.complete",return_value="Ответ"):
            first=self.api("send",**self.send_body("",Q))
            second=self.api("send",**self.send_body("",Q))
        self.assertEqual(len(self.view()["history"]),2)
        self.assertEqual(len(self.view(first["id"])["history"]),1)
        self.assertEqual(self.view(secret="А: 800 ₽")["history"],[])
        self.db.delete_conversation(second["id"])
        self.assertEqual(len(self.view()["history"]),1)

    def test_existing_database_migrates_without_fabricated_receipts(self):
        import storage
        cid=self.db.append_turn("",Q,"Выбери А.","test/model")
        with self.db._write() as con:
            con.execute("DROP TABLE mind_checks")
            con.execute("PRAGMA user_version="+str(storage.VERSION-1))
        self.db.initialize()
        self.assertEqual(self.db.inspect()["schema"],storage.VERSION)
        self.assertEqual(self.view(cid)["history"],[])
        with self.db._connect() as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM messages WHERE conversation_id=?",(cid,)).fetchone()[0],2)

    def test_explicit_report_is_not_a_proof_of_check_correctness(self):
        self.api("connect",key=test_chat.KEY)
        with patch("cloudru.complete",return_value="Открой журнал."):
            r=self.api("send",**self.send_body("","Задача: Как проверить журнал запуска?; Условие: интернет отключен"))
            self.api("send",**self.send_body(r["id"],"Не помогло."))
        data=self.view(r["id"]);row,=data["history"]
        self.assertEqual(row["outcome"],"reported_failure")
        self.assertFalse(data["modelEvaluated"])
        self.assertEqual(row["sources"][-1]["label"],"Отзыв о результате")
        with self.db._write() as con:
            con.execute("UPDATE messages SET content='Исправлено.' WHERE id=?",(row["sources"][-1]["messageId"],))
        self.assertEqual(self.view(r["id"])["history"][0]["outcome"],"unknown")
