"""One local, incremental checkpoint per fictional scene/thread, never automatic cloud memory."""
from __future__ import annotations

import hashlib
import hmac
import json
import re
from uuid import uuid4

from cloudru import ChatError
import scene_continuity as stage

CHECKPOINT_MIGRATION = (
    """CREATE TABLE scene_checkpoints (
        cid TEXT PRIMARY KEY NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
        first_id INTEGER NOT NULL CHECK(first_id>0), last_id INTEGER NOT NULL CHECK(last_id>first_id),
        turn_count INTEGER NOT NULL CHECK(turn_count>0), version INTEGER NOT NULL CHECK(version>0),
        epoch TEXT NOT NULL, state_json TEXT NOT NULL CHECK(length(state_json)<=6400),
        events_json TEXT NOT NULL CHECK(length(events_json)<=960))""",
    # Even edits to an intermediate pair can invalidate an anchor. Do not retain
    # stale derived text or trust last_id alone, nor rescan an entire history on send.
    """CREATE TRIGGER invalidate_scene_edit AFTER UPDATE OF content,role,id,conversation_id ON messages BEGIN
       DELETE FROM scene_checkpoints WHERE (cid=OLD.conversation_id AND OLD.id BETWEEN first_id AND last_id)
                                    OR (cid=NEW.conversation_id AND NEW.id BETWEEN first_id AND last_id); END""",
    """CREATE TRIGGER invalidate_scene_delete AFTER DELETE ON messages BEGIN
       DELETE FROM scene_checkpoints WHERE cid=OLD.conversation_id AND OLD.id BETWEEN first_id AND last_id; END""",
    """CREATE TRIGGER invalidate_scene_insert AFTER INSERT ON messages BEGIN
       DELETE FROM scene_checkpoints WHERE cid=NEW.conversation_id AND NEW.id BETWEEN first_id AND last_id; END""",
)
_SELECT = "SELECT first_id,last_id,turn_count,version,epoch,state_json,events_json FROM scene_checkpoints WHERE cid=?"
_ID = re.compile(r"[0-9a-f]{32}")
_DIGEST = re.compile(r"[0-9a-f]{64}")
_RECALL = re.compile(r"(?:напомни|вспомни|перескажи) (?:нашу |эту |длинную )?сцену|"
                     r"что (?:мы делали|было|произошло) в (?:этой|нашей|прошлой) сцене|"
                     r"(?:покажи|восстанови) (?:контрольную точку|состояние) сцены")
_STALE = "Контрольная точка больше не подходит. Посмотрите актуальную сцену заново."


def _vocabulary():
    poses = set(stage._POSES.values())
    poses |= {p+" "+q for p in list(poses) for q in stage._POSITIONS.values()}
    allowed = {"place": set(stage._PLACES.values()) | set(stage._DESTINATIONS.values()),
               "user": poses, "assistant": poses}
    events = set(stage._EVENTS.values()) | {"Тэнмиюка протянула ладонь", "персонаж пользователя протянул ладонь"}
    for kind, value in [*stage._AMBIENCE.values(), *stage._CHANGE.values()]:
        allowed.setdefault("room:"+kind,set()).add(value)
    events.update(value for _, value in stage._CHANGE.values())
    for slot, item in stage._GARMENTS.values():
        for actor in stage._WHO:
            allowed["wear:"+actor+":"+slot] = {item} | {item+" (цвет: "+color+")" for color in stage._COLOR_LABEL.values()}
    for item in stage._ITEMS.values():
        allowed["item:"+item] = {"user", "assistant", "у окна", "у двери", "на столе"}
        allowed["ambiguous:"+item] = {True}
    return allowed, events


_SLOTS, _EVENTS = _vocabulary()


def _load(row):
    if not row:
        return None
    try:
        first,last,count,version,epoch,raw,log=row
        if not (all(type(n) is int and n>0 for n in (first,last,count,version)) and first<last and
                isinstance(epoch,str) and _ID.fullmatch(epoch) and isinstance(raw,str) and len(raw)<=6400 and
                isinstance(log,str) and len(log)<=960):
            return None
        state,events=json.loads(raw),json.loads(log)
        if not isinstance(state,dict) or not isinstance(events,list) or len(events)>4:
            return None
        for k,v in state.items():
            if k not in _SLOTS or (type(v) is not bool if k.startswith("ambiguous:") else not isinstance(v,str)) or v not in _SLOTS[k]:
                return None
        if not all(isinstance(v,str) and v in _EVENTS for v in events):
            return None
        return state,events
    except (ValueError,TypeError,RecursionError):
        return None


def _json(obj):
    return json.dumps(obj,ensure_ascii=False,separators=(",",":"),sort_keys=True)


def record_checkpoint(conn,cid,user_id,answer_id,text,answer,*,secret=None):
    """Called inside append_turn's transaction with the two newly written IDs."""
    row=conn.execute(_SELECT,(cid,)).fetchone()
    seed=_load(row)
    if seed is not None:
        previous=conn.execute("SELECT id FROM messages WHERE conversation_id=? AND id<? ORDER BY id DESC LIMIT 1",(cid,user_id)).fetchone()
        if previous != (row[1],):
            seed=None  # Missing pair / failed prior checkpoint; never bridge over it.
    if secret and (secret in text or secret in answer):
        conn.execute("DELETE FROM scene_checkpoints WHERE cid=?",(cid,))
        return
    line=stage._line(text)
    if stage._START.match(line) and not line.startswith(("в нашей сцене","в этой сцене","в сцене")):
        seed=None
    # Explicit recall is not itself a new story event.
    if seed is not None and _RECALL.fullmatch(line.rstrip(" .!?")):
        text="Продолжи нашу сцену"
    active,state,events=stage._stage(None, ({"role":"user","content":text},{"role":"assistant","content":answer}),seed=seed)
    if not active:
        if row:
            conn.execute("DELETE FROM scene_checkpoints WHERE cid=?",(cid,))
        return
    first,count,version,epoch=(row[0],row[2]+1,row[3]+1,row[4]) if seed is not None else (user_id,1,1,uuid4().hex)
    record=(first,answer_id,count,version,epoch,_json(state),_json(list(events)))
    if _load(record) is None:
        raise ValueError("Invalid closed-vocabulary checkpoint")
    conn.execute("""INSERT INTO scene_checkpoints(cid,first_id,last_id,turn_count,version,epoch,state_json,events_json)
                    VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(cid) DO UPDATE SET first_id=excluded.first_id,
                    last_id=excluded.last_id,turn_count=excluded.turn_count,version=excluded.version,epoch=excluded.epoch,
                    state_json=excluded.state_json,events_json=excluded.events_json""",(cid,*record))


def backfill_checkpoints(conn):
    """One migration-only sequential pass; callers never replay history on preview/send."""
    pending=None
    for cid,mid,role,content in conn.execute("SELECT conversation_id,id,role,content FROM messages ORDER BY conversation_id,id"):
        if role=="user":
            pending=(cid,mid,content)
        elif role=="assistant" and pending and pending[0]==cid:
            record_checkpoint(conn,cid,pending[1],mid,pending[2],content)
            pending=None
        else:
            pending=None


def _suitable(text,count):
    line=stage._line(text).rstrip(" .!?")
    if not line or stage._RESET.search(line) or stage._ALT.search(line) or stage._BANNED_CLAUSE.search(line):
        return False
    if _RECALL.fullmatch(line):
        return True
    return count>stage._MAX_PAIRS and any(p.fullmatch(line) for p in (stage._FOLLOW,stage._LENS,stage._READING,stage._ASK))


class SceneCheckpoints:
    def __init__(self,db):
        self.db=db

    def preview(self,cid,text=None):
        if not cid:
            return {"checkpoint":None}
        if not isinstance(cid,str) or not _ID.fullmatch(cid):
            raise ChatError("Некорректный диалог.")
        with self.db._connect() as con:
            con.execute("BEGIN")
            row=con.execute(_SELECT,(cid,)).fetchone()
            anchors=_load(row)
            if anchors is None or (text is not None and not _suitable(text,row[2])):
                return {"checkpoint":None}
            head=con.execute("SELECT id FROM messages WHERE conversation_id=? ORDER BY id DESC LIMIT 1",(cid,)).fetchone()
            if head!=(row[1],):
                return {"checkpoint":None}
            labels=stage.anchor_labels(*anchors)
        if not labels:
            return {"checkpoint":None}
        first,last,_,version,epoch,_,_=row
        exact=(f"Контрольная точка вымышленной сцены до текущей реплики (сообщения №{first}–{last}). "
               "Это не факты о реальной жизни или чувствах. "+" ".join(labels))
        digest=hashlib.sha256(_json([cid,first,last,version,epoch,exact]).encode()).hexdigest()
        return {"checkpoint":{"conversationId":cid,"firstMessageId":first,"lastMessageId":last,
                              "version":version,"digest":digest,"text":exact}}

    def context(self,ref,cid,confirmed=False,text=None):
        if ref is None:
            return ""
        if confirmed is not True:
            raise ChatError("Подтвердите точный текст контрольной точки перед отправкой в Cloud.ru.",403)
        if not isinstance(ref,dict) or ref.get("conversationId")!=cid or not cid:
            raise ChatError(_STALE,409)
        current=self.preview(cid,text)["checkpoint"]
        if not current or not isinstance(ref.get("digest"),str) or not _DIGEST.fullmatch(ref["digest"]):
            raise ChatError(_STALE,409)
        if (not hmac.compare_digest(current["digest"],ref["digest"]) or
            any(type(ref.get(k)) is not int or ref[k]!=current[k] for k in ("firstMessageId","lastMessageId","version")) or
            ("text" in ref and ref["text"]!=current["text"])):
            raise ChatError(_STALE,409)
        return current["text"]
