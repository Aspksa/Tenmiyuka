"""Local receipts, not an estimate of whether a model learned or a lesson caused an outcome.

Only exact current, explicitly selected lessons/communication habits qualify. One
subsequent explicit report can describe the answer; multiple selected records
preclude attribution. Existing versioned memory-revoke is the undo operation.
The receipt table contains IDs and bounded labels only; no prompts or answers.
"""
from __future__ import annotations

import re
from cloudru import ChatError
from experience import _CORRECTIONS, _norm, _plain_advice, _IMPERATIVE, _real_advice, _slot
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
# No retrospective fabrication of "before" observations on migration.
# One finite line per completed eligible exchange, capped globally. There is
# no advice, quoted text, embedding, emotional assessment or persona mutation.
EVOLUTION_MIGRATION=(
    """CREATE TABLE reflection_turns(
       answer_id INTEGER PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
       prompt_id INTEGER NOT NULL UNIQUE REFERENCES messages(id) ON DELETE CASCADE,
       cid TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
       model TEXT NOT NULL, unselected INTEGER NOT NULL CHECK(unselected IN(0,1)),
       form INTEGER NOT NULL CHECK(form IN(-1,0,1)),
       feedback_id INTEGER REFERENCES messages(id) ON DELETE SET NULL,
       rating TEXT NOT NULL DEFAULT 'none' CHECK(rating IN('none','like','dislike')),
       outcome TEXT NOT NULL DEFAULT 'unknown' CHECK(outcome IN('unknown','reported_success','reported_failure')))""",
    "CREATE INDEX reflection_before ON reflection_turns(cid,model,unselected,answer_id DESC)",
    """CREATE TRIGGER reflection_source_changed AFTER UPDATE OF id,content,model,role,conversation_id ON messages
       WHEN OLD.id<>NEW.id OR OLD.content<>NEW.content OR OLD.model<>NEW.model OR OLD.role<>NEW.role
       OR OLD.conversation_id<>NEW.conversation_id BEGIN
       DELETE FROM reflection_turns WHERE prompt_id=OLD.id OR answer_id=OLD.id;
       UPDATE reflection_turns SET feedback_id=NULL,rating='none',outcome='unknown' WHERE feedback_id=OLD.id; END""",
    """CREATE TRIGGER reflection_feedback_deleted BEFORE DELETE ON messages BEGIN
       UPDATE reflection_turns SET feedback_id=NULL,rating='none',outcome='unknown' WHERE feedback_id=OLD.id; END""",
    # Fix classification of still-active long scenes indexed by an older
    # short-suffix router. This touches derived index metadata only; the
    # existing vector trigger invalidates any stale cached scope.
    """UPDATE history_pair_index SET fiction=1 WHERE fiction=0 AND EXISTS(
       SELECT 1 FROM scene_checkpoints s WHERE s.cid=history_pair_index.cid
       AND history_pair_index.user_id>=s.first_id AND history_pair_index.answer_id<=s.last_id)""",
)

_ID=re.compile("[0-9a-f]{32}")
from cloudru import MODEL_ID as _MODEL
_LABELS={"length":"Длина ответа","address-frequency":"Частота обращения","question-count":"Один вопрос за раз",
         "question-frequency":"Частота вопросов","repetition":"Меньше повторов","disagreement":"Объяснять несогласие","humor":"Юмор в ответах","question-repeat":"Не повторять заданный вопрос","register":"Обычная речь без официоза"}
_RATING={"мне понравился ответ":"like","мне понравился этот ответ":"like","мне понравился твой ответ":"like",
         "мне не понравился ответ":"dislike","мне не понравился этот ответ":"dislike","мне не понравился твой ответ":"dislike"}
_RESULT=re.compile(r"(?:(?:да|нет),? )?(?:(?:это|совет|твой совет) )?(?P<neg>не )?(?:сработало|сработал|помогло|помог)(?:,? спасибо)?")
_NOTE="""SELECT n.kind,n.text,n.source_id,e.kind,e.detail,e.quote,e.message_id,e.prior_quote
         FROM memory_notes n LEFT JOIN experience_candidates e ON e.memory_id=n.id AND e.note_version=n.version
         AND e.status='accepted' AND e.superseded=0 WHERE n.id=? AND n.version=? AND """+_ACTIVE


def _lesson(con,ident,version,secret):
    if not isinstance(ident,str) or not _ID.fullmatch(ident) or type(version) is not int or not 1<=version<=2**53-1:
        return None
    r=con.execute(_NOTE,(ident,version)).fetchone()
    if not r or _private(r[1],secret):
        return None
    kind,value,cid,category,detail,quote,mid,prior=r
    # A current version with an explicit stale-date qualification is not an
    # active strategy. Keep the user's note intact, but exclude it from the
    # prospective receipt and read-only growth projections.
    from memory import dated_note
    freshness,_=dated_note(value)
    if freshness and freshness["state"] in {"expired","dated","invalid-date"}:
        return None
    slot=_slot(quote,prior) if category=="preference" else None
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


def record_trials(conn,cid,user_id,answer_id,text,answer,previous_assistant,*,lesson_refs=(),secret=None,comparison_profile=None):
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
    if previous_assistant and result and rating=="none":
        # The new model never saw another model's private turn. Do not assign
        # an unqualified outcome ("worked") across that explicit boundary.
        # A person's explicit rating of the previous visible answer still
        # belongs to that answer and its original model, not the new model.
        pid,prior=previous_assistant
        if not conn.execute("SELECT 1 FROM messages WHERE id=? AND conversation_id=? AND role='assistant' AND model=? AND content=?",
                            (pid,cid,row[0],prior)).fetchone():
            previous_assistant=None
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
    # New observations are prospectively collected only after migration.
    # Reflections are never used as instructions to either model or author.
    real=_real_advice(conn,cid,answer_id)
    if max(len(text),len(answer)) <= 4000 and real:
        _observe(conn,cid,user_id,answer_id,text,answer,previous_assistant,row[0],lesson_refs,rating,result,secret)
        if comparison_profile is not None:
            from growth_comparison import record_profile
            record_profile(conn,comparison_profile,user_id,answer_id,cid,lesson_refs)
    if not isinstance(lesson_refs,(list,tuple)) or not 1<=len(lesson_refs)<=3:
        return
    if not real:  # fictional dialogue cannot evaluate real habits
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
        return _trial_entries(con,cid,secret)


def _trial_entries(con,cid,secret):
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


def _observe(con,cid,uid,aid,text,answer,previous,model,refs,rating,result,secret):
    if previous and (result or rating!="none"):
        pid,quote=previous
        if not _private(quote,secret) and (rating!="none" or (len(quote)<=300 and _single_advice(quote))):
            outcome=("reported_failure" if result["neg"] else "reported_success") if result else "unknown"
            con.execute("""UPDATE reflection_turns SET feedback_id=?,rating=?,outcome=? WHERE answer_id=?
                AND cid=? AND feedback_id IS NULL AND answer_id=(
                SELECT max(id) FROM messages WHERE conversation_id=? AND id<?)
                AND EXISTS(SELECT 1 FROM messages a WHERE a.id=? AND a.content=? AND a.role='assistant')""",
                (uid,rating,outcome,pid,cid,cid,uid,pid,quote))
    form={"not_checked":-1,"one_question_limit_met":1,"one_question_limit_exceeded":0}[_format(("question-count","one"),answer)]
    con.execute("""INSERT OR IGNORE INTO reflection_turns(answer_id,prompt_id,cid,model,unselected,form)
                   VALUES(?,?,?,?,?,?)""",(aid,uid,cid,model,int(isinstance(refs,(list,tuple)) and len(refs)==0),form))
    con.execute("DELETE FROM reflection_turns WHERE answer_id IN (SELECT answer_id FROM reflection_turns ORDER BY answer_id DESC LIMIT -1 OFFSET 512)")


# One observation of the same kind after two DIFFERENT assistant turns is a
# possible habit, not two votes for a new permanent rule.
def _patterns(con,cid,secret):
    where="AND e.cid=?" if cid else ""
    rows=con.execute("""SELECT e.id,e.cid,e.message_id,e.prior_id,e.quote,p.content,q.content,p.model,q.model,c.title,e.prior_quote,frame.content FROM experience_candidates e
        JOIN conversations c ON c.id=e.cid
        JOIN messages p ON p.id=e.prior_id AND p.conversation_id=e.cid AND p.role='assistant'
        JOIN messages q ON q.id=e.message_id AND q.conversation_id=e.cid AND q.role='user'
        JOIN experience_sources s ON s.candidate_id=e.id AND s.message_id=e.message_id
        LEFT JOIN reaction_context rc ON rc.candidate_id=e.id
        LEFT JOIN messages frame ON frame.id=rc.source_id AND frame.conversation_id=e.cid AND frame.role='user'
        WHERE (rc.source_id IS NULL OR frame.id IS NOT NULL) AND e.kind='feedback' AND e.detail='style-error' AND e.closed=0 AND e.superseded=0
        AND e.status IN('pending','accepted') """+where+" ORDER BY e.message_id DESC LIMIT 97",
        (cid,) if cid else ()).fetchall()
    groups={}
    for eid,tid,mid,pid,quote,prior,current,model,correction_model,title,prior_quote,frame in rows[:96]:
        if model!=correction_model or not isinstance(model,str) or not _MODEL.fullmatch(model) or _private(model,secret):continue
        if current.strip()!=quote or (prior_quote is not None and prior_quote!=prior) or any(_private(x,secret) for x in (current,prior,title,frame or "")): continue
        n=_norm(quote)
        item=next((v for suffix,v in _CORRECTIONS.items() if n.endswith(suffix)),None)
        if not item: continue
        kind,label,suggestion=item
        obs=groups.setdefault((kind,tid,model),{"kind":kind,"conversationId":tid,"model":model,"label":label,"suggestion":suggestion,"state":"candidate","evidence":{}})
        obs["evidence"][pid]={"conversationId":tid,"messageId":mid,"priorMessageId":pid,"experienceId":eid}
    result=[]
    for group in groups.values():
        evidence=list(group.pop("evidence").values())
        if len(evidence)>=2:
            visible=con.execute("""SELECT e.id FROM experience_candidates e JOIN habit_basis b ON b.candidate_id=e.id
                JOIN messages a ON a.id=b.answer_id WHERE e.cid=? AND e.detail='observed-habit'
                AND e.text=? AND a.model=? AND e.status='pending' AND e.closed=0 AND e.superseded=0
                GROUP BY e.id HAVING count(*)=2 ORDER BY e.message_id DESC LIMIT 1""",
                (group["conversationId"],group["suggestion"],group["model"])).fetchone()
            # A proposal may have outlived a source edited during a prior
            # session. Reuse the same bounded source gate as the local profile.
            from growth_profile import _basis
            proposal=visible[0] if visible and _basis(con,visible[0],group["conversationId"],group["suggestion"],secret) else None
            result.append(dict(group,count=len(evidence),sources=evidence[:4],proposalId=proposal))
    return result,len(rows)>96


def _counts():
    return dict(checked=0,met=0,exceeded=0,success=0,failure=0,liked=0,disliked=0,samples=0)


def _observe_counts(b,form,rating,outcome):
    b["samples"]+=1
    if form>=0:
        b["checked"]+=1
        b["met" if form else "exceeded"]+=1
    if rating in ("like","dislike"): b["liked" if rating=="like" else "disliked"]+=1
    if outcome in ("reported_success","reported_failure"): b["success" if outcome=="reported_success" else "failure"]+=1


# User-reported style mismatches are a different dimension from an observed
# punctuation limit, liking a response, or trying advice in the real world.
# No source text is copied; every displayed receipt resolves to exact local IDs.
_STYLE_ISSUE_SLOTS={
    "задала сразу несколько вопросов":("question-count","one"),
    "повторила вопрос":("question-repeat","avoid"),
    "повторила одну и ту же фразу":("repetition","less"),
    "слишком часто повторяла обращение":("address-frequency","occasionally"),
    "ответила слишком официально":("register","plain"),
}
_REVIEW_ACTIONS={
    "format":"Открой два отмеченных ответа и сравни их с правилом «один вопрос за раз». Если ограничение не подходит, измени или отмени правило в памяти.",
    "outcome":"Сравни советы с отмеченными сообщениями о результате. Перед повторным применением уточни условия урока или не выбирай его для следующего ответа.",
    "style-feedback":"Сопоставь исходную формулировку привычки с двумя поправками к конкретным ответам. Уточни правило в памяти либо пропусти его при следующей отправке.",
}


def _style_receipt(con,row,slot,secret):
    if slot not in _STYLE_ISSUE_SLOTS.values():return None
    item=con.execute("""SELECT e.message_id,e.quote,u.content,a.content,e.prior_quote
        FROM experience_candidates e JOIN messages a ON a.id=e.prior_id AND a.role='assistant' AND a.conversation_id=e.cid
        JOIN messages u ON u.id=e.message_id AND u.role='user' AND u.conversation_id=e.cid AND u.model=a.model
        JOIN experience_sources x ON x.candidate_id=e.id AND x.message_id=e.message_id
        WHERE e.cid=? AND e.prior_id=? AND e.kind='feedback' AND e.detail='style-error'
        AND e.status IN('pending','accepted') AND e.superseded=0 AND e.closed=0
        AND u.id=(SELECT min(id) FROM messages WHERE conversation_id=e.cid AND id>a.id) LIMIT 1""",
        (row["conversationId"],row["answerId"])).fetchone()
    if not item:return None
    fid,quote,user,prior,saved=item
    if (user.strip()!=quote or (saved is not None and saved!=prior.strip())
            or any(_private(x,secret) for x in (user,prior))):return None
    n=_norm(quote)
    return fid if any(slot==value and n.endswith(suffix) for suffix,value in _STYLE_ISSUE_SLOTS.items()) else None


def evolution_view(db,cid="",*,secret=None):
    """Bounded local evidence. No model evaluation, corpus backfill or new memory."""
    if not isinstance(cid,str) or (cid and not _ID.fullmatch(cid)): raise ChatError("Некорректный диалог.")
    with db._connect() as con:
        con.execute("BEGIN")
        selected=_trial_entries(con,cid,secret)
        patterns,large=_patterns(con,cid,secret)
        groups={};outcomes=set()
        for row in selected["entries"]:
            if not row["singleSelection"]: continue
            key=row["memoryId"],row["version"],row["model"]
            g=groups.setdefault(key,dict(memoryId=key[0],version=key[1],model=key[2],label=row["text"],
                                          before=_counts(),after=_counts(),sources=[],seenBefore=set(),checkedPrompts=set(),
                                          concerns={"format":[],"outcome":[],"style-feedback":[]}))
            after=g["after"];flag={"one_question_limit_met":1,"one_question_limit_exceeded":0}.get(row["formatCheck"],-1)
            _observe_counts(after,flag,row["rating"],row["outcome"])
            if row["outcome"]!="unknown" and row["feedbackId"] is not None:outcomes.add(row["feedbackId"])
            slot=_lesson(con,key[0],key[1],secret)[1]
            fid=_style_receipt(con,row,slot,secret)
            for reason,hit in (("format",flag==0),("outcome",row["outcome"]=="reported_failure"),("style-feedback",fid is not None)):
                if hit:
                    receipt={k:row[k] for k in ("conversationId","promptId","answerId","feedbackId")}
                    if reason=="style-feedback":receipt["feedbackId"]=fid
                    g["concerns"][reason].append(receipt)
            if len(g["sources"])<4:
                g["sources"].append({k:row[k] for k in ("conversationId","promptId","answerId","feedbackId")})
            tid=row["conversationId"]
            # Exact same user question, same thread and actual answer model.
            # Do not use any earlier message containing an already selected note.
            # Avoid cherry-picking by outcome: inspect the last 16 unselected rows
            # before the first retained use, take at most 4 exact distinct pairs.
            first=con.execute("""SELECT min(t.answer_id) FROM lesson_trials t JOIN messages a ON a.id=t.answer_id
                WHERE t.note_id=? AND t.version=? AND a.model=? AND a.conversation_id=?""",(*key,tid)).fetchone()[0]
            current=con.execute("SELECT content FROM messages WHERE id=?",(row["promptId"],)).fetchone()
            if not current or not first or (tid,current[0]) in g["checkedPrompts"]: continue
            g["checkedPrompts"].add((tid,current[0]))
            prior=con.execute("""SELECT r.answer_id,r.form,r.rating,r.outcome,p.content,a.content,f.content
                FROM reflection_turns r JOIN messages p ON p.id=r.prompt_id JOIN messages a ON a.id=r.answer_id
                LEFT JOIN messages f ON f.id=r.feedback_id WHERE r.unselected=1 AND r.cid=? AND r.model=? AND r.answer_id<?
                ORDER BY r.answer_id DESC LIMIT 16""",(tid,key[2],first))
            matched=0
            is_format=_lesson(con,key[0],key[1],secret)[1]==("question-count","one")
            for aid,bform,rating,outcome,qp,qa,qf in prior:
                if aid in g["seenBefore"] or qp!=current[0] or _private(qp,secret) or _private(qa,secret):continue
                if qf is None or _private(qf,secret):rating,outcome="none","unknown"
                g["seenBefore"].add(aid)
                _observe_counts(g["before"],bform if is_format else -1,rating,outcome)
                matched+=1
                if matched>=4:break
        for g in groups.values():
            del g["seenBefore"],g["checkedPrompts"]
            problems=g.pop("concerns")
            reason=next((k for k in ("format","outcome","style-feedback") if len(problems[k])>=2),"")
            g["styleReports"]=len(problems["style-feedback"])
            g["reviewAdvice"]={"kind":reason,"action":_REVIEW_ACTIONS[reason],"evidence":problems[reason][:4]} if reason else None
            a=g["after"];g["review"]=bool(reason)
            g["reason"]=("Дважды или чаще превышен явный лимит вопросов." if a["exceeded"]>=2 else
                         "Получено не меньше двух явных сообщений о неудачном результате." if a["failure"]>=2 else
                         "Есть две прямые поправки к той же форме ответа после выбора привычки." if reason=="style-feedback" else "")
        # Count only current, confirmed author entries from the same privacy gate
        # as automatic retrieval. Branch labels are evidence counts, not XP.
        condition=" AND e.cid=?" if cid else ""
        records=con.execute("""SELECT e.detail,e.quote,e.prior_quote,n.text,c.title FROM experience_candidates e
            JOIN memory_notes n ON n.id=e.memory_id AND n.version=e.note_version AND n.text=e.text AND n.source_id=e.cid
            JOIN conversations c ON c.id=e.cid WHERE e.status='accepted' AND e.closed=0 AND e.superseded=0
            AND (e.detail IN ('character','joke') OR e.kind='preference') AND """+_ACTIVE+condition+
            " ORDER BY e.message_id DESC LIMIT 97",(cid,) if cid else ()).fetchall()
        counts=dict(character=0,wisdom=len(outcomes),understanding=len(patterns),humor=0)
        active=set()
        for detail,quote,prior,value,title in records[:96]:
            if _private(value,secret) or _private(title,secret):continue
            slot=_slot(quote,prior)
            if slot: active.add(slot)
            if detail=="character":counts["character"]+=1
            if detail=="joke" or (slot or ("",))[0]=="humor":counts["humor"]+=1
        # A habit is active globally; selected-thread scope restricts the evidence
        # on display, not which existing reviewed rule may already express it.
        wanted={_slot(g["suggestion"]) for g in patterns}
        if wanted-active:
            for quote,prior,value,title in con.execute("""SELECT e.quote,e.prior_quote,n.text,c.title FROM experience_candidates e
                JOIN memory_notes n ON n.id=e.memory_id AND n.version=e.note_version AND n.text=e.text
                JOIN conversations c ON c.id=e.cid AND n.source_id=c.id WHERE e.kind='preference'
                AND e.status='accepted' AND e.superseded=0 AND e.closed=0 AND """+_ACTIVE+" LIMIT 512"):
                if not _private(value,secret) and not _private(title,secret):
                    active.add(_slot(quote,prior))
        for group in patterns:
            if _slot(group["suggestion"]) in active:
                group["state"]="review"
        scoped=" WHERE cid=?" if cid else ""
        scanned=con.execute("SELECT count(*) FROM reflection_turns"+scoped,(cid,) if cid else ()).fetchone()[0]
        # Extend the same tree and same read snapshot, not another memory store.
        from growth_profile import growth_profile
        from growth_timeline import growth_timeline
        from growth_checks import growth_checks
        from growth_priorities import assessment
        profile=growth_profile(con,cid,secret=secret)
        from persona import CHARACTER_COMPASS
        profile["compass"]=[{"label":label,"text":text} for label,text in CHARACTER_COMPASS]
        timeline=growth_timeline(con,cid,secret=secret)
        checks=growth_checks()
        from growth_comparison import model_comparison
        from growth_lab import lesson_lab
        from mind_journal import journal
        from memory import health
        from wisdom_learning import learning
        lab=lesson_lab(con,selected,secret)
        mind=journal(con,cid,secret)
        memory_health=health(con,cid,secret)
        wisdom=learning(lab,checks,mind,memory_health)
        trials=list(groups.values())
        return dict(patterns=patterns,trials=trials,branches=counts,scanned=scanned,
                    limited=large or selected["more"] or len(records)>96 or scanned>=512,
                    profile=profile,timeline=timeline,localChecks=checks,lessonLab=lab,
                    modelComparison=model_comparison(con,cid,selected,secret),
                    mindJournal=mind,memoryHealth=memory_health,wisdom=wisdom,
                    assessment=assessment(profile,timeline,checks,patterns,trials))
