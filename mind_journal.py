"""Local receipts for checks actually supplied with a successful model request.

No question, answer, system instruction, key, score, or inferred cognition is
copied here. Retention and deletion follow the existing reflection receipts.
"""
from local_retrieval import _private

LABELS={
    "compare":"Сравнение вариантов",
    "verify":"Сверка посылок и условий",
    "update":"Пересмотр после поправки",
    "plan":"План и зависимости",
    "uncertain":"Недостаточно данных или противоречие",
}
MIND_MIGRATION=(
    """CREATE TABLE mind_checks(
         answer_id INTEGER PRIMARY KEY REFERENCES reflection_turns(answer_id) ON DELETE CASCADE,
         kind TEXT NOT NULL CHECK(kind IN ('compare','verify','update','plan','uncertain')))""",
)

def record(con,cid,uid,aid,text,answer,model,kind,secret=None):
    if not isinstance(kind,str) or kind not in LABELS:return
    title=con.execute("SELECT title FROM conversations WHERE id=?",(cid,)).fetchone()
    if not title or any(_private(x,secret) for x in (text,answer,model,title[0])):return
    # The source pair must already be a real retained receipt. Failed saves and
    # historical imports are not made into observations by opening the journal.
    con.execute("""INSERT OR IGNORE INTO mind_checks(answer_id,kind)
        SELECT answer_id,? FROM reflection_turns WHERE answer_id=? AND prompt_id=? AND cid=? AND model=?""",
        (kind,aid,uid,cid,model))


def journal(con,cid="",secret=None):
    from growth_timeline import _now,_stamp
    from growth_lab import _measure
    from cloudru import valid_model_id
    rows=con.execute("""SELECT x.kind,r.cid,r.model,r.prompt_id,r.answer_id,r.feedback_id,r.rating,r.outcome,
            p.content,a.content,a.created_utc,c.title,f.content FROM mind_checks x
        JOIN reflection_turns r ON r.answer_id=x.answer_id
        JOIN conversations c ON c.id=r.cid
        JOIN messages p ON p.id=r.prompt_id AND p.conversation_id=r.cid AND p.role='user' AND p.model=r.model
        JOIN messages a ON a.id=r.answer_id AND a.conversation_id=r.cid AND a.role='assistant' AND a.model=r.model
        LEFT JOIN messages f ON f.id=r.feedback_id AND f.conversation_id=r.cid AND f.role='user' AND f.model=r.model
        """+("WHERE r.cid=? " if cid else "")+"ORDER BY r.answer_id DESC LIMIT 129",(cid,) if cid else ()).fetchall()
    categories={k:dict(kind=k,label=v,observed=0,reported=0) for k,v in LABELS.items()}
    history=[];now=_now();more=len(rows)>128
    for kind,tid,model,uid,aid,fid,rating,outcome,q,a,raw,title,feedback in rows[:128]:
        if (kind not in LABELS or not valid_model_id(model) or not (when:=_stamp(raw,now))
                or any(_private(x,secret) for x in (q,a,title,model))):continue
        if feedback is None or _private(feedback,secret):fid,rating,outcome=None,"none","unknown"
        item=dict(conversationId=tid,model=model,promptId=uid,answerId=aid,feedbackId=fid,outcome=outcome)
        measured,mid=_measure(con,item,a,"reported_outcome",now,secret)
        state={"positive":"reported_success","negative":"reported_failure","unknown":"unknown"}[measured]
        category=categories[kind];category["observed"]+=1
        if mid and state!="unknown":category["reported"]+=1
        if len(history)>=12:more=True;continue
        sources=[dict(conversationId=tid,messageId=uid,label="Вопрос"),dict(conversationId=tid,messageId=aid,label="Ответ")]
        if mid and state!="unknown":sources.append(dict(conversationId=tid,messageId=mid,label="Отзыв о результате"))
        history.append(dict(kind=kind,label=LABELS[kind],model=model,when=when.isoformat(),outcome=state,sources=sources))
    return dict(categories=list(categories.values()),history=history,limited=more,scope="applied_local_checks",modelEvaluated=False)
