"""Local receipts, not an estimate of whether a model learned or a lesson caused an outcome.

Only exact current, explicitly selected lessons/communication habits qualify. One
subsequent explicit report can describe the answer; multiple selected records
preclude attribution. Existing versioned memory-revoke is the undo operation.
The receipt table contains IDs and bounded labels only; no prompts or answers.
"""
from __future__ import annotations

import re
from cloudru import ChatError
from experience import _norm, _plain_advice, _IMPERATIVE, _real_advice, _slot
from local_retrieval import _private
from persistent_vectors import _ACTIVE

LESSON_TRIAL_MIGRATION=(
    """CREATE TABLE lesson_trials(
        note_id TEXT NOT NULL REFERENCES memory_notes(id) ON DELETE CASCADE,
        version INTEGER NOT NULL CHECK(version>0),
        prompt_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
        answer_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
        single_ref INTEGER NOT NULL CHECK(single_ref IN(0,1)),
        format_check TEXT NOT NULL CHECK(format_check IN('not_checked','one_question_limit_met','one_question_limit_exceeded')),
        feedback_id INTEGER REFERENCES messages(id) ON DELETE SET NULL,
        rating TEXT NOT NULL DEFAULT 'none' CHECK(rating IN('none','like','dislike')),
        outcome TEXT NOT NULL DEFAULT 'unknown' CHECK(outcome IN('unknown','reported_success','reported_failure')),
        PRIMARY KEY(answer_id,note_id)) WITHOUT ROWID""",
    "CREATE INDEX lesson_trials_note ON lesson_trials(note_id,version)",
    "CREATE INDEX lesson_trials_prompt ON lesson_trials(prompt_id)",
    "CREATE INDEX lesson_trials_feedback ON lesson_trials(feedback_id) WHERE feedback_id IS NOT NULL",
    """CREATE TRIGGER trial_note_changed AFTER UPDATE OF version,text,kind,source_id ON memory_notes
       WHEN OLD.version<>NEW.version OR OLD.text<>NEW.text OR OLD.kind<>NEW.kind OR OLD.source_id IS NOT NEW.source_id
       BEGIN DELETE FROM lesson_trials WHERE note_id=OLD.id; END""",
    """CREATE TRIGGER trial_evidence_changed AFTER UPDATE OF id,content,model,role,conversation_id ON messages
       WHEN OLD.id<>NEW.id OR OLD.content<>NEW.content OR OLD.model<>NEW.model OR OLD.role<>NEW.role
       OR OLD.conversation_id<>NEW.conversation_id
       BEGIN DELETE FROM lesson_trials WHERE prompt_id=OLD.id OR answer_id=OLD.id;
       UPDATE lesson_trials SET feedback_id=NULL,rating='none',outcome='unknown' WHERE feedback_id=OLD.id; END""",
    """CREATE TRIGGER trial_feedback_deleted BEFORE DELETE ON messages BEGIN
       UPDATE lesson_trials SET feedback_id=NULL,rating='none',outcome='unknown' WHERE feedback_id=OLD.id; END""",
)
_ID=re.compile("[0-9a-f]{32}")
_MODEL=re.compile(r"[A-Za-z0-9][A-Za-z0-9_./:+-]{0,150}")
_LABELS={"length":"Длина ответа","address-frequency":"Частота обращения","question-count":"Один вопрос за раз",
         "question-frequency":"Частота вопросов","repetition":"Меньше повторов","disagreement":"Объяснять несогласие","humor":"Юмор в ответах"}
_RATING={"мне понравился ответ":"like","мне понравился этот ответ":"like","мне понравился твой ответ":"like",
         "мне не понравился ответ":"dislike","мне не понравился этот ответ":"dislike","мне не понравился твой ответ":"dislike"}
_RESULT=re.compile(r"(?:(?:да|нет),? )?(?:(?:это|совет|твой совет) )?(?P<neg>не )?(?:сработало|сработал|помогло|помог)(?:,? спасибо)?")
_NOTE="""SELECT n.kind,n.text,n.source_id,e.kind,e.detail,e.quote,e.message_id
         FROM memory_notes n LEFT JOIN experience_candidates e ON e.memory_id=n.id AND e.note_version=n.version
         AND e.status='accepted' AND e.superseded=0 WHERE n.id=? AND n.version=? AND """+_ACTIVE


def _lesson(con,ident,version,secret):
    if not isinstance(ident,str) or not _ID.fullmatch(ident) or type(version) is not int or not 1<=version<=2**53-1:
        return None
    r=con.execute(_NOTE,(ident,version)).fetchone()
    if not r or _private(r[1],secret):
        return None
    kind,value,cid,category,detail,quote,mid=r
    slot=_slot(quote) if category=="preference" else None
    if slot and slot[0] in _LABELS:
        return (_LABELS[slot[0]],slot,cid,mid)
    if kind=="lesson":
        # Old advice/feedback often contains copied input. Do not copy it to a
        # new surface as an accidental title. Manual notes already have a viewer.
        return ("Урок из отзыва" if category=="feedback" else "Урок: "+value[:100],None,cid,mid)
    return None


def _format(slot,answer):
    # Literal punctuation is a proxy, not a judgment of comprehension. Collapse
    # «?!?»/«???»; quoted text or code would need interpretation, so abstain.
    if slot!=("question-count","one") or re.search(r'[«»“”"\x60<>]|https?://',answer):
        return "not_checked"
    return "one_question_limit_exceeded" if len(re.findall(r"[?？][?!？!]*",answer))>1 else "one_question_limit_met"


def _single_advice(prior):
    n=_norm(prior)
    return (_plain_advice(prior) and _IMPERATIVE.match(n) and not re.search(r"\b(?:не|если|или)\b",n)
            and not any(_IMPERATIVE.match(p.strip()) for p in re.split(r"[,;.!?]|\b(?:и|затем|потом)\b",n)[1:]))


def record_trials(conn,cid,user_id,answer_id,text,answer,previous_assistant,*,lesson_refs=(),secret=None):
    """Call inside append_turn transaction; refs are verified exact cloud-input refs, NOT suggestions."""
    if not isinstance(text,str) or not isinstance(answer,str) or any(_private(x,secret) for x in (text,answer)):
        return
    row=conn.execute("""SELECT a.model FROM messages p JOIN messages a ON a.id=? AND a.role='assistant'
        AND a.conversation_id=p.conversation_id WHERE p.id=? AND p.role='user' AND p.conversation_id=?
        AND p.content=? AND a.content=? AND p.id<a.id""",(answer_id,user_id,cid,text,answer)).fetchone()
    if not row or not isinstance(row[0],str) or not _MODEL.fullmatch(row[0]) or _private(row[0],secret):
        return
    # No string matching against arbitrary past answers, and no guessing that
    # an approving «спасибо» measured an actual result.
    n=_norm(text) if len(text)<=120 else ""
    rating=_RATING.get(n,"none")
    result=_RESULT.fullmatch(n)
    if previous_assistant and (rating!="none" or result):
        pid,prior=previous_assistant
        linked=conn.execute("""SELECT t.note_id,t.version FROM lesson_trials t JOIN messages a ON a.id=t.answer_id
             WHERE t.answer_id=? AND t.single_ref=1 AND t.feedback_id IS NULL AND a.role='assistant'
             AND a.conversation_id=? AND a.content=? AND a.id=(SELECT max(id) FROM messages WHERE conversation_id=? AND id<?)""",
             (pid,cid,prior,cid,user_id)).fetchone()
        if (linked and _lesson(conn,*linked,secret) and not _private(prior,secret) and _real_advice(conn,cid,pid)
                and (rating!="none" or (len(prior)<=300 and _single_advice(prior)))):
            outcome=("reported_failure" if result["neg"] else "reported_success") if result else "unknown"
            conn.execute("UPDATE lesson_trials SET feedback_id=?,rating=?,outcome=? WHERE answer_id=? AND note_id=?",
                         (user_id,rating,outcome,pid,linked[0]))
    if not isinstance(lesson_refs,(list,tuple)) or not 1<=len(lesson_refs)<=3:
        return
    if not _real_advice(conn,cid,answer_id):  # fictional dialogue cannot evaluate real habits
        return
    for ref in lesson_refs:
        if not isinstance(ref,dict):
            continue
        ident,version=ref.get("memoryId"),ref.get("version")
        note=_lesson(conn,ident,version,secret)
        if note:
            conn.execute("""INSERT OR IGNORE INTO lesson_trials(note_id,version,prompt_id,answer_id,single_ref,format_check)
                            VALUES(?,?,?,?,?,?)""",(ident,version,user_id,answer_id,int(len(lesson_refs)==1),_format(note[1],answer)))


def trial_view(db,cid="",*,secret=None):
    """Local only. Up to 32 current receipts; don't scan history for missing feedback."""
    if not isinstance(cid,str) or (cid and not _ID.fullmatch(cid)):
        raise ChatError("Некорректный диалог.")
    with db._connect() as con:
        con.execute("BEGIN")
        where="WHERE a.conversation_id=?" if cid else ""
        rows=con.execute("""SELECT t.note_id,t.version,t.answer_id,t.prompt_id,a.conversation_id,a.model,t.format_check,
             t.feedback_id,t.rating,t.outcome,t.single_ref,p.content,a.content,f.content
             FROM lesson_trials t JOIN messages a ON a.id=t.answer_id AND a.role='assistant'
             JOIN messages p ON p.id=t.prompt_id AND p.role='user' AND p.conversation_id=a.conversation_id
             LEFT JOIN messages f ON f.id=t.feedback_id AND f.conversation_id=a.conversation_id AND f.role='user'
             """+where+" ORDER BY t.answer_id DESC,t.note_id LIMIT 97",(cid,) if cid else ()).fetchall()
        entries=[]
        for ident,version,aid,uid,tid,model,check,fid,rating,outcome,single,prompt,answer,feedback in rows:
            note=_lesson(con,ident,version,secret)
            if not note or any(_private(s,secret) for s in (prompt,answer,model)):
                continue
            if feedback is None or _private(feedback,secret):
                fid,rating,outcome=None,"none","unknown"
            entries.append(dict(memoryId=ident,version=version,answerId=aid,promptId=uid,conversationId=tid,model=model,
                         text=note[0],sourceId=note[2],sourceMessageId=note[3],formatCheck=check,feedbackId=fid,
                         rating=rating,outcome=outcome,singleSelection=bool(single)))
            if len(entries)>32: break
    return {"entries":entries[:32],"more":len(entries)>32}
