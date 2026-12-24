"""Conservative transfer suggestion: exact objective, new named condition, no auto-send."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from cloudru import ChatError
from conversation_recall import Recall
from memory import Memory
from storage import Database

class WisdomRecall(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.db=Database(Path(tmp.name));self.db.initialize()
        self.mem=Memory(self.db);self.lookup=Recall(self.db)
        note=self.mem.save(dict(kind="lesson",text="Начни с одного проверяемого действия."))["entry"]
        self.ref={k:note[k] for k in ("memoryId","version")}

    def q(self,condition):return "Задача: Как проверить журнал запуска?; Условие: "+condition

    def trial(self,condition,feedback="Помогло.",model="cloud/A",refs=None):
        cid=self.db.append_turn("",self.q(condition),"Открой журнал.",model,
                               lesson_refs=[self.ref] if refs is None else refs)
        if feedback:self.db.append_turn(cid,feedback,"Поняла.",model)
        return cid

    def get(self,query=None,model="cloud/A",secret=None):
        with patch("cloudru.complete",side_effect=AssertionError),patch("socket.socket",side_effect=AssertionError):
            return self.lookup.preview(query or self.q("есть резервная копия"),model=model,secret=secret)["memories"]

    def test_selects_current_confirmed_note_for_new_condition(self):
        self.trial("интернет отключен")
        self.assertFalse(self.get())
        self.trial("интернет доступен")
        row,=self.get()
        self.assertEqual(row["matchType"],"transfer_lead")
        self.assertIn("не проверена",row["matchReason"])
        self.assertNotIn("интернет доступен",str(row))
        self.assertNotIn("Открой журнал.",str(row))
        self.assertFalse(self.get(model="cloud/B"))
        self.assertFalse(self.get(query="Задача: Как подготовить архив репетиции?; Условие: есть резервная копия"))
        with self.assertRaises(ChatError):self.mem.context([self.ref],confirmed=False)
        self.assertIn(row["text"],self.mem.context([self.ref],confirmed=True))
        self.mem.revoke(self.ref)
        self.assertFalse(self.get())

    def test_later_negative_or_unknown_and_deleted_source(self):
        a=self.trial("интернет отключен");self.trial("интернет доступен")
        self.assertTrue(self.get())
        b=self.trial("интернет доступен","Не помогло.")
        self.assertFalse(self.get())
        self.db.delete_conversation(b);self.assertTrue(self.get())
        c=self.trial("есть резервная копия", "Мне понравился ответ.")
        self.assertFalse(self.get())
        self.db.delete_conversation(c);self.assertTrue(self.get())
        self.db.delete_conversation(a);self.assertFalse(self.get())

    def test_ambiguous_two_notes_abstains(self):
        self.trial("интернет отключен");self.trial("интернет доступен")
        ref=self.mem.save(dict(kind="lesson",text="Вначале проверь исходные данные."))["entry"]
        refs=[{k:ref[k] for k in ("memoryId","version")}]
        self.trial("интернет отключен",refs=refs);self.trial("интернет доступен",refs=refs)
        self.assertFalse(self.get())

if __name__=="__main__":unittest.main()
