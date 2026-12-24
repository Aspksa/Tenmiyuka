"""Reason 3.0: temporal provenance, exact version, and local diagnostics."""
from datetime import date
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from uuid import uuid4

import test_chat
from cloudru import ChatError
from experience import Experience
from memory import Memory, dated_note, health, current_statement_slot, contradicts_slot
from storage import Database

DAY=date(2026,12,24)
OLD="В проекте Тэнмиюка файл запуска: run.bat."
NEW="В проекте Тэнмиюка файл запуска: start.bat."


class MemoryHealthTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.db=Database(self.root);self.db.initialize()
        self.mem=Memory(self.db)
        tick=patch("memory._utc_day",return_value=DAY)
        tick.start();self.addCleanup(tick.stop)

    def put(self,text,**extra):
        return self.mem.save(dict(kind="fact",text=text,**extra))["entry"]

    @staticmethod
    def ref(row):
        return {k:row[k] for k in ("memoryId","version")}

    def report(self,**kwargs):
        with self.db._connect() as con:
            con.execute("PRAGMA query_only=ON")
            return health(con,**kwargs)

    def test_explicit_dates_current_historical_and_invalid(self):
        cases=[
            ("Актуально до 2026-12-24: "+OLD,"valid-until"),
            ("Действительно до 2026-12-23: "+OLD,"expired"),
            ("По состоянию на 2026-12-01: "+OLD,"dated"),
            ("На дату 2027-01-01: "+OLD,"dated"),
            ("Актуально до 2026-02-31: "+OLD,"invalid-date"),
            ("Актуально до 24.12.2026: "+OLD,"invalid-date"),
        ]
        for raw,state in cases:
            with self.subTest(state=state):
                item=self.put(raw)
                self.assertEqual(item["freshness"]["state"],state)
                self.assertEqual(item["text"],raw)
                actual=self.mem.context([self.ref(item)],confirmed=True)
                self.assertIn(item["freshness"]["label"],actual)
                self.assertIn(raw,actual)
        for plain in ("Эта запись сделана 01.01.2015.",'Я читала "Актуально до 2020-01-01: старое".'):
            self.assertNotIn("freshness",self.put(plain))
        # No age inference merely from the SQLite write timestamp.
        ordinary=self.put("Предпочитаю короткие ответы.")
        with self.db._write() as con:
            con.execute("UPDATE memory_notes SET updated_utc='2010-01-01T00:00:00+00:00' WHERE id=?",(ordinary["memoryId"],))
        row=next(x for x in self.mem.search("короткие ответы")["entries"] if x["memoryId"]==ordinary["memoryId"])
        self.assertNotIn("freshness",row)
        self.assertNotIn("истёк",self.mem.context([self.ref(ordinary)],confirmed=True))

    def test_expired_is_not_current_competing_claim_but_selected_valid_conflicts(self):
        now=self.put(NEW)
        before=self.put("На дату 2026-11-30: "+OLD)
        expired=self.put("Актуально до 2026-12-23: "+OLD)
        still_valid=self.put("Действительно до 2026-12-24: "+OLD)
        other=self.put(OLD.replace("Тэнмиюка","Мизуйори"))
        # Historical values can be compared explicitly without silently treating them current.
        selected=self.mem.context([self.ref(now),self.ref(before),self.ref(expired)],confirmed=True,current_text=NEW)
        self.assertIn(before["text"],selected)
        self.assertIn(expired["text"],selected)
        self.assertIn(now["text"],selected)
        with self.assertRaises(ChatError):
            self.mem.context([self.ref(still_valid)],confirmed=True,current_text=NEW)
        with self.assertRaises(ChatError):
            self.mem.context([self.ref(now),self.ref(still_valid)],confirmed=True,current_text="Какой файл запуска?")
        self.assertIn(other["text"],self.mem.context([self.ref(now),self.ref(other)],confirmed=True))
        self.assertEqual(self.report()["counts"]["conflictGroups"],1)
        self.mem.revoke(self.ref(still_valid))
        self.assertEqual(self.report()["counts"]["conflictGroups"],0)

    def test_explicit_date_prefix_and_quoted_or_fictional_statements(self):
        slot=current_statement_slot(NEW,today=DAY)
        self.assertIsNotNone(slot)
        for raw in ('В рассказе сказано: «'+OLD+'»','Представь что '+OLD,
                    "По состоянию на 2026-10-10: "+OLD, "Актуально до 2026-12-23: "+OLD):
            self.assertFalse(contradicts_slot(slot,raw,today=DAY))
        self.assertTrue(contradicts_slot(slot,"Актуально до 2026-12-25: "+OLD,today=DAY))
        self.assertIsNone(current_statement_slot("На дату 2026-12-23: "+NEW,today=DAY))

    def test_health_source_available_vs_unavailable_versions_and_private(self):
        x=Experience(self.db)
        cid=self.db.append_turn("",OLD,"Хорошо.","mock")
        proposal,=x.handle("experience-list",{"conversationId":cid})["entries"]
        saved=x.handle("experience-accept",{"experienceId":proposal["experienceId"]})["entry"]
        row=self.put("Явная ручная связь с диалогом.",sourceId=cid)
        a=self.put("На дату 2025-01-01: Запись о дне.")
        a=self.put("Актуально до 2026-12-23: Запись о дне.",**self.ref(a))
        self.put("Паспорт содержит СКРЫТЫЙ_МАРКЕР.")
        self.put("Другая запись MARKER_CUSTOM.")
        counts=self.report(secret="MARKER_CUSTOM")["counts"]
        self.assertEqual(counts["sourceAvailable"],1)
        self.assertEqual(counts["sourceLinked"],1)
        self.assertEqual(counts["manual"],1)
        self.assertEqual(counts["expired"],1)
        self.assertEqual(counts["revised"],1)
        self.assertEqual(self.report(cid=cid)["sampled"],2)
        report=self.report(secret="MARKER_CUSTOM")
        self.assertEqual(report["sampled"],3)
        self.assertNotIn("СКРЫТЫЙ",json.dumps(report,ensure_ascii=False))
        self.assertNotIn("MARKER_CUSTOM",str(report))
        self.assertNotIn(row["memoryId"],str(report))
        # Source edited after acceptance; no model/hidden recovery of superseded content.
        with self.db._write() as con:
            con.execute("UPDATE messages SET content='Иной текст.' WHERE id=?",(proposal["messageId"],))
        counts=self.report(secret="MARKER_CUSTOM")["counts"]
        self.assertEqual(counts["sourceAvailable"],0)
        self.assertEqual(counts["sourceUnavailable"],1)
        old=next(r for r in self.mem.search()["entries"] if r["memoryId"]==saved["memoryId"])
        with self.assertRaises(ChatError):
            self.mem.context([self.ref(old)],confirmed=True)
        self.db=Database(self.root);self.db.initialize()
        self.assertEqual(self.report(secret="MARKER_CUSTOM")["counts"],counts)

    def test_health_bounded_and_no_private_data_or_network(self):
        for i in range(135):self.put("Обычная запись "+str(i))
        with patch("cloudru.complete",side_effect=AssertionError("network")) as model, \
             patch("socket.socket",side_effect=AssertionError("network")) as net:
            report=self.report()
        self.assertTrue(report["limited"])
        self.assertEqual(report["sampled"],128)
        self.assertEqual(report["counts"]["undated"],128)
        self.assertEqual(report["counts"]["manual"],128)
        self.assertNotIn("Обычная запись",str(report))
        model.assert_not_called();net.assert_not_called()

    def test_revision_exact_consent_and_no_fabricated_date(self):
        first=self.put("Действительно до 2026-12-23: "+OLD)
        new=self.put("Действительно до 2026-12-31: "+NEW,**self.ref(first))
        with self.assertRaises(ChatError):
            self.mem.context([self.ref(first)],confirmed=True)
        with self.assertRaises(ChatError):
            self.mem.context([self.ref(new)],confirmed=False)
        self.assertEqual(self.report()["counts"]["expired"],0)
        self.assertEqual(self.report()["counts"]["validUntil"],1)
        self.assertIn(new["text"],self.mem.context([self.ref(new)],confirmed=True))


class MemoryHealthHTTPTests(unittest.TestCase):
    setUp=test_chat.ChatTests.setUp
    api=test_chat.ChatTests.api

    def test_dated_note_requires_exact_selection_and_no_current_conflict_send(self):
        self.api("connect",key=test_chat.KEY)
        with patch("memory._utc_day",return_value=DAY):
            before=self.api("memory-save",kind="fact",text="На дату 2026-11-30: "+OLD)["entry"]
            old=self.api("memory-save",kind="fact",text="Актуально до 2026-12-24: "+OLD)["entry"]
            new=self.api("memory-save",kind="fact",text=NEW)["entry"]
            found=self.api("memory-search",query="Тэнмиюка файл запуска")["entries"]
            self.assertEqual(next(r for r in found if r["memoryId"]==before["memoryId"])["freshness"],before["freshness"])
            ref=lambda n: {k:n[k] for k in ("memoryId","version")}
            def send(*notes,confirmed=True):
                return self.api("send",model="test/model",text="Какой файл запуска в проекте?",confirmed=True,
                                memory=[ref(n) for n in notes],memoryConfirmed=confirmed,requestId=str(uuid4()))
            for args,confirmed in (((before,),False),((old,new),True)):
                with self.assertRaises(HTTPError) as err:send(*args,confirmed=confirmed)
                err.exception.close()
            self.assertEqual(len(self.calls),0)
            send(before,new)
            payload=json.dumps(self.calls[-1],ensure_ascii=False)
            self.assertIn(before["text"],payload)
            self.assertIn(before["freshness"]["label"],payload)
            self.assertIn(new["text"],payload)
            self.assertNotIn(old["text"],payload)
            self.assertNotIn(before["memoryId"],payload)
