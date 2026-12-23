"""Portable drafts: no provider, per-thread isolation, optimistic revisions."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from chat import Chat
from cloudru import ChatError
from storage import Database


class DraftTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.db = Database(self.root)
        self.db.initialize()
        self.chat = Chat(self.root,self.db,False,lambda:{})
        self.chat.offline = True

    def save(self, text, rev=0, cid="", **params):
        return self.chat.handle("draft-save",{"id":cid,"text":text,"rev":rev,**params})["draft"]

    def get(self,cid):
        return self.chat.handle("draft-get",{"id":cid})["draft"]

    def test_isolation_restart_and_delete(self):
        cid = self.db.append_turn("", "A", "B", "stub")
        self.save("новый роман")
        self.save("вопрос про главу",cid=cid)
        new = Chat(self.root, Database(self.root),False,lambda:{})
        self.assertEqual(new.handle("draft-get",{})["draft"]["id"],cid)
        self.assertEqual(new.handle("draft-get",{"id":cid})["draft"]["text"],"вопрос про главу")
        self.assertEqual(new.handle("draft-get",{"id":""})["draft"]["text"],"новый роман")
        self.db.delete_conversation(cid)
        self.assertEqual(self.get(cid)["rev"],0)
        self.assertEqual(self.chat.handle("draft-get",{})["draft"]["id"],"")
        with self.assertRaises(ChatError): self.save("zombie",cid=cid)

    def test_optimistic_lock_idempotent_replay_and_unknown(self):
        self.save("первая")
        self.assertEqual(self.save("первая")["rev"],1)
        self.save("правка", rev=1)
        with self.assertRaises(ChatError) as err: self.save("устаревшая",rev=1)
        self.assertEqual(err.exception.status,409)
        pending = str(uuid4())
        self.save("правка",rev=2,requestId=pending,sentText="правка")
        self.assertEqual(self.get("")["requestId"],pending)
        self.save("новая",rev=3,requestId=pending,sentText="правка")
        self.assertEqual(self.get("")["sentText"],"правка")
        self.assertEqual(self.get("")["text"],"новая")

    def test_key_and_safe_mode(self):
        self.chat.keys.save("local-test-secret-only",False)
        with self.assertRaises(ChatError): self.save("my local-test-secret-only")
        self.assertEqual(self.get("")["rev"],0)
        with patch.object(self.chat.keys, "get", side_effect=ChatError("portable key inaccessible")):
            self.save("safe text")
        self.chat.safe=True
        with self.assertRaises(ChatError): self.save("new",rev=1)
        self.assertEqual(self.get("")["text"],"safe text")
