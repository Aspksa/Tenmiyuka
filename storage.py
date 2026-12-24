"""Portable SQLite storage. Connections are short-lived and owned by the caller."""
from __future__ import annotations

from contextlib import closing, contextmanager
from datetime import datetime, timezone
import json
import re
from pathlib import Path
import sqlite3
import sys
from uuid import uuid4
import queen_letters
from world_research import WORLD_MIGRATION
from world_monitor import MONITOR_MIGRATION
from growth_comparison import COMPARISON_MIGRATION
from mind_journal import MIND_MIGRATION
from memory import MEMORY_MIGRATION
from chat_drafts import DRAFT_MIGRATION
from experience import EXPERIENCE_MIGRATION, GROWTH_MIGRATION, record_turn
from local_retrieval import RETRIEVAL_MIGRATION, index_existing, index_pair, mark_index_pending, repair_pending
from local_retrieval import SCOPE_REPAIR_MIGRATION, repair_fiction_scope
from scene_checkpoints import CHECKPOINT_MIGRATION, SCENE_LINES_MIGRATION, record_checkpoint, backfill_checkpoints
from persistent_vectors import VECTOR_MIGRATION
from memory_ledger import LEDGER_MIGRATION, REACTION_SOURCE_MIGRATION, CHARACTER_REVISION_MIGRATION, HABIT_SOURCE_MIGRATION
from lesson_review import LESSON_TRIAL_MIGRATION, EVOLUTION_MIGRATION, record_trials

APP_ID = 0x544D594B  # TMYK
MIGRATIONS = (
    (
        """CREATE TABLE settings (
            key TEXT PRIMARY KEY NOT NULL CHECK(length(key) BETWEEN 1 AND 128),
            value_json TEXT NOT NULL,
            updated_utc TEXT NOT NULL
        )""",
        """CREATE TABLE app_state (
            id INTEGER PRIMARY KEY CHECK(id = 1),
            created_utc TEXT NOT NULL,
            launches INTEGER NOT NULL DEFAULT 0 CHECK(launches >= 0),
            last_launch_utc TEXT
        )""",
        "INSERT INTO app_state(id,created_utc) VALUES (1,strftime('%Y-%m-%dT%H:%M:%fZ','now'))",
    ),
    (
        """CREATE TABLE conversations (
            id TEXT PRIMARY KEY NOT NULL,
            title TEXT NOT NULL,
            updated_utc TEXT NOT NULL
        )""",
        """CREATE TABLE messages (
            id INTEGER PRIMARY KEY,
            conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
            role TEXT NOT NULL CHECK(role IN ('user','assistant')),
            content TEXT NOT NULL,
            model TEXT NOT NULL,
            created_utc TEXT NOT NULL
        )""",
        "CREATE INDEX conversation_messages ON messages(conversation_id,id)",
    ),
    (
        """CREATE TABLE chat_requests (
            request_id TEXT PRIMARY KEY NOT NULL,
            fingerprint TEXT NOT NULL,
            owner TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('pending','complete','unknown')),
            answer_id INTEGER REFERENCES messages(id) ON DELETE SET NULL
        )""",
        """INSERT INTO settings(key,value_json,updated_utc)
           VALUES('storage.identity', '"' || lower(hex(randomblob(16))) || '"', strftime('%Y-%m-%dT%H:%M:%fZ','now'))""",
    ),
    MEMORY_MIGRATION,
    DRAFT_MIGRATION,
    EXPERIENCE_MIGRATION,
    GROWTH_MIGRATION,
    RETRIEVAL_MIGRATION,
    CHECKPOINT_MIGRATION,
    SCENE_LINES_MIGRATION,
    LEDGER_MIGRATION,
    VECTOR_MIGRATION,
    REACTION_SOURCE_MIGRATION,
    CHARACTER_REVISION_MIGRATION,
    LESSON_TRIAL_MIGRATION,
    EVOLUTION_MIGRATION,
    HABIT_SOURCE_MIGRATION,
    SCOPE_REPAIR_MIGRATION,
    ("ALTER TABLE chat_requests ADD COLUMN rejection_code INTEGER CHECK(rejection_code IN (400,401,402,403,404,422,429))",),
    (
        """CREATE TABLE scene_bookmarks (
            answer_id INTEGER PRIMARY KEY REFERENCES history_pair_index(answer_id) ON DELETE CASCADE,
            cid TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE
        )""",
        "CREATE INDEX scene_bookmarks_chat ON scene_bookmarks(cid,answer_id)",
        """CREATE TRIGGER scene_bookmark_scope AFTER UPDATE OF fiction,user_id,cid ON history_pair_index
            WHEN NEW.fiction<>OLD.fiction OR NEW.user_id<>OLD.user_id OR NEW.cid<>OLD.cid
            BEGIN DELETE FROM scene_bookmarks WHERE answer_id=OLD.answer_id; END""",
        """CREATE TRIGGER scene_bookmark_model AFTER UPDATE OF model ON messages WHEN NEW.model<>OLD.model BEGIN
            DELETE FROM scene_bookmarks WHERE answer_id=OLD.id OR answer_id IN
               (SELECT answer_id FROM history_pair_index WHERE user_id=OLD.id);
        END""",
    ),
    queen_letters.LETTER_MIGRATION,
    queen_letters.CORRESPONDENCE_MIGRATION,
    (
        """CREATE TABLE chat_positions (
            cid TEXT PRIMARY KEY REFERENCES conversations(id) ON DELETE CASCADE,
            message_id INTEGER REFERENCES messages(id) ON DELETE CASCADE,
            offset_px INTEGER NOT NULL CHECK(typeof(offset_px)='integer' AND offset_px BETWEEN -1000000 AND 1000000),
            opened_utc TEXT NOT NULL,
            CHECK(message_id IS NOT NULL OR offset_px=0))""",
        """CREATE TRIGGER chat_position_moved AFTER UPDATE OF conversation_id ON messages
            WHEN OLD.conversation_id IS NOT NEW.conversation_id
            BEGIN DELETE FROM chat_positions WHERE message_id=OLD.id; END""",
    ),
    COMPARISON_MIGRATION,
    queen_letters.POST_MIGRATION,
    queen_letters.SPECIAL_POST_MIGRATION,
    WORLD_MIGRATION,
    (
        """CREATE TABLE world_dispatch(
              digest TEXT PRIMARY KEY NOT NULL,request_id TEXT NOT NULL UNIQUE
              REFERENCES chat_requests(request_id) ON DELETE CASCADE)""",
        """CREATE TABLE world_receipts(
              answer_id INTEGER PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
              prompt_id INTEGER NOT NULL UNIQUE REFERENCES messages(id) ON DELETE CASCADE,
              cid TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
              dispatch_digest TEXT NOT NULL UNIQUE REFERENCES world_dispatch(digest) ON DELETE CASCADE,
              provider TEXT NOT NULL,destination TEXT NOT NULL,query TEXT NOT NULL,sources_json TEXT NOT NULL,evidence TEXT NOT NULL,
              source_count INTEGER NOT NULL,feedback TEXT NOT NULL DEFAULT 'unchecked'
              CHECK(feedback IN ('unchecked','supported','incorrect','uncertain')),note TEXT NOT NULL DEFAULT '')""",
        "CREATE INDEX world_receipts_chat ON world_receipts(cid,answer_id)",
        """CREATE TRIGGER world_receipt_invalidated AFTER UPDATE OF content,model,role,conversation_id ON messages
              WHEN NEW.content IS NOT OLD.content OR NEW.model IS NOT OLD.model OR NEW.role IS NOT OLD.role OR NEW.conversation_id IS NOT OLD.conversation_id
              BEGIN DELETE FROM world_receipts WHERE answer_id=OLD.id OR prompt_id=OLD.id; END""",
    ),
    MONITOR_MIGRATION,
    MIND_MIGRATION,
)
VERSION = len(MIGRATIONS)


class StorageError(RuntimeError):
    """Database is not safe to use with this version of Tenmiyuka."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class Database:
    def __init__(self, root: Path):
        self.path = root.absolute() / "data" / "tenmiyuka.sqlite3"

    @contextmanager
    def _connect(self, mode="ro"):
        uri = self.path.as_uri() + "?mode=" + mode
        with closing(sqlite3.connect(uri, uri=True, timeout=5, isolation_level=None)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            if mode != "ro":
                db.execute("PRAGMA synchronous=FULL")
            yield db

    @staticmethod
    def _version(db, *, fresh=False):
        owner = db.execute("PRAGMA application_id").fetchone()[0]
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if fresh and not owner and not version and not db.execute(
            "SELECT 1 FROM sqlite_schema LIMIT 1"
        ).fetchone():
            return 0
        if owner != APP_ID or not 1 <= version <= VERSION:
            raise StorageError("Unknown or incompatible database. Keep the original file.")
        return version

    @staticmethod
    def _check(db):
        if db.execute("PRAGMA quick_check(1)").fetchone() != ("ok",):
            raise StorageError("SQLite integrity check failed.")
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise StorageError("Broken database reference.")

    @staticmethod
    def _state(db):
        db.execute("SELECT key,value_json,updated_utc FROM settings LIMIT 0")
        db.execute("SELECT conversation_id,role,content,model FROM messages LIMIT 0")
        db.execute("SELECT id,title,updated_utc FROM conversations LIMIT 0")
        db.execute("SELECT answer_id,cid FROM scene_bookmarks LIMIT 0")
        db.execute("SELECT answer_id,user_id,cid,kind,seen,favorite FROM queen_letters LIMIT 0")
        db.execute("SELECT answer_id,source_id FROM queen_letter_replies LIMIT 0")
        db.execute("SELECT id,morning,evening,slot_watermark FROM queen_post_schedule LIMIT 0")
        db.execute("SELECT id,local_day,slot,subject,body,seen,favorite,created_utc FROM queen_post LIMIT 0")
        db.execute("SELECT seq,answer_id,post_id FROM queen_mail_order LIMIT 0")
        db.execute("SELECT cid,message_id,offset_px FROM chat_positions LIMIT 0")
        db.execute("SELECT request_id,fingerprint,owner,status,answer_id,rejection_code FROM chat_requests LIMIT 0")
        db.execute("SELECT local_day,event_message_id FROM queen_special_receipts LIMIT 0")
        db.execute("SELECT id,version,record_json FROM world_sources LIMIT 0")
        db.execute("SELECT id,query,provider,destination,language,scope,checked_at,origin,sources_json,prior_id,monitorable,public_plan,complete FROM world_history LIMIT 0")
        db.execute("SELECT id,scope,query,provider,destination,language,schedule,paused,due,checked_at,last_result,receipt,reservation,change_receipt FROM world_topics LIMIT 0")
        db.execute("SELECT day,attempts,last_at FROM world_quota LIMIT 0")
        db.execute("SELECT digest,request_id FROM world_dispatch LIMIT 0")
        db.execute("SELECT answer_id,prompt_id,cid,dispatch_digest,provider,destination,query,sources_json,evidence,feedback,note,source_count FROM world_receipts LIMIT 0")
        db.execute("SELECT id,version,kind,text,source_id,updated_utc FROM memory_notes LIMIT 0")
        db.execute("SELECT word,note_id FROM memory_words LIMIT 0")
        db.execute("SELECT slot,cid,rev,text,request_id,sent_text,updated_utc FROM chat_drafts LIMIT 0")
        db.execute("SELECT id,cid,message_id,prior_id,kind,text,quote,prior_quote,status,memory_id,dedup,detail,closed,note_version,target_id,target_version,superseded FROM experience_candidates LIMIT 0")
        db.execute("SELECT answer_id,user_id,cid,fiction,previewable FROM history_pair_index LIMIT 0")
        db.execute("SELECT term,answer_id FROM history_term_index LIMIT 0")
        db.execute("SELECT answer_id,user_id FROM history_index_repairs LIMIT 0")
        db.execute("SELECT cid,first_id,last_id,turn_count,version,epoch,state_json,events_json FROM scene_checkpoints LIMIT 0")
        db.execute("SELECT cid,name,status,first_id,last_id,state_json,events_json FROM scene_lines LIMIT 0")
        db.execute("SELECT seq,note_id,version,action,changed_utc,source_lost FROM memory_versions LIMIT 0")
        db.execute("SELECT candidate_id,message_id FROM experience_sources LIMIT 0")
        db.execute("SELECT id,note_id,answer_id,model,digest,scope,state,next_chunk FROM vector_sources LIMIT 0")
        db.execute("SELECT source_id,seq,part,offset,vector,checksum FROM vector_chunks LIMIT 0")
        db.execute("SELECT candidate_id,source_id FROM reaction_context LIMIT 0")
        db.execute("SELECT note_id,version,candidate_id,accepted_utc FROM character_revisions LIMIT 0")
        db.execute("SELECT note_id,version,prompt_id,answer_id,single_ref,format_check,feedback_id,rating,outcome FROM lesson_trials LIMIT 0")
        db.execute("SELECT answer_id,prompt_id,cid,model,unselected,form,feedback_id,rating,outcome FROM reflection_turns LIMIT 0")
        db.execute("SELECT answer_id,system_profile FROM comparison_receipts LIMIT 0")
        db.execute("SELECT answer_id,kind FROM mind_checks LIMIT 0")
        db.execute("SELECT candidate_id,evidence_id,prompt_id,answer_id,correction_id FROM habit_basis LIMIT 0")
        row = db.execute("SELECT launches,created_utc,last_launch_utc FROM app_state WHERE id=1").fetchone()
        if row is None:
            raise StorageError("Missing application state.")
        return {"schema": VERSION, "launches": row[0], "created_utc": row[1], "last_launch_utc": row[2]}

    def initialize(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        existing = self.path.exists()
        if existing and self.path.stat().st_size == 0:
            raise StorageError("Empty database file. Inspect it before recovery.")
        with self._connect("rw" if existing else "rwc") as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                version = self._version(db, fresh=not existing)
                if existing:
                    self._check(db)
                    if version < VERSION:
                        self.backup()
                for index in range(version, VERSION):
                    for statement in MIGRATIONS[index]:
                        db.execute(statement)
                    if MIGRATIONS[index] is RETRIEVAL_MIGRATION:
                        index_existing(db)
                    if MIGRATIONS[index] is SCOPE_REPAIR_MIGRATION:
                        repair_fiction_scope(db)
                    if MIGRATIONS[index] is CHECKPOINT_MIGRATION:
                        backfill_checkpoints(db)
                    db.execute(f"PRAGMA user_version={index + 1}")
                if not existing:
                    db.execute(f"PRAGMA application_id={APP_ID}")
                self._state(db)
                db.execute("SAVEPOINT repair_history_index")
                try:
                    repair_pending(db)
                except (ValueError, TypeError, sqlite3.Error) as exc:
                    db.execute("ROLLBACK TO repair_history_index")
                    print("Local history repair deferred: " + type(exc).__name__, file=sys.stderr)
                finally:
                    db.execute("RELEASE repair_history_index")
                if version < VERSION:
                    self._check(db)
                db.commit()
            except BaseException:
                db.rollback()
                raise

    def inspect(self):
        with self._connect() as db:
            if self._version(db) != VERSION:
                raise StorageError("Migration required.")
            self._check(db)
            return self._state(db)

    def status(self):
        # A lightweight health probe, never return setting values or absolute paths.
        with self._connect() as db:
            if self._version(db) != VERSION:
                raise StorageError("Migration required.")
            return self._state(db)

    @contextmanager
    def _write(self):
        with self._connect("rw") as db:
            with db:
                db.execute("BEGIN IMMEDIATE")
                if self._version(db) != VERSION:
                    raise StorageError("Migration required.")
                yield db

    def record_launch(self):
        with self._write() as db:
            if db.execute("UPDATE app_state SET launches=launches+1,last_launch_utc=? WHERE id=1",
                          (utc_now(),)).rowcount != 1:
                raise StorageError("Missing application state.")

    def set_setting(self, key: str, value):
        if not isinstance(key, str) or not key.strip() or len(key) > 128:
            raise ValueError("Invalid setting key.")
        payload = json.dumps(value, ensure_ascii=False, allow_nan=False)
        with self._write() as db:
            db.execute("""INSERT INTO settings(key,value_json,updated_utc) VALUES(?,?,?)
                ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json,
                updated_utc=excluded.updated_utc""", (key, payload, utc_now()))

    def get_setting(self, key: str, default=None):
        with self._connect() as db:
            if self._version(db) != VERSION:
                raise StorageError("Migration required.")
            row = db.execute("SELECT value_json FROM settings WHERE key=?", (key,)).fetchone()
            return json.loads(row[0]) if row else default

    def backup(self) -> Path:
        directory = self.path.parent / "backups"
        directory.mkdir(exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        dest = directory / f"tenmiyuka-{stamp}-{uuid4().hex[:8]}.sqlite3"
        temp = dest.with_suffix(".tmp")
        try:
            with self._connect() as source, closing(sqlite3.connect(temp)) as target:
                self._version(source)
                source.backup(target)
                self._check(target)
                self._version(target)
            temp.replace(dest)
            return dest
        finally:
            temp.unlink(missing_ok=True)

    def conversations(self):
        with self._connect() as db:
            return [{"id": cid, "title": title} for cid, title in db.execute(
                "SELECT id,title FROM conversations ORDER BY updated_utc DESC,rowid DESC")]

    def messages(self, cid, limit=None, *, include_ids=False, include_dates=False):
        with self._connect() as db:
            if not db.execute("SELECT 1 FROM conversations WHERE id=?", (cid,)).fetchone():
                raise KeyError("Unknown conversation")
            rows = db.execute("""SELECT role,content,model,id,created_utc FROM messages WHERE conversation_id=?
                               ORDER BY id DESC LIMIT ?""", (cid, limit or -1)).fetchall()
            return [dict({"role": role, "content": content, "model": model}, **({"messageId": mid} if include_ids else {}), **({"createdAt": dt} if include_dates else {})) for role,content,model,mid,dt in reversed(rows)]

    def model_input_messages(self,cid,limit=20):
        """A previous source-assisted turn is a boundary, not permission to
        re-send its website material to normal chat or reuse it as assistant advice."""
        with self._connect() as con:
            if not con.execute("SELECT 1 FROM conversations WHERE id=?",(cid,)).fetchone():raise KeyError(cid)
            rows=con.execute("""SELECT role,content,model FROM messages WHERE conversation_id=? AND id>(
                    SELECT coalesce(max(a.id),0) FROM world_dispatch w JOIN chat_requests r USING(request_id)
                    JOIN messages a ON r.answer_id=a.id WHERE a.conversation_id=?)
                    ORDER BY id DESC LIMIT ?""",(cid,cid,limit)).fetchall()
        return [dict(role=role,content=text,model=model) for role,text,model in reversed(rows)]

    @staticmethod
    def _research_flags(con,cid,rows):
        ids=[r['messageId'] for r in rows if r.get('role')=='assistant' and 'messageId' in r]
        if ids:
            byid={i:dict(sourceCount=n,provider=p) for i,n,p in con.execute(
                'SELECT answer_id,source_count,provider FROM world_receipts WHERE cid=? AND answer_id IN ('+','.join('?'*len(ids))+')',(cid,*ids))}
            for r in rows:
                if r.get('messageId') in byid:r['worldResearch']=byid[r['messageId']]

    def world_receipt(self,cid,mid,*,feedback=None,note='',secret=None):
        """The exact frozen evidence that was sent; never look up current web
        pages or promote the reader's verdict to externally established truth."""
        with (self._write() if feedback is not None else self._connect()) as con:
            row=con.execute("""SELECT r.dispatch_digest,r.provider,r.destination,r.query,r.evidence,r.sources_json,
                  r.feedback,r.note,a.model,u.content,a.content FROM world_receipts r JOIN messages a ON a.id=r.answer_id
                  AND a.conversation_id=r.cid JOIN messages u ON u.id=r.prompt_id AND u.conversation_id=r.cid
                  JOIN world_dispatch w ON w.digest=r.dispatch_digest JOIN chat_requests c ON c.request_id=w.request_id
                  AND c.answer_id=a.id AND c.status='complete' WHERE r.cid=? AND r.answer_id=?""",(cid,mid)).fetchone()
            if not row or secret and any(secret in x for x in row[1:] if isinstance(x,str)):raise KeyError(mid)
            digest,provider,destination,q,evidence,sources,old,old_note,model,question,_=row
            if feedback is not None:
                con.execute('UPDATE world_receipts SET feedback=?,note=? WHERE answer_id=? AND cid=?',(feedback,note,mid,cid))
                old,old_note=feedback,note
            items=json.loads(sources)
            return dict(receipt=dict(conversationId=cid,messageId=mid,model=model,question=question,
                provider=provider,destination=destination,query=q,sources=items,sourceIds=[x['id'] for x in items],
                text=evidence,digest=digest,feedback=dict(status=old,note=old_note)))

    def world_lessons(self,provider,model):
        """Counts are user evaluations of entire answers, not ratings of each
        cited source. Reopening or retracting a judgment immediately changes the view."""
        with self._connect() as con:
            counts=dict(con.execute("""SELECT w.feedback,count(*) FROM world_receipts w
              JOIN messages m ON m.id=w.answer_id WHERE w.provider=? AND m.model=? AND w.feedback!='unchecked'
              GROUP BY w.feedback""",(provider,model)))
        n=sum(counts.values())
        return dict(reviewed=n,counts={k:counts.get(k,0) for k in ('supported','incorrect','uncertain')},
                    guidance=('В двух или более ответах с этим поиском и моделью вы отметили ошибку. Перед следующим ответом сопоставьте утверждение с независимым источником.'
                        if counts.get('incorrect',0)>=2 else 'Есть отмеченная неопределённость. Проверьте первоисточник, прежде чем полагаться на вывод.'
                        if counts.get('uncertain',0)>0 else ''),modelTrained=False)

    # The only stored bookmark fields are the foreign keys. Do not copy prose or
    # create any memory, feedback, vector, lesson or request on a bookmark tap.
    _SCENE_SOURCE = """ JOIN messages a ON a.id=h.answer_id AND a.conversation_id=h.cid AND a.role='assistant'
        JOIN messages u ON u.id=h.user_id AND u.conversation_id=h.cid AND u.role='user' AND u.model=a.model
        AND u.id=(SELECT max(p.id) FROM messages p WHERE p.conversation_id=h.cid AND p.id<a.id)
        JOIN conversations c ON c.id=h.cid """
    _SCENE_FIELDS = """h.answer_id,h.cid,c.title,u.content,a.content,
        EXISTS(SELECT 1 FROM history_pair_index old JOIN messages oa ON oa.id=old.answer_id AND oa.model=a.model
            WHERE old.answer_id=(SELECT max(prev.id) FROM messages prev WHERE prev.conversation_id=h.cid AND prev.id<u.id)
              AND old.fiction=1 AND old.cid=h.cid)"""

    # Reader's explicit author slate, not a quoted example or an instruction
    # merely containing the word "сцена". Require the entire prompt to match.
    _SCENE_SLATE = re.compile(
        r"сцена[ \t]*[:：][ \t]*(?:в саду|в библиотеке|в тронном зале|в кузне|в покоях|на площади|в деревне)[.!]?"
        r"(?:[ \t]*\r?\n[ \t]*(?:время сцены|время в сцене)[ \t]*[:：][ \t]*"
        r"(?:утро|день|вечер|ночь|рассвет|закат|(?:[01]\d|2[0-3]):[0-5]\d)[.!]?)?", re.I)

    @staticmethod
    def _scene_visible(row, secret):
        from local_retrieval import _private, fiction_text
        from dialogue_context import _scene_follow, _user_cue, scene_intent
        _,_,title,user,answer,previous=row[:6]
        if any(_private(value,secret) for value in (title,user,answer)): return False
        mode=scene_intent(user)
        if mode=="stop": return False
        # A model spontaneously narrating on an ordinary question isn't a
        # user-authored scene. A clear continuation must follow a fictional pair.
        return (mode=="start" or bool(Database._SCENE_SLATE.fullmatch(user.strip())) or fiction_text(user) or
                previous and _scene_follow(_user_cue(user)) and _user_cue(user) not in {"да","нет","угу","ну"})

    @classmethod
    def _scene_flags(cls, db, cid, messages, secret):
        ids=[m["messageId"] for m in messages if m["role"]=="assistant" and "messageId" in m]
        if not ids: return
        sql=("SELECT "+cls._SCENE_FIELDS+", b.answer_id FROM history_pair_index h "+cls._SCENE_SOURCE+
             " LEFT JOIN scene_bookmarks b ON b.answer_id=h.answer_id AND b.cid=h.cid WHERE h.fiction=1 AND h.cid=? AND h.answer_id IN ("+
             ",".join("?" for _ in ids)+")")
        flags={row[0]:row[6] is not None for row in db.execute(sql,(cid,*ids)) if cls._scene_visible(row,secret)}
        for m in messages:
            if m.get("messageId") in flags:
                m.update(sceneBookmarkable=True,sceneBookmarked=flags[m["messageId"]])

    def scene_bookmark(self,cid,mid,marked,secret=None):
        with self._write() as db:
            if marked:
                sql="SELECT "+self._SCENE_FIELDS+" FROM history_pair_index h "+self._SCENE_SOURCE+" WHERE h.answer_id=? AND h.cid=? AND h.fiction=1"
                row=db.execute(sql,(mid,cid)).fetchone()
                if not row or not self._scene_visible(row,secret):raise KeyError("Unknown scene")
                db.execute("INSERT INTO scene_bookmarks(answer_id,cid) VALUES (?,?) ON CONFLICT(answer_id) DO NOTHING",(mid,cid))
            else:
                db.execute("DELETE FROM scene_bookmarks WHERE answer_id=? AND cid=?",(mid,cid))
        return {"conversationId":cid,"messageId":mid,"marked":marked}

    def scene_bookmarks(self,cid,limit,before=None,secret=None):
        # Keyset scan with a cap even where titles have become private. A page
        # may be empty but still supply a cursor past the discarded rows.
        scan=max(32,limit*2)
        args=[]; clauses=["h.fiction=1"]
        if cid:clauses.append("b.cid=?");args.append(cid)
        if before is not None:clauses.append("b.answer_id<?");args.append(before)
        sql=("SELECT "+self._SCENE_FIELDS+" FROM scene_bookmarks b JOIN history_pair_index h ON h.answer_id=b.answer_id AND h.cid=b.cid "+
             self._SCENE_SOURCE+" WHERE "+" AND ".join(clauses)+" ORDER BY b.answer_id DESC LIMIT ?")
        with self._connect() as db:
            rows=db.execute(sql,(*args,scan+1)).fetchall()
        entries=[];cursor=None;more=False
        for row in rows[:scan]:
            if self._scene_visible(row,secret):
                if len(entries)==limit:
                    more=True;break
                aid,tid,title,_,answer,_=row
                line=answer.strip().split("\n",1)[0].strip()
                entries.append({"conversationId":tid,"messageId":aid,"title":title,"sceneTitle":line[:72]+("…" if len(line)>72 else "")})
            cursor=row[0]
        more=more or len(rows)>scan
        return {"entries":entries,"more":more,"nextBeforeId":cursor if more else None}

    def history_page(self, cid, limit, *, before=None, after=None, around=None, include_ids=False, include_dates=False, scene_marks=False, letter_marks=False, secret=None):
        """Stable keyset windows. A source from another thread never resolves here."""
        with self._connect() as db:
            db.execute("BEGIN")
            if not db.execute("SELECT 1 FROM conversations WHERE id=?",(cid,)).fetchone():
                raise KeyError("Unknown conversation")
            select = "SELECT id,role,content,model,created_utc FROM messages WHERE conversation_id=?"
            if around is not None:
                if not db.execute(select+" AND id=?",(cid,around)).fetchone():
                    raise KeyError("Unknown source")
                bottom = db.execute(select+" AND id<? ORDER BY id DESC LIMIT ?",(cid,around,limit//2)).fetchall()
                rows = bottom[::-1]+db.execute(select+" AND id>=? ORDER BY id LIMIT ?",(cid,around,limit-len(bottom))).fetchall()
            elif after is not None:
                rows = db.execute(select+" AND id>? ORDER BY id LIMIT ?",(cid,after,limit)).fetchall()
            elif before is not None:
                rows = db.execute(select+" AND id<? ORDER BY id DESC LIMIT ?",(cid,before,limit)).fetchall()[::-1]
            else:
                rows = db.execute(select+" ORDER BY id DESC LIMIT ?",(cid,limit)).fetchall()[::-1]
            older = rows[0][0] if rows and db.execute("SELECT 1 FROM messages WHERE conversation_id=? AND id<? LIMIT 1",(cid,rows[0][0])).fetchone() else None
            newer = rows[-1][0] if rows and db.execute("SELECT 1 FROM messages WHERE conversation_id=? AND id>? LIMIT 1",(cid,rows[-1][0])).fetchone() else None
            entries=[dict(role=r,content=c,model=m,**({"messageId":i} if include_ids else {}),**({"createdAt":dt} if include_dates else {})) for i,r,c,m,dt in rows]
            if include_ids:self._research_flags(db,cid,entries)
            if scene_marks and include_ids:self._scene_flags(db,cid,entries,secret)
            if letter_marks and include_ids:queen_letters.flags(db,cid,entries,secret)
            return {"messages":entries,"hasMore":older is not None,"nextBeforeId":older,"nextAfterId":newer}

    def request_turn(self, rid, *, scene_marks=False,letter_marks=False,include_dates=False,secret=None):
        """Exact pair for this durable request, even after later turns and restarts."""
        with self._connect() as db:
            db.execute("BEGIN")
            rows=db.execute("""SELECT m.id,m.role,m.content,m.model,m.conversation_id,m.created_utc FROM chat_requests r
                JOIN messages a ON a.id=r.answer_id JOIN messages m ON m.conversation_id=a.conversation_id
                AND m.id<=a.id WHERE r.request_id=? AND r.status='complete'
                ORDER BY m.id DESC LIMIT 3""",(rid,)).fetchall()
            if len(rows)<2 or rows[0][1]!="assistant" or rows[1][1]!="user": return None
            def entry(row):
                return {"messageId":row[0],"role":row[1],"content":row[2],"model":row[3],**({"createdAt":row[5]} if include_dates else {})}
            assistant=entry(rows[0])
            self._research_flags(db,rows[0][4],[assistant])
            if scene_marks:self._scene_flags(db,rows[0][4],[assistant],secret)
            if letter_marks:queen_letters.flags(db,rows[0][4],[assistant],secret)
            return {"assistant":assistant,"user":entry(rows[1]),"previousId":rows[2][0] if len(rows)>2 else None}

    def chat_position(self,cid):
        # Reading UI state is not a memory lookup and never fetches message prose.
        with self._connect() as con:
            row=con.execute("SELECT message_id,offset_px FROM chat_positions WHERE cid=?",(cid,)).fetchone()
        return None if row is None else dict(messageId=row[0],offset=row[1],latest=row[0] is None)

    def recent_chat_position(self):
        with self._connect() as con:
            row=con.execute("SELECT cid FROM chat_positions ORDER BY opened_utc DESC,rowid DESC LIMIT 1").fetchone()
        return row[0] if row else None

    def save_chat_position(self,cid,mid,offset):
        with self._write() as con:
            if not con.execute("SELECT 1 FROM conversations WHERE id=?",(cid,)).fetchone():raise KeyError(cid)
            if mid is not None and not con.execute("SELECT 1 FROM messages WHERE conversation_id=? AND id=?",(cid,mid)).fetchone():
                raise KeyError(mid)
            con.execute("""INSERT INTO chat_positions(cid,message_id,offset_px,opened_utc) VALUES(?,?,?,?)
                ON CONFLICT(cid) DO UPDATE SET message_id=excluded.message_id,offset_px=excluded.offset_px,opened_utc=excluded.opened_utc""",
                (cid,mid,offset,datetime.now(timezone.utc).isoformat(timespec="microseconds")))
        return dict(messageId=mid,offset=offset,latest=mid is None)

    def last_message_time(self, cid):
        """One local timestamp for already-selected conversation continuity."""
        with self._connect() as db:
            row = db.execute("SELECT created_utc FROM messages WHERE conversation_id=? ORDER BY id DESC LIMIT 1", (cid,)).fetchone()
            return row[0] if row else None

    def reserve_request(self, rid, fingerprint, owner, *,world_digest=None):
        """Only the transaction that creates this row may invoke the provider."""
        with self._write() as db:
            inserted=db.execute("""INSERT INTO chat_requests(request_id,fingerprint,owner,status)
                VALUES(?,?,?,'pending') ON CONFLICT(request_id) DO NOTHING""",
                (rid, fingerprint, owner)).rowcount == 1
            if inserted and world_digest:
                if not db.execute("INSERT INTO world_dispatch(digest,request_id) VALUES(?,?) ON CONFLICT(digest) DO NOTHING",(world_digest,rid)).rowcount:
                    raise ValueError("world-approval-already-used")
            return inserted

    def request_record(self, rid):
        with self._connect() as db:
            return db.execute("""SELECT r.fingerprint,r.owner,r.status,m.conversation_id,m.content,r.rejection_code
                FROM chat_requests r LEFT JOIN messages m ON m.id=r.answer_id
                WHERE r.request_id=?""", (rid,)).fetchone()

    def mark_unknown(self, rid, owner, rejection_code=None):
        with self._write() as db:
            db.execute("""UPDATE chat_requests SET status='unknown',rejection_code=?
                          WHERE request_id=? AND owner=? AND status='pending'""", (rejection_code,rid,owner))

    def append_turn(self, cid, text, answer, model, *, request_id=None, owner=None, secret=None, lesson_refs=(), letter_reply=None, comparison_profile=None,world=None,reasoning_kind=None):
        now = utc_now()
        with self._write() as db:
            previous = None
            if cid:
                row = db.execute("SELECT id,content,role FROM messages WHERE conversation_id=? ORDER BY id DESC LIMIT 1", (cid,)).fetchone()
                if row and row[2] == "assistant":
                    # Historical schema migration fixtures have no research
                    # dispatch table; those earlier replies were ordinary chat.
                    has_world = db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='world_dispatch'").fetchone()
                    is_world = has_world and db.execute(
                        "SELECT 1 FROM world_dispatch w JOIN chat_requests r USING(request_id) WHERE r.answer_id=?",(row[0],)).fetchone()
                    if not is_world:
                        previous = (row[0], row[1])
                if not db.execute("UPDATE conversations SET updated_utc=? WHERE id=?", (now, cid)).rowcount:
                    raise KeyError("Unknown conversation")
            else:
                cid = uuid4().hex
                db.execute("INSERT INTO conversations VALUES (?,?,?)", (cid, " ".join(text.split())[:64], now))
            insert = "INSERT INTO messages(conversation_id,role,content,model,created_utc) VALUES(?,?,?,?,?)"
            user_id = db.execute(insert, (cid, "user", text, model, now)).lastrowid
            answer_id = db.execute(insert, (cid, "assistant", answer, model, now)).lastrowid
            if world is not None:
                if request_id is None:raise StorageError("Missing world request.")
                db.execute("""INSERT INTO world_receipts(answer_id,prompt_id,cid,dispatch_digest,provider,destination,query,
                            sources_json,evidence,source_count) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                            (answer_id,user_id,cid,world['digest'],world['provider'],world['destination'],world['query'],
                             json.dumps(world['sources'],ensure_ascii=False),world['text'],len(world['sources'])))
            else:
                # A local rule failure must not discard a successful provider result.
                # Roll only suggestions back; keep the two original messages and durable request.
                db.execute("SAVEPOINT experience_turn")
                try:
                    record_turn(db, cid, user_id, answer_id, text, answer, previous, secret=secret)
                except (ValueError, TypeError, sqlite3.Error) as exc:
                    db.execute("ROLLBACK TO experience_turn")
                    print("Local experience not recorded: " + type(exc).__name__, file=sys.stderr)
                finally:
                    db.execute("RELEASE experience_turn")
                # Track only explicitly attached, current lesson versions. Trial
                # bookkeeping must not discard a successful response or cause retry.
                db.execute("SAVEPOINT lesson_trial_turn")
                try:
                    record_trials(db,cid,user_id,answer_id,text,answer,previous,lesson_refs=lesson_refs,secret=secret,comparison_profile=comparison_profile)
                except (ValueError,TypeError,sqlite3.Error) as exc:
                    db.execute("ROLLBACK TO lesson_trial_turn")
                    print("Local lesson receipt not recorded: " + type(exc).__name__, file=sys.stderr)
                finally:
                    db.execute("RELEASE lesson_trial_turn")
                # Record only checks actually included with the committed send.
                # Historical appends and replay never generate a receipt.
                if reasoning_kind is not None and request_id is not None:
                    db.execute("SAVEPOINT mind_check_turn")
                    try:
                        from mind_journal import record
                        record(db,cid,user_id,answer_id,text,answer,model,reasoning_kind,secret)
                    except (ValueError,TypeError,sqlite3.Error) as exc:
                        db.execute("ROLLBACK TO mind_check_turn")
                        print("Local reasoning receipt not recorded: "+type(exc).__name__,file=sys.stderr)
                    finally:
                        db.execute("RELEASE mind_check_turn")
                # Indexing is local and derived: failure cannot erase a model response.
                db.execute("SAVEPOINT history_index_turn")
                try:
                    index_pair(db, cid, user_id, answer_id, text, answer, secret=secret)
                except (ValueError, TypeError, sqlite3.Error) as exc:
                    db.execute("ROLLBACK TO history_index_turn")
                    try:
                        mark_index_pending(db, user_id, answer_id)
                    except sqlite3.Error as repair_error:
                        print("Local history repair not queued: " + type(repair_error).__name__, file=sys.stderr)
                    print("Local history not indexed: " + type(exc).__name__, file=sys.stderr)
                finally:
                    db.execute("RELEASE history_index_turn")
                # A checkpoint is derived from completed messages, not a second answer.
                db.execute("SAVEPOINT scene_checkpoint_turn")
                try:
                    record_checkpoint(db,cid,user_id,answer_id,text,answer,secret=secret)
                except (ValueError,TypeError,sqlite3.Error) as exc:
                    db.execute("ROLLBACK TO scene_checkpoint_turn")
                    db.execute("DELETE FROM scene_checkpoints WHERE cid=?",(cid,))
                    print("Local scene checkpoint not recorded: " + type(exc).__name__, file=sys.stderr)
                finally:
                    db.execute("RELEASE scene_checkpoint_turn")
            if request_id is not None:
                if db.execute("""UPDATE chat_requests SET status='complete', answer_id=?
                    WHERE request_id=? AND owner=? AND status='pending'""",
                    (answer_id, request_id, owner)).rowcount != 1:
                    raise StorageError("Lost local request reservation.")
                try:
                    if world is None:queen_letters.record(db,cid,user_id,answer_id,text,answer,secret=secret,reply=letter_reply)
                except (ValueError,TypeError,sqlite3.Error) as exc:
                    # Do not discard a committed literary answer over a reading badge.
                    print("Local letter not marked: " + type(exc).__name__, file=sys.stderr)
        return cid

    def delete_conversation(self, cid):
        with self._write() as db:
            db.execute("DELETE FROM conversations WHERE id=?", (cid,))
