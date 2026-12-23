"""One local, incremental checkpoint per fictional scene/thread, never automatic cloud memory."""
from __future__ import annotations

import hashlib
import hmac
import json
import re
from uuid import uuid4

from cloudru import ChatError
import scene_continuity as stage
from scene_threads import AUDIENCES, CARE, CAUSES, EXCHANGE, EXCHANGE_SLOTS, MEETING_RESULTS, MEETINGS, NAMES, NEXT_MEETING
from scene_continuity import DIRECTOR, line_command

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
# Added independently so existing checkpoints need neither rewriting nor replay.
SCENE_LINES_MIGRATION = (
    """CREATE TABLE scene_lines(
        cid TEXT NOT NULL REFERENCES scene_checkpoints(cid) ON DELETE CASCADE,
        name TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('active','paused','closed')),
        first_id INTEGER NOT NULL, last_id INTEGER NOT NULL, state_json TEXT NOT NULL CHECK(length(state_json)<=6400),
        events_json TEXT NOT NULL CHECK(length(events_json)<=960), PRIMARY KEY(cid,name))""",
    "CREATE UNIQUE INDEX scene_line_active ON scene_lines(cid) WHERE status='active'",
)
_LINE_SELECT="SELECT name,status,first_id,last_id,state_json,events_json FROM scene_lines WHERE cid=?"
def _lines_available(conn):
    # During the original checkpoint backfill on an older database, this
    # later migration has not run yet. No named lines existed in that version.
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='scene_lines'").fetchone() is not None

def _branch(row,base):
    if (not row or row[0] not in NAMES.values() or row[1] not in ("active","paused") or
            not (type(row[2]) is int and type(row[3]) is int and base[0]<=row[2]<row[3]<=base[1])):
        return None
    return _load((*base[:5],row[4],row[5]))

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
    allowed.update({"audience":set(AUDIENCES.values()),"meeting:offer":set(MEETINGS.values()),
                    "meeting:result":MEETING_RESULTS,"meeting:care":set(CARE.values()),
                    "meeting:previous":MEETING_RESULTS|{"Тэнмиюка "+v for v in CARE.values()},
                    "queen:reason":{reason for _,reason in CAUSES.values()}})
    for slot,value in stage.QUEEN_BEATS.values():
        allowed.setdefault("queen:"+slot,set()).add(value)
    for slot in EXCHANGE_SLOTS:
        allowed[slot]=set(EXCHANGE)
    for key in ("queen:before","queen:authored","queen:last_meeting"):
        allowed[key]=set(allowed["queen:reaction"])
    allowed["scene:time"]=set(stage._TIME.values())
    allowed["scene:lens"]={"воспоминание"}
    allowed["shot:air"]=set(stage.AIR.values())
    allowed["shot:break"]=set(stage.BREAKS.values()) | set(stage.NOISE_BREAKS.values())
    for slot, item in stage._GARMENTS.values():
        for actor in stage._WHO:
            allowed["wear:"+actor+":"+slot] = {item} | {item+" (цвет: "+color+")" for color in stage._COLOR_LABEL.values()}
    for item in stage._ITEMS.values():
        allowed["item:"+item] = {"user", "assistant", "у окна", "у двери", "на столе"}
        allowed["ambiguous:"+item] = {True}
        allowed["gap:"+item] = allowed["place"] | {"user"}
    for item,value in [*stage._CONDITIONS.values(),*stage._ACT_ON.values()]:
        allowed.setdefault("condition:"+item,set()).add(value)
    for k,values in list(allowed.items()):
        if k.startswith(("room:","item:")):
            for room in allowed["place"]:
                allowed["away|"+room+"|"+k]=values-set(stage._WHO)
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


def locally_fictional(conn,cid,user_id,answer_id=None,text=""):
    """Classify already stored scene turns, including beyond the short prompt suffix.

    This is a conservative filter for *local* memory/experience, never consent
    to transmit an old checkpoint. Work/exit cues can end the adjacent scene.
    Older schemas have no checkpoint table yet.
    """
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='scene_checkpoints'").fetchone() is None:
        return False
    row=conn.execute(_SELECT,(cid,)).fetchone()
    if _load(row) is None:
        return False
    if answer_id is not None and row[0]<=user_id<answer_id<=row[1]:
        return True
    previous=conn.execute("SELECT id FROM messages WHERE conversation_id=? AND id<? ORDER BY id DESC LIMIT 1",(cid,user_id)).fetchone()
    if previous!=(row[1],):
        return False
    return stage.scene_intent(text)!='stop' and not stage._RESET.search(stage._line(text))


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
    cmd=line_command(line) if not (stage._RESET.search(line) or stage._ALT.search(line) or stage._BANNED_CLAUSE.search(line)) else None
    if line.rstrip(" .!?") in stage._OPENING or line.startswith("новая сцена") or (not cmd and line.rstrip(" .!?") not in DIRECTOR and stage._START.match(line) and not line.startswith(("в нашей сцене","в этой сцене","в сцене"))):
        seed=None
    if row and seed is None:
        # Cascades to named timelines too (including after a gap/corruption).
        conn.execute("DELETE FROM scene_checkpoints WHERE cid=?",(cid,))
    existing=seed is not None
    active_line=None
    line_first=user_id
    lines=_lines_available(conn)
    if lines and existing:
        current=conn.execute(_LINE_SELECT+" AND status='active'",(cid,)).fetchone()
        if current:
            if _branch(current,row)!=seed:
                raise ValueError("Invalid active scene line")
            active_line,line_first=current[0],current[2]
    signal=line.rstrip(" .!?")
    if existing and active_line and signal in stage._ENDING|stage._PAUSE and stage._assistant_line(answer):
        # Store a pause only for an explicitly named line. Closing discards
        # its anchors; neither operation transfers state to a fresh episode.
        if signal in stage._PAUSE:
            conn.execute("UPDATE scene_lines SET status='paused' WHERE cid=? AND name=?",(cid,active_line))
        else:
            conn.execute("UPDATE scene_lines SET status='closed',state_json='{}',events_json='[]',last_id=? WHERE cid=? AND name=?",(answer_id,cid,active_line))
        active_line,seed=None,None
        text,answer="В нашей сцене","Хорошо."
    elif existing and lines and not current and not cmd and not any(seed) and (
            stage._FOLLOW.fullmatch(signal) or signal in DIRECTOR) and conn.execute(
                "SELECT 1 FROM scene_lines WHERE cid=? LIMIT 1",(cid,)).fetchone():
        # A bare continuation is not consent to choose a paused branch.
        text,answer="В нашей сцене","Хорошо."
    action=None
    if cmd and lines and (existing or (cmd[2] and cmd[0]=="open")):
        action,name,_,body=cmd
        target=conn.execute(_LINE_SELECT+" AND name=?",(cid,name)).fetchone()
        preserve_active=(action=="close" and active_line and name!=active_line)
        if active_line and not preserve_active:
            conn.execute("UPDATE scene_lines SET status='paused' WHERE cid=? AND name=?",(cid,active_line))
        if action=="close" and target:
            conn.execute("UPDATE scene_lines SET status='closed',state_json='{}',events_json='[]',last_id=? WHERE cid=? AND name=?",(answer_id,cid,name))
        if preserve_active:
            # Administrative closure of another branch is not an event in the active one.
            body,answer="","Хорошо."
        elif action=="open":
            # A fresh opening never copies anchors, even when reusing a name.
            active_line,line_first,seed=name,user_id,None
        elif action=="resume" and target and _branch(target,row) is not None:
            active_line,line_first,seed=name,target[2],_branch(target,row)
        else:
            active_line,seed=None,None
        text=("В нашей сцене: "+body) if active_line else "В нашей сцене"
        if not active_line:
            # A closed/nonexistent branch must not take on model-generated evidence.
            if not stage._assistant_line(answer):
                conn.execute("DELETE FROM scene_checkpoints WHERE cid=?",(cid,))
                return
            answer="Хорошо."
    if existing and stage.opaque_speech(text):
        # Ambiguous direct speech isn't positive evidence of an exit or
        # permission to change props. Advance the source revision only.
        text,answer="Продолжи нашу сцену","Хорошо."
    # Explicit recall is not itself a new story event.
    if seed is not None and _RECALL.fullmatch(line.rstrip(" .!?")):
        text="Продолжи нашу сцену"
    active,state,events=stage._stage(None, ({"role":"user","content":text},{"role":"assistant","content":answer}),seed=seed)
    if not active:
        if row:
            conn.execute("DELETE FROM scene_checkpoints WHERE cid=?",(cid,))
        return
    first,count,version,epoch=(row[0],row[2]+1,row[3]+1,row[4]) if existing else (user_id,1,1,uuid4().hex)
    record=(first,answer_id,count,version,epoch,_json(state),_json(list(events)))
    if _load(record) is None:
        raise ValueError("Invalid closed-vocabulary checkpoint")
    conn.execute("""INSERT INTO scene_checkpoints(cid,first_id,last_id,turn_count,version,epoch,state_json,events_json)
                    VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(cid) DO UPDATE SET first_id=excluded.first_id,
                    last_id=excluded.last_id,turn_count=excluded.turn_count,version=excluded.version,epoch=excluded.epoch,
                    state_json=excluded.state_json,events_json=excluded.events_json""",(cid,*record))
    if active_line:
        conn.execute("""INSERT INTO scene_lines(cid,name,status,first_id,last_id,state_json,events_json)
                    VALUES(?,?,'active',?,?,?,?) ON CONFLICT(cid,name) DO UPDATE SET status='active',
                    first_id=excluded.first_id,last_id=excluded.last_id,state_json=excluded.state_json,events_json=excluded.events_json""",
                    (cid,active_line,line_first,answer_id,record[5],record[6]))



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
    if not line or stage._RESET.search(line) or stage._ALT.search(line) or (line not in DIRECTOR and stage._BANNED_CLAUSE.search(line)):
        return False
    if _RECALL.fullmatch(line):
        return True
    return count>stage._MAX_PAIRS and (line in NEXT_MEETING or line in DIRECTOR or any(p.fullmatch(line) for p in (stage._FOLLOW,stage._LENS,stage._READING,stage._ASK)))


class SceneCheckpoints:
    def __init__(self,db):
        self.db=db

    def lines(self,cid):
        """For the local inspector only: fixed names, lifecycle, scoped sources."""
        if not cid:
            return []
        if not isinstance(cid,str) or not _ID.fullmatch(cid):
            raise ChatError("Некорректный диалог.")
        with self.db._connect() as con:
            con.execute("BEGIN")
            row=con.execute(_SELECT,(cid,)).fetchone()
            if _load(row) is None or not _lines_available(con):
                return []
            head=con.execute("SELECT id FROM messages WHERE conversation_id=? ORDER BY id DESC LIMIT 1",(cid,)).fetchone()
            if head!=(row[1],):
                return []
            result=[]
            for item in con.execute(_LINE_SELECT+" ORDER BY CASE status WHEN 'active' THEN 0 WHEN 'paused' THEN 1 ELSE 2 END,name LIMIT 7",(cid,)):
                if (item[0] not in NAMES.values() or item[1] not in ("active","paused","closed") or
                    type(item[2]) is not int or type(item[3]) is not int or not row[0]<=item[2]<item[3]<=row[1] or
                    (item[1]!="closed" and _branch(item,row) is None)):
                    return []
                data=_branch(item,row)
                state=data[0] if data else {}
                result.append({"name":item[0],"status":item[1],"firstMessageId":item[2],"lastMessageId":item[3],
                               "place":state.get("place",""),"timeOfDay":state.get("scene:time","")})
            return result

    def preview(self,cid,text=None):
        if not cid:
            return {"checkpoint":None}
        if not isinstance(cid,str) or not _ID.fullmatch(cid):
            raise ChatError("Некорректный диалог.")
        with self.db._connect() as con:
            con.execute("BEGIN")
            row=con.execute(_SELECT,(cid,)).fetchone()
            anchors=_load(row)
            branch=None
            signal=stage._line(text) if text is not None else ""
            cmd=line_command(signal) if signal and not (stage._RESET.search(signal) or stage._ALT.search(signal) or stage._BANNED_CLAUSE.search(signal)) else None
            if anchors is not None and _lines_available(con):
                if cmd:
                    if cmd[0]!="resume" or signal.startswith("новая сцена"):
                        return {"checkpoint":None}
                    branch=con.execute(_LINE_SELECT+" AND name=?",(cid,cmd[1])).fetchone()
                    anchors=_branch(branch,row)
                else:
                    branch=con.execute(_LINE_SELECT+" AND status='active'",(cid,)).fetchone()
                    if branch and _branch(branch,row)!=anchors:
                        return {"checkpoint":None}
            if anchors is None or (text is not None and not cmd and not _suitable(text,row[2])):
                return {"checkpoint":None}
            head=con.execute("SELECT id FROM messages WHERE conversation_id=? ORDER BY id DESC LIMIT 1",(cid,)).fetchone()
            if head!=(row[1],):
                return {"checkpoint":None}
            if signal.rstrip(" .!").strip() in NEXT_MEETING:
                # A cut advances time. A preview at the boundary can carry the
                # last established outcome, not stale props, outfits or consent.
                active, state, events=stage._stage(text, (), seed=anchors)
                if not active or not (state.get("meeting:previous") or state.get("exchange") or state.get("queen:last_meeting")):
                    return {"checkpoint":None}
                anchors=(state,events)
            if text is not None:
                anchors=(stage.shot_state(anchors[0],signal.rstrip(" .!?")),anchors[1])
            labels=stage.anchor_labels(*anchors)
            if any(anchors) and (cue:=stage.cinema_cue(anchors[0],signal.rstrip(" .!?"))): labels.append(cue)
            if branch:
                labels.insert(0,f"Только сюжетная линия «{branch[0]}» (источники в диапазоне №{branch[2]}–{branch[3]}). Не смешивай её с другими линиями.")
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
