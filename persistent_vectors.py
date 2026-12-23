"""Explicit local embedding index. Nothing here schedules or downloads anything."""
import hashlib
import heapq
import json
import math
import re
import struct
import threading

import semantic_embeddings as sem
from local_retrieval import _private, fiction_text

WIDTH=384
# Character windows with overlap, stepped independently for each speaker: no
# transfer of a quote between speakers and no silently missing message tail.
SPAN=192
STRIDE=160
STEP=12
SOURCE_LIMIT=8
PACK=struct.Struct("<384f")
MODEL_KEY=hashlib.sha256(json.dumps([sem.MODEL,sem.REVISION,sem.ASSETS,WIDTH,SPAN,STRIDE,"v1-mean128-sentence-landmarks"],
                                    sort_keys=True).encode()).hexdigest()
_BUILD=threading.Lock()

VECTOR_MIGRATION=(
    """CREATE TABLE vector_sources(
        id INTEGER PRIMARY KEY,
        note_id TEXT UNIQUE REFERENCES memory_notes(id) ON DELETE CASCADE,
        answer_id INTEGER UNIQUE REFERENCES history_pair_index(answer_id) ON DELETE CASCADE,
        model TEXT NOT NULL, digest BLOB NOT NULL CHECK(length(digest)=32),
        scope INTEGER NOT NULL CHECK(scope IN (0,1,2)),
        state TEXT NOT NULL CHECK(state IN ('partial','done','skipped')),
        next_chunk INTEGER NOT NULL CHECK(next_chunk>=0),
        CHECK((note_id IS NULL)<>(answer_id IS NULL))
    )""",
    """CREATE TABLE vector_chunks(
        source_id INTEGER NOT NULL REFERENCES vector_sources(id) ON DELETE CASCADE,
        seq INTEGER NOT NULL,part INTEGER NOT NULL,offset INTEGER NOT NULL,
        vector BLOB NOT NULL CHECK(length(vector)=1536),
        checksum BLOB NOT NULL CHECK(length(checksum)=32),
        PRIMARY KEY(source_id,seq)
    ) WITHOUT ROWID""",
    "CREATE INDEX vector_lookup ON vector_sources(model,state,scope)",
    """CREATE TRIGGER vector_evidence_lost AFTER INSERT ON memory_versions WHEN NEW.source_lost=1 BEGIN
        DELETE FROM vector_sources WHERE note_id=NEW.note_id;
    END""",
    """CREATE TRIGGER vector_note_update AFTER UPDATE OF text,kind,version,source_id ON memory_notes BEGIN
        DELETE FROM vector_sources WHERE note_id=NEW.id;
    END""",
    """CREATE TRIGGER vector_title_update AFTER UPDATE OF title ON conversations
        WHEN OLD.title<>NEW.title BEGIN
        DELETE FROM vector_sources WHERE note_id IN (SELECT id FROM memory_notes WHERE source_id=NEW.id)
          OR answer_id IN (SELECT answer_id FROM history_pair_index WHERE cid=NEW.id);
    END""",
    """CREATE TRIGGER vector_evidence_removed AFTER DELETE ON experience_sources BEGIN
        DELETE FROM vector_sources WHERE note_id IN (SELECT e.memory_id FROM experience_candidates e WHERE e.id=OLD.candidate_id);
    END""",
    """CREATE TRIGGER vector_observation_removed AFTER DELETE ON experience_candidates WHEN OLD.memory_id IS NOT NULL BEGIN
        DELETE FROM vector_sources WHERE note_id=OLD.memory_id;
    END""",
    """CREATE TRIGGER vector_observation_status AFTER UPDATE OF status,superseded,closed,memory_id,note_version
        ON experience_candidates BEGIN DELETE FROM vector_sources WHERE note_id IN (OLD.memory_id,NEW.memory_id);
    END""",
    """CREATE TRIGGER vector_index_update AFTER UPDATE ON history_pair_index BEGIN
        DELETE FROM vector_sources WHERE answer_id=OLD.answer_id;
    END""",
)

# Used by both lexical and semantic automatic recall, never by the owner's
# unfiltered local memory browser. Only an exact *current* learned version
# claims historical evidence. A subsequent manual edit is a new author entry.
_NOTE_SOURCE="""NOT EXISTS (SELECT 1 FROM experience_candidates e WHERE e.memory_id=n.id
    AND e.note_version=n.version AND (
      e.status<>'accepted' OR e.superseded=1 OR ({invalid_text}) OR e.cid IS NOT n.source_id
      OR NOT EXISTS (SELECT 1 FROM experience_sources x JOIN messages m ON m.id=x.message_id
        WHERE x.candidate_id=e.id AND m.conversation_id=e.cid AND m.id=e.message_id
          AND trim(m.content,char(9,10,13,32))=e.quote
          AND m.role=CASE WHEN e.kind='promise' THEN 'assistant' ELSE 'user' END)
      OR (e.detail='scene-tradition' AND NOT EXISTS (
          SELECT 1 FROM experience_candidates b JOIN memory_notes origin ON origin.id=e.target_id
              AND origin.version=e.target_version AND b.memory_id=origin.id AND b.note_version=origin.version
              AND origin.text=b.text AND origin.source_id=b.cid
          JOIN experience_sources bx ON bx.candidate_id=b.id AND bx.message_id=b.message_id
          JOIN messages bm ON bm.id=b.message_id AND bm.conversation_id=b.cid AND bm.role='user'
              AND trim(bm.content,char(9,10,13,32))=b.quote
          WHERE b.message_id=e.prior_id AND b.cid=e.cid AND b.detail='scene' AND b.status='accepted'
              AND b.closed=0 AND b.superseded=0))
      OR (e.prior_quote IS NOT NULL AND NOT EXISTS (SELECT 1 FROM messages p
           WHERE p.id=e.prior_id AND p.conversation_id=e.cid AND p.content=e.prior_quote))))
    AND NOT EXISTS (SELECT 1 FROM memory_versions v WHERE v.note_id=n.id AND v.version=n.version
      AND v.source_lost=1 AND v.seq=(SELECT max(last.seq) FROM memory_versions last WHERE last.note_id=n.id))
    AND NOT (n.source_id IS NULL AND EXISTS (SELECT 1 FROM memory_versions b WHERE b.note_id=n.id
      AND b.version=n.version AND b.action='baseline') AND (n.text LIKE 'Пользователь о предпочтении:%'
      OR n.text LIKE 'Пользователь сообщил%' OR n.text LIKE 'Художественный вкус Тэнмиюки%' OR n.text LIKE 'Вымышленное событие%'
      OR n.text LIKE 'Важный момент со слов пользователя:%' OR n.text LIKE 'Отзыв на конкретный ответ:%'
      OR n.text LIKE 'Пользователь назвал%' OR n.text LIKE 'Пользователь отметил%' OR n.text LIKE 'Тэнмиюка обещала%'
      OR n.text LIKE 'Открытая тема разговора,%' OR n.text LIKE 'Закрыто пользователем (%'))"""
_ACTIVE=_NOTE_SOURCE.format(invalid_text="e.closed=1 OR e.text<>n.text")
# For a deliberate manual selection the *current explicitly closed* note may
# still be quoted, including its non-execution label. An old open version or
# an edited/lost source is never substituted for what the person previewed.
SENDABLE_NOTE=_NOTE_SOURCE.format(invalid_text="n.text<>CASE WHEN e.closed=1 THEN ?||e.text ELSE e.text END")
_PENDING="""SELECT n.id FROM memory_notes n LEFT JOIN vector_sources v ON v.note_id=n.id WHERE """+_ACTIVE+"""
    AND (v.id IS NULL OR v.model<>? OR v.state='partial') ORDER BY n.rowid LIMIT ?"""
_PENDING_PAIR="""SELECT h.answer_id FROM history_pair_index h LEFT JOIN vector_sources v ON v.answer_id=h.answer_id
    WHERE v.id IS NULL OR v.model<>? OR v.state='partial' ORDER BY h.answer_id LIMIT ?"""


def stamp(parts):
    return hashlib.sha256(json.dumps(list(parts),ensure_ascii=True,separators=(",",":")).encode("ascii")).digest()


def _load(con,kind,key):
    from conversation_recall import _PAIR
    from memory import _SELECT
    if kind=="note":
        row=con.execute(_SELECT+" WHERE n.id=? AND "+_ACTIVE,(key,)).fetchone()
        if row is None:return None
        text=row[3]
        scope=(2 if text.startswith("Художественный вкус Тэнмиюки (не факт о хозяине):")
               else int(fiction_text(text)))
        return stamp(row),[(0,text)],row[5] or "",scope
    row=con.execute(_PAIR+" AND a.id=?",(key,)).fetchone()
    flags=con.execute("SELECT user_id,cid,fiction FROM history_pair_index WHERE answer_id=?",(key,)).fetchone()
    if not flags or not row or (flags[0],flags[1])!=(row[1],row[0]): return None
    return stamp(row),[(1,row[4]),(2,row[5])],row[3] or "",flags[2]


def _windows(parts):
    for part,text in parts:
        seen=set()
        # Gapless coverage. Repeated identical snippets within one speaker are
        # represented once, with a pointer to a literal occurrence.
        for i in range(0,len(text),STRIDE):
            chunk=text[i:i+SPAN]
            if chunk not in seen:
                yield part,i,chunk
                seen.add(chunk)
            if i+SPAN>=len(text): break
        if len(text)<=SPAN: continue
        # A rare short fact at the end of many unrelated sentences can be
        # diluted by a pooled paragraph. Also index one complete meaningful
        # sentence per stride bucket without taking unbounded extra vectors.
        landmarks={}
        for m in re.finditer(r"[^.!?;\n]+[.!?;]?",text):
            phrase=m[0].strip()
            if 24<=len(phrase)<=SPAN and phrase not in seen:
                start=m.start()+len(m[0])-len(m[0].lstrip())
                bucket=start//STRIDE
                if bucket not in landmarks or len(phrase)>len(landmarks[bucket][1]):
                    landmarks[bucket]=(start,phrase)
        for start,phrase in landmarks.values():
            if phrase not in seen:
                seen.add(phrase)
                yield part,start,phrase


def _pack(vector):
    try:
        if len(vector)!=WIDTH:return None
        values=tuple(map(float,vector))
        norm=sum(x*x for x in values)
        return PACK.pack(*values) if math.isfinite(norm) and abs(norm-1)<0.015 else None
    except (TypeError,ValueError,OverflowError):
        return None


def _counts(con):
    total=con.execute("SELECT (SELECT count(*) FROM history_pair_index)+(SELECT count(*) FROM memory_notes n WHERE "+_ACTIVE+")").fetchone()[0]
    rows=con.execute("""SELECT v.state,count(*) FROM vector_sources v WHERE v.model=? AND
        (v.note_id IS NULL OR EXISTS (SELECT 1 FROM memory_notes n WHERE n.id=v.note_id AND """+_ACTIVE+""")) GROUP BY v.state""",(MODEL_KEY,))
    counts=dict(rows)
    indexed=counts.get("done",0); skipped=counts.get("skipped",0)
    chunks=con.execute("SELECT count(*) FROM vector_chunks c JOIN vector_sources v ON v.id=c.source_id WHERE v.model=?",(MODEL_KEY,)).fetchone()[0]
    return dict(total=total,indexed=indexed,skipped=skipped,remaining=max(0,total-indexed-skipped),
                chunks=chunks,complete=total==indexed+skipped)


def status(db):
    with db._connect() as con:
        con.execute("BEGIN")
        d=_counts(con)
    return dict(d,modelReady=sem.status(db.path.parent.parent)["state"] in ("available","ready"))


def build_step(db,secret=None):
    """One explicit batch: <=12 vectors / <=8 records. Inference is outside
    the write transaction; the same exact source is re-read before publishing."""
    root=db.path.parent.parent
    if sem.status(root)["state"] not in ("available","ready"):
        return dict(status(db),processedChunks=0,busy=False)
    if not _BUILD.acquire(blocking=False):
        return dict(status(db),processedChunks=0,busy=True)
    try:
        processed=0; busy=False
        with db._connect() as con:
            con.execute("BEGIN")
            jobs=[("note",r[0]) for r in con.execute(_PENDING,(MODEL_KEY,SOURCE_LIMIT))]
            jobs.extend(("pair",r[0]) for r in con.execute(_PENDING_PAIR,(MODEL_KEY,SOURCE_LIMIT-len(jobs))))
        for kind,key in jobs:
            if processed>=STEP: break
            col="note_id" if kind=="note" else "answer_id"
            with db._connect() as con:
                con.execute("BEGIN")
                doc=_load(con,kind,key)
                prev=con.execute(f"SELECT digest,model,next_chunk FROM vector_sources WHERE {col}=?",(key,)).fetchone()
            if doc is None: continue
            digest,parts,title,scope=doc
            start=prev[2] if prev and prev[:2]==(digest,MODEL_KEY) else 0
            safe=not (_private(title,secret) or any(_private(txt,secret) for _,txt in parts))
            windows=list(_windows(parts)) if safe else []
            selected=windows[start:start+STEP-processed]
            values=[]
            if selected:
                vecs=sem.encode_local(root,[txt for _,_,txt in selected])
                if vecs is None or len(vecs)!=len(selected): busy=True;break
                for vec in vecs:
                    b=_pack(vec)
                    if b is None: busy=True;break
                    values.append(b)
                if busy:break
            stored_digest=digest if safe else bytes(32)  # do not even persist a hash of a known secret
            stop=start+len(values)
            state="skipped" if not safe or not windows else ("done" if stop>=len(windows) else "partial")
            with db._write() as con:
                current=_load(con,kind,key)
                if current is None or current[0]!=digest: continue
                cur=con.execute(f"SELECT id,digest,model,next_chunk FROM vector_sources WHERE {col}=?",(key,)).fetchone()
                if cur and (cur[1],cur[2])!=(digest,MODEL_KEY):
                    con.execute("DELETE FROM vector_sources WHERE id=?",(cur[0],));cur=None
                # A concurrent process already moved this source forward.
                if (cur[3] if cur else 0)!=start: continue
                if cur:
                    sid=cur[0]
                    if state=="skipped":con.execute("DELETE FROM vector_chunks WHERE source_id=?",(sid,))
                    con.execute("UPDATE vector_sources SET state=?,next_chunk=?,digest=? WHERE id=?",(state,stop,stored_digest,sid))
                else:
                    sid=con.execute(f"INSERT INTO vector_sources({col},model,digest,scope,state,next_chunk) VALUES(?,?,?,?,?,?)",
                                    (key,MODEL_KEY,stored_digest,scope,state,stop)).lastrowid
                con.executemany("INSERT INTO vector_chunks VALUES(?,?,?,?,?,?)",
                    ((sid,start+i,part,offset,b,hashlib.sha256(b).digest())
                     for i,((part,offset,_),b) in enumerate(zip(selected,values,strict=True))))
                processed+=len(values)
        return dict(status(db),processedChunks=processed,busy=busy)
    finally:
        _BUILD.release()


def search(con,root,kind,query,scopes,*,exclude_cid="",short=False):
    """Best chunks of distinct sources, streaming all built numeric rows. The
    caller must re-read source, compare digest and apply *current* scope/privacy.
    Return None if no completed index: preserve the old recent-candidate path."""
    column="note_id" if kind=="note" else "answer_id"
    sql=f"""SELECT s.{column},s.digest,c.part,c.offset,c.vector,c.checksum
             FROM vector_sources s JOIN vector_chunks c ON c.source_id=s.id """
    args=[MODEL_KEY,*scopes]
    scope_slots=",".join("?" for _ in scopes)
    where=f"WHERE s.model=? AND s.state='done' AND s.{column} IS NOT NULL AND s.scope IN ({scope_slots})"
    if kind=="pair":
        sql+=" JOIN history_pair_index h ON h.answer_id=s.answer_id "
        if exclude_cid: where+=" AND h.cid<>?";args.append(exclude_cid)
        if short: where+=" AND h.previewable=1"
    else:
        sql+=" JOIN memory_notes n ON n.id=s.note_id "
        where+=" AND "+_ACTIVE
    rows=con.execute(sql+where+" ORDER BY s.id,c.seq",args)
    first=rows.fetchone()
    if first is None:return None
    vectors=sem.encode_local(root,[query[:sem.MAX_CHARS]])
    if vectors is None or len(vectors)!=1:return None
    qb=_pack(vectors[0])
    if not qb:return None
    q=PACK.unpack(qb)

    def candidates():
        import itertools
        for key,group in itertools.groupby(itertools.chain((first,),rows),lambda r:r[0]):
            best=None
            for _,digest,part,offset,blob,checksum in group:
                if (not isinstance(blob,bytes) or len(blob)!=PACK.size or not isinstance(checksum,bytes)
                        or hashlib.sha256(blob).digest()!=checksum):
                    continue
                v=PACK.unpack(blob)
                sc=sum(a*b for a,b in zip(q,v))
                if math.isfinite(sc) and sem.MIN_SCORE<=sc<=1.015 and (best is None or sc>best[0]):
                    best=(sc,key,digest,part,offset)
            if best:yield best
    return heapq.nlargest(48,candidates())
