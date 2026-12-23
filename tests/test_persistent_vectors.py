"""Explicit build/resume, full-corpus recall, safe invalidation and chunk provenance."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cloudru import ChatError
from conversation_recall import Recall
from memory import Memory
import persistent_vectors as pv
import semantic_embeddings as sem
from storage import Database


class LocalEncoder:
    """Controlled normalized features: grouping two different phrases is intentional."""
    def __init__(self):self.seen=[]
    def __call__(self,root,texts):
        self.seen.extend(texts)
        vecs=[]
        for t in texts:
            a=[0.]*384
            a[0 if any(x in t.lower() for x in ("каникул","перерыв")) else 1]=1.
            vecs.append(a)
        return vecs


class VectorTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.db=Database(self.root);self.db.initialize()
        self.r=Recall(self.db);self.m=Memory(self.db)
        self.encoder=LocalEncoder()
        self.addCleanup(patch.stopall)
        patch.object(sem,"status",return_value={"state":"available"}).start()
        patch.object(sem,"encode_local",side_effect=self.encoder).start()
    def build(self,secret=None):
        for i in range(500):
            v=pv.build_step(self.db,secret)
            self.assertLessEqual(v["processedChunks"],pv.STEP)
            if v["complete"]:return v
        self.fail("build failed to terminate")
    def test_explicit_only_skip_privacy_and_resume_after_restart(self):
        self.m.save({"kind":"fact","text":"Мне понравились летние каникулы."})
        self.m.save({"kind":"lesson","text":"Тихая заметка с закрытым словом."})
        cid=self.db.append_turn("","Говорили о поездке.","Дорога была ровная. "*200, "mock")
        self.assertEqual(pv.status(self.db)["indexed"],0)
        step=pv.build_step(self.db,secret="закрытым")
        self.assertLessEqual(step["processedChunks"],12)
        self.assertEqual(step["skipped"],1)
        self.assertFalse(any("закрытым" in t for t in self.encoder.seen))
        self.db=Database(self.root);self.db.initialize()
        final=self.build("закрытым")
        self.assertEqual((final["indexed"],final["skipped"],final["total"]),(2,1,3))
        self.assertTrue(final["complete"])
        self.assertEqual(pv.build_step(self.db,"закрытым")["processedChunks"],0)
        self.db.delete_conversation(cid)
        self.assertEqual(pv.status(self.db)["indexed"],1)
        with self.db._connect() as con:
            self.assertEqual(con.execute("SELECT digest FROM vector_sources WHERE state='skipped'").fetchone()[0],bytes(32))
            self.assertEqual(con.execute("PRAGMA foreign_key_check").fetchall(),[])

    def test_late_chunk_in_old_pair_beats_thousand_more_recent_chunks(self):
        # More than 1,000 indexed sources; the positive evidence is beyond both
        # the previous recent-24 window AND the previous 690-char prefix.
        feedback="Обычный абзац. "*160+"Летние каникулы у моря были чудесными. "+"Заметки. "*60
        old=self.db.append_turn("","Старый разговор",feedback,"mock")
        # Populate supported sources without thousands of launcher transactions.
        with self.db._write() as con:
            con.executemany("INSERT INTO memory_notes VALUES(?,1,'fact',?,NULL,?)",
                ((f"{i:032x}","Рисуем чертежи "+str(i),"2026-02-01T00:00:00+00:00") for i in range(1001)))
            # Use real history rows for 1001 newer pairs as well.
            other=con.execute("SELECT id FROM conversations LIMIT 1").fetchone()[0]
            for i in range(1001):
                u=con.execute("INSERT INTO messages(conversation_id,role,content,model,created_utc) VALUES(?,'user',?,'mock','2026-03-01T00:00:00+00:00')",(other,"Нейтральное сообщение "+str(i))).lastrowid
                a=con.execute("INSERT INTO messages(conversation_id,role,content,model,created_utc) VALUES(?,'assistant','Работа идёт.','mock','2026-03-01T00:00:00+00:00')",(other,)).lastrowid
                con.execute("INSERT INTO history_pair_index VALUES(?,?,?,0,1)",(a,u,other))
        v=self.build()
        self.assertEqual(v["indexed"],2003)
        hits=self.r.search_history("Перерыв на лето")["turns"]
        self.assertEqual(len(hits),1)
        self.assertEqual(hits[0]["conversationId"],old)
        self.assertIn("каникулы у моря",hits[0]["text"])
        self.assertTrue(hits[0]["excerpt"])
        self.assertNotIn("digest",hits[0])
        self.assertFalse(self.r.preview("Вспомни наш разговор про перерыв на лето")["turns"])  # too long to attach
        self.assertFalse(self.r.search_history("Перерыв на лето",secret="чудесными")["turns"])

    def test_stale_local_source_writes_model_switch_corruption_and_consent(self):
        n=self.m.save({"kind":"fact","text":"Летние каникулы."})["entry"]
        cid=self.db.append_turn("","Летние каникулы.","Мы читали.", "mock")
        self.build()
        q="Вспомни наш разговор про перерыв на лето"
        picked=self.r.preview(q)["turns"][0]
        self.assertEqual(picked["matchType"],"semantic")
        with self.assertRaises(ChatError):self.r.context([picked],"",False)
        self.assertEqual(self.r.context([picked],"",True),picked["text"])
        with self.db._write() as con:
            con.execute("UPDATE vector_chunks SET checksum=?",(bytes(32),))
        self.assertFalse(self.r.preview(q)["turns"])
        with patch.object(pv,"MODEL_KEY","new-model"):
            self.assertEqual(pv.status(self.db)["indexed"],0)
            self.assertEqual(self.build()["indexed"],2)
        self.assertEqual(pv.status(self.db)["indexed"],0)
        self.m.save(dict(n,text="Новый текст."))
        self.db.delete_conversation(cid)
        with self.assertRaises(ChatError):self.r.context([picked],"",True)
        with self.db._connect() as con:
            self.assertFalse(con.execute("SELECT 1 FROM vector_chunks LIMIT 1").fetchone())
        with patch.object(sem,"status",return_value={"state":"absent"}):
            self.assertFalse(pv.build_step(self.db)["modelReady"])
            self.assertTrue(self.r.preview("Новый текст")["memories"])

    def test_concurrent_edit_not_committed_and_model_failure_retry(self):
        n=self.m.save({"kind":"fact","text":"Летние каникулы."})["entry"]
        def changing(root,texts):
            self.m.save(dict(n,text="Новая запись про прогулку."))
            return self.encoder(root,texts)
        with patch.object(sem,"encode_local",side_effect=changing):
            self.assertEqual(pv.build_step(self.db)["indexed"],0)
        with patch.object(sem,"encode_local",return_value=None):
            step=pv.build_step(self.db)
            self.assertTrue(step["busy"]);self.assertEqual(step["chunks"],0)
        self.assertEqual(self.build()["indexed"],1)
        self.assertFalse(self.r.preview("Вспомни про перерыв на лето")["memories"])

    def test_partial_build_searches_recent_unbuilt_and_keeps_scope(self):
        real=self.m.save({"kind":"fact","text":"Летние каникулы."})["entry"]
        scene=self.m.save({"kind":"fact","text":"Вымышленное событие (только внутри сцены): каникулы."})["entry"]
        char=self.m.save({"kind":"fact","text":"Художественный вкус Тэнмиюки (не факт о хозяине): каникулы."})["entry"]
        self.build()
        new=self.m.save({"kind":"fact","text":"У нас ещё каникулы."})["entry"]
        with patch.object(sem,"rank",side_effect=lambda r,q,docs:[k for k,t in docs if "каникул" in t]):
            normal=self.r.preview("Вспомни про перерыв на лето")["memories"]
            self.assertEqual([x["memoryId"] for x in normal],[real["memoryId"],new["memoryId"]])
            fictional=self.r.preview("Вспомни про перерыв в сцене")["memories"]
            self.assertEqual({x["memoryId"] for x in fictional},{scene["memoryId"],char["memoryId"]})
            taste=self.r.preview("Вспомни про перерыв: что любит Тэнмиюка")["memories"]
            self.assertEqual([x["memoryId"] for x in taste],[char["memoryId"]])
            self.assertEqual(pv.status(self.db)["remaining"],1)

    def test_lost_evidence_blocks_old_lesson_and_manual_revision_can_replace_it(self):
        from experience import Experience
        e=Experience(self.db)
        cid=self.db.append_turn("","Мне нравится чай.","Хорошо.","mock")
        proposal=e.handle("experience-list",{"conversationId":cid})["entries"][0]
        e.handle("experience-accept",{"experienceId":proposal["experienceId"]})
        note=self.m.search("чай")["entries"][0]
        self.assertIn(note,self.r.preview("чай")["memories"])
        self.assertIn(note["text"],self.m.context([note],confirmed=True))
        self.build()
        with self.db._write() as con:
            con.execute("UPDATE messages SET content='Я изменил эту фразу.' WHERE id=?",(proposal["messageId"],))
        self.assertFalse(self.r.preview("чай")["memories"])
        with self.assertRaises(ChatError) as changed:self.m.context([note],confirmed=True)
        self.assertEqual(changed.exception.status,409)
        with self.db._connect() as con:
            self.assertFalse(con.execute("SELECT id FROM vector_sources WHERE note_id=?",(note["memoryId"],)).fetchone())
        manual=self.m.save(dict(note,text="Мне нравится чай с бергамотом."))["entry"]
        self.assertIn(manual,self.r.preview("бергамот")["memories"])
        self.assertIn(manual["text"],self.m.context([manual],confirmed=True))

    def test_upgrading_existing_database_creates_no_vectors_or_model_calls(self):
        import sqlite3
        from storage import MIGRATIONS, APP_ID
        legacy=Database(self.root/"legacy")
        legacy.path.parent.mkdir(parents=True)
        index=MIGRATIONS.index(pv.VECTOR_MIGRATION)
        with closing(sqlite3.connect(legacy.path)) as con, con:
            con.execute("PRAGMA foreign_keys=ON")
            for migration in MIGRATIONS[:index]:
                for sql in migration:con.execute(sql)
            con.execute(f"PRAGMA application_id={APP_ID}")
            con.execute(f"PRAGMA user_version={index}")
            con.execute("INSERT INTO memory_notes VALUES(?,1,'fact',?,NULL,?)",
                        ("a"*32,"Летние каникулы.","2026-03-01T00:00:00+00:00"))
        legacy.initialize()
        self.assertEqual(self.encoder.seen,[])
        before=pv.status(legacy)
        self.assertEqual((before["remaining"],before["chunks"]),(1,0))
        self.assertTrue(pv.build_step(legacy)["complete"])
        self.encoder.seen.clear()
        hit=Memory(Database(self.root/"legacy")).search("Перерыв на лето")["entries"][0]
        self.assertEqual(hit["matchType"],"semantic")
        self.assertEqual(self.encoder.seen,["Перерыв на лето"])  # never re-encoded archived text
