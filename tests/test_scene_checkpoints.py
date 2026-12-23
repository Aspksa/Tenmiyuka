"""Incremental, local checkpoint tests. No providers, personal data or model calls."""
import json
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4

from cloudru import ChatError
from scene_checkpoints import SceneCheckpoints, backfill_checkpoints, record_checkpoint
from scene_continuity import scene_hint
from storage import Database


class CheckpointTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db=Database(Path(tmp.name))
        self.db.initialize()
        self.cp=SceneCheckpoints(self.db)

    def start(self):
        return self.db.append_turn("", "Сцена: мы в саду. На мне синий плащ. У меня ключ. Горит свеча. RAW_TEXT_NOT_A_FACT.",
                                   "Я сижу у окна. Ты снял плащ. Мы поцеловались.", "test")

    def test_exact_consent_and_no_short_or_unrelated_auto_attachment(self):
        cid=self.start()
        self.assertIsNone(self.cp.preview(cid,"Дальше")["checkpoint"])
        for text in ("Привет", "Проверь код", "Стоп", "Вне роли, где мы?", "Он сказал «вспомни нашу сцену»"):
            self.assertIsNone(self.cp.preview(cid,text)["checkpoint"])
        cp=self.cp.preview(cid,"Вспомни нашу сцену")["checkpoint"]
        self.assertEqual(self.cp.preview(cid)["checkpoint"],cp)
        for word in ("сад.", "плащ (цвет: синий)", "Ключ: у персонажа пользователя", "сидит у окна"):
            self.assertIn(word,cp["text"])
        for word in ("RAW_TEXT", "поцеловались"):
            self.assertNotIn(word,cp["text"])
        self.assertEqual(self.cp.context(None,cid),"")
        with self.assertRaises(ChatError): self.cp.context(cp,cid,False,text="Вспомни нашу сцену")
        with self.assertRaises(ChatError): self.cp.context(cp,cid,True,text="Проверь код")
        self.assertEqual(self.cp.context(cp,cid,True,text="Вспомни нашу сцену"),cp["text"])
        for field in ("version","firstMessageId","lastMessageId","digest","text"):
            tampered=dict(cp); tampered[field]=False
            with self.assertRaises(ChatError): self.cp.context(tampered,cid,True)
        other=self.start()
        with self.assertRaises(ChatError): self.cp.context(cp,other,True)
        self.db.append_turn(cid,"Мы перешли в зал. Я положил ключ на стол.", "Хорошо.","test")
        with self.assertRaises(ChatError): self.cp.context(cp,cid,True)
        self.assertIn("Ключ: на столе",self.cp.preview(cid)["checkpoint"]["text"])
        self.db.append_turn(cid,"Стоп.","Ладно.","test")
        self.assertIsNone(self.cp.preview(cid)["checkpoint"])
        self.db.append_turn(cid,"Дальше","Хорошо.","test")
        self.assertIsNone(self.cp.preview(cid)["checkpoint"])

    def test_more_than_1000_turns_recent_hint_cannot_access_old_anchors(self):
        cid=self.start()
        self.db.append_turn(cid,"Я погасил свечу. Мы пили чай.", "Хорошо.","test")
        with self.db._write() as con:
            for i in range(1001):
                u=con.execute("INSERT INTO messages(conversation_id,role,content,model,created_utc) VALUES(?,'user','Дальше','test','2026')",(cid,)).lastrowid
                a=con.execute("INSERT INTO messages(conversation_id,role,content,model,created_utc) VALUES(?,'assistant','Продолжаем.','test','2026')",(cid,)).lastrowid
                record_checkpoint(con,cid,u,a,"Дальше","Продолжаем.")
            self.assertEqual(con.execute("SELECT COUNT(*) FROM scene_checkpoints WHERE cid=?",(cid,)).fetchone()[0],1)
        self.assertEqual(scene_hint("Дальше",self.db.messages(cid,limit=20)),"")
        cp=SceneCheckpoints(self.db).preview(cid,"Дальше")["checkpoint"]
        self.assertGreater(cp["version"],1000)
        self.assertEqual(cp["firstMessageId"],1)
        self.assertGreater(cp["lastMessageId"],2000)
        self.assertIn("Ключ: у персонажа пользователя",cp["text"])
        self.assertIn("свеча погасла; совместное чаепитие",cp["text"])
        self.assertNotIn("свеча горит",cp["text"])
        self.assertEqual(self.cp.context(cp,cid,True,text="Дальше"),cp["text"])
        self.db.append_turn(cid,"Новaя рабочая тема", "Хорошо.","test")
        self.assertIsNone(self.cp.preview(cid)["checkpoint"])

    def test_source_edit_delete_backfill_and_rollback(self):
        cid=self.start()
        self.db.append_turn(cid,"Я зажег фонарь.", "Продолжаем.","test")
        self.db.append_turn(cid,"Дальше","Хорошо.","test")
        original=self.cp.preview(cid)["checkpoint"]
        with self.db._write() as con:
            con.execute("UPDATE messages SET content='Я погасил фонарь.' WHERE conversation_id=? AND id=?",(cid,original["firstMessageId"]+2))
        self.assertIsNone(self.cp.preview(cid)["checkpoint"])
        with self.assertRaises(ChatError): self.cp.context(original,cid,True)
        with self.db._write() as con:
            backfill_checkpoints(con)
        rebuilt=self.cp.preview(cid)["checkpoint"]
        self.assertIn("фонарь погас",rebuilt["text"])
        self.assertNotEqual(rebuilt["digest"],original["digest"])
        with self.assertRaises(ValueError):
            with self.db._write() as con:
                con.execute("DELETE FROM messages WHERE id=?",(rebuilt["firstMessageId"],))
                raise ValueError("rollback")
        self.assertEqual(self.cp.preview(cid)["checkpoint"],rebuilt)
        with self.db._write() as con:
            con.execute("DELETE FROM messages WHERE id=?",(rebuilt["firstMessageId"],))
        self.assertIsNone(self.cp.preview(cid)["checkpoint"])
        self.db.delete_conversation(cid)
        self.assertIsNone(self.cp.preview(cid)["checkpoint"])

    def test_gap_and_invalid_vocabulary_fail_closed(self):
        cid=self.start()
        with self.db._write() as con:
            con.execute("UPDATE scene_checkpoints SET state_json=? WHERE cid=?",(json.dumps({"place":"RAW_FAKE_LABEL"}),cid))
        self.assertIsNone(self.cp.preview(cid)["checkpoint"])
        self.db.append_turn(cid,"В нашей сцене мы в библиотеке.","Хорошо.","test")
        self.assertIn("библиотека",self.cp.preview(cid)["checkpoint"]["text"])
        with self.db._write() as con:
            con.execute("INSERT INTO messages(conversation_id,role,content,model,created_utc) VALUES(?,'user','стоп','test','2026')",(cid,))
        self.assertIsNone(self.cp.preview(cid)["checkpoint"])
        self.db.append_turn(cid,"Дальше","Хорошо.","test")
        self.assertIsNone(self.cp.preview(cid)["checkpoint"])


if __name__=="__main__":
    unittest.main()
