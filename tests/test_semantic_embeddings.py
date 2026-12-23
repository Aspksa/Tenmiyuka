"""Deterministic optional-model tests. No network, native dependencies, or downloads."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cloudru import ChatError
from conversation_recall import Recall
from memory import Memory
import semantic_embeddings as sem
from storage import Database


class FixtureEncoder:
    """Controlled normalized vectors: mock meaning, not a model benchmark."""
    def __init__(self,*_):
        self.seen=[]
    def encode(self, texts):
        self.seen.extend(texts)
        return [[1.,0.] if any(x in t.lower() for x in ("отдых","передыш","каникул","перерыв")) else [0.,1.] for t in texts]


class SemanticTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.db=Database(self.root);self.db.initialize()
        self.r=Recall(self.db);self.m=Memory(self.db)
        self.enc=FixtureEncoder()
    def enable(self):
        self.addCleanup(patch.stopall)
        patch.object(sem,"_signature",return_value=("fixture",str(self.root))).start()
        patch.object(sem,"_Onnx",return_value=self.enc).start()
    def note(self,text):
        return self.m.save({"text":text,"kind":"fact"})["entry"]
    def turn(self,text,answer="Это был разговор."):
        return self.db.append_turn("",text,answer,"mock")

    def test_absence_ordinary_chat_and_broken_install_have_no_online_fallback(self):
        self.note("Летние каникулы были короткими.")
        self.assertEqual(sem.status(self.root)["state"],"absent")
        with patch.object(sem,"_Onnx",side_effect=AssertionError):
            self.assertFalse(self.r.preview("Вспомни про отдых после поездки")["memories"])
        self.enable()
        self.assertFalse(self.r.preview("Хочу отдохнуть после поездки")["memories"])
        self.assertEqual(self.enc.seen,[])
        with patch.object(sem,"_Onnx",side_effect=RuntimeError("unavailable")):
            self.assertFalse(self.r.preview("Вспомни про отдых после поездки")["memories"])
        self.assertEqual(sem.status(self.root)["state"],"unavailable")
        self.assertTrue(self.r.preview("летние каникулы")["memories"])

    def test_notes_are_literal_first_then_approximate_and_still_revocable(self):
        self.enable()
        literal=self.note("Отдых после поездки.")
        approx=self.note("Летние каникулы оказались короткими.")
        self.note("Адрес дома: секрет на каникулах.")
        self.note("Вымышленное событие (только внутри сцены): каникулы королевы.")
        self.note("Художественный вкус Тэнмиюки (не факт о хозяине): каникулы.")
        blocked=self.note("Его каникулы описаны в закрытой заметке.")
        query="Вспомни про отдых после поездки"
        result=self.r.preview(query,secret="закрытой")["memories"]
        self.assertEqual([x["memoryId"] for x in result],[literal["memoryId"],approx["memoryId"]])
        self.assertEqual(result[1]["matchType"],"semantic")
        self.assertNotIn(blocked["text"],self.enc.seen)
        self.assertFalse(any("королевы" in t or "секрет" in t for t in self.enc.seen))
        self.assertEqual(self.m.search("Отдых после поездки",secret="закрытой")["entries"][1]["memoryId"],approx["memoryId"])
        with self.assertRaises(ChatError): self.m.context([approx],confirmed=False)
        self.m.save(dict(approx,text="Новая тема про космос."))
        with self.assertRaises(ChatError): self.m.context([approx],confirmed=True)
        self.assertFalse(any(x["memoryId"]==approx["memoryId"] for x in self.r.preview(query)["memories"]))

    def test_archive_consent_scope_deletion_and_exact_priority(self):
        self.enable()
        destination=self.turn("Отдых после поездки в своём диалоге.")
        anon=self.turn("Летние каникулы оказались короткими.")
        self.turn("В нашей сцене каникулы прошли в библиотеке.")
        self.turn("Мой пароль на каникулах необычный.")
        q="Вспомни наш разговор про отдых после поездки"
        self.assertFalse(self.r.preview("Отдых после поездки",destination)["turns"])
        old=self.r.preview(q,destination)["turns"][0]
        self.assertEqual((old["conversationId"],old["matchType"]),(anon,"semantic"))
        self.assertNotIn("библиотеке"," ".join(self.enc.seen))
        self.assertFalse(any("пароль" in t.lower() for t in self.enc.seen))
        local=self.r.search_history("Отдых после поездки")["turns"]
        self.assertEqual([v["matchType"] for v in local],["lexical","semantic"])
        self.assertNotIn("digest",local[1])
        with self.assertRaises(ChatError): self.r.context([old],destination,False)
        self.assertEqual(self.r.context([old],destination,True),old["text"])
        self.db.delete_conversation(anon)
        with self.assertRaises(ChatError): self.r.context([old],destination,True)
        self.assertFalse(self.r.preview(q,destination)["turns"])

    def test_bounded_content_digest_cache_and_no_stale_vector(self):
        self.enable()
        docs=[(i,"Каникулы "+str(i)) for i in range(40)]
        self.assertEqual(len(sem.rank(self.root,"Отдых",docs)),sem.MAX_DOCS)
        self.enc.seen.clear()
        sem.rank(self.root,"Отдых",docs)
        self.assertEqual(self.enc.seen,["Отдых"])
        docs[0]=(0,"Рыбалка")
        self.assertNotIn(0,sem.rank(self.root,"Отдых",docs))
        self.assertIn("Рыбалка",self.enc.seen)
