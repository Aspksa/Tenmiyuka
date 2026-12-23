"""Observations of completed work, not a model contest. Local read-only views.

A first-turn receipt is issued at send time, never inferred retrospectively.
Only the effective system instruction is fingerprinted. No copies of prompts,
ratings, model replies, source text or credentials are kept in this table.
"""
from hashlib import sha256
import re

COMPARISON_MIGRATION=(
    """CREATE TABLE comparison_receipts(
       answer_id INTEGER PRIMARY KEY REFERENCES reflection_turns(answer_id) ON DELETE CASCADE,
       system_profile TEXT NOT NULL CHECK(length(system_profile)=64))""",
)


def plain_profile(messages,text):
    if (not isinstance(messages,(list,tuple)) or len(messages)!=2 or not isinstance(text,str)
            or not text or not all(isinstance(m,dict) and set(m)=={"role","content"} for m in messages)
            or messages[0]["role"]!="system" or not isinstance(messages[0]["content"],str)
            or not messages[0]["content"] or messages[1]!={"role":"user","content":text}):return None
    return sha256(messages[0]["content"].encode("utf-8")).hexdigest()


def record_profile(con,profile,uid,aid,cid,refs):
    if not isinstance(profile,str) or not re.fullmatch("[0-9a-f]{64}",profile) or refs:return
    # Redundant storage-side preconditions: direct appends/recovered history
    # without explicit send-time evidence, model switches, and selected notes
    # must not silently become experimental controls.
    con.execute("""INSERT OR IGNORE INTO comparison_receipts(answer_id,system_profile)
        SELECT r.answer_id,? FROM reflection_turns r WHERE r.answer_id=? AND r.prompt_id=?
        AND r.cid=? AND r.unselected=1 AND r.prompt_id=(SELECT min(id) FROM messages WHERE conversation_id=r.cid)""",
        (profile,aid,uid,cid))


_TASK_LEAD=re.compile(r"^(?:(?:пожалуйста,? )?(?:как|где|почему|зачем|когда|сколько|како[йяеи]|какие|что|чем|"
                      r"сравни|объясни|подскажи|напиши|проверь|помоги|составь|подготовь|покажи|"
                      r"предложи|найди|расскажи|перепиши|сократи|разбери|придумай|сделай|"
                      r"хочу|нужно|цель)|(?:можно|можешь) ли)\b",re.I)
_EMPTY_TOPIC={"дела","делать","делаем","дальше","нужно","можно","просто","сюда","потом","начать",
              "нового","сейчас","происходит","вновь","еще","это","пожалуйста","снова","помочь",
              "вопрос","ответ","тебя","меня","тут","здесь","там","думаешь","сказать","проверить","быть"}


def _concrete_task(q):
    from growth_lab import _anchored
    if not _anchored(q) or not (lead:=_TASK_LEAD.match(q.strip())):return False
    return any(len(w)>=3 and w not in _EMPTY_TOPIC for w in re.findall(r"[\w-]+",q.strip()[lead.end():].casefold().replace("ё","е")))


def _comparison_status(rows):
    if len(rows)<2 or any(r["unknown"] or not (r["success"]+r["failure"]) for r in rows):return "insufficient"
    return "mixed" if any(r["success"] for r in rows) and any(r["failure"] for r in rows) else "observed"


def _controls():
    text="Как восстановить макет романа?"
    pair=[{"role":"system","content":"Учебная роль."},{"role":"user","content":text}]
    cases=(("self_contained","Самостоятельное задание",_concrete_task(text) and not _concrete_task("А с этим что дальше?") and not _concrete_task("Как дела?"),
            "Краткая ссылка без названной задачи не образует сравнимую пару."),
           ("same_payload","Одинаковые материалы",
            bool(plain_profile(pair,text)) and not plain_profile(pair+[pair[-1]],text)
            and not plain_profile(pair,text+" Ещё вопрос?"),
            "Лишняя реплика и несовпадающий фактический запрос исключаются."),
           ("unconfirmed","Неопределённый исход",
            _comparison_status([dict(unknown=0,success=1,failure=0),dict(unknown=1,success=0,failure=0)])=="insufficient",
            "Отсутствие результата у второй модели не означает, что первая лучше."))
    return [dict(key=k,label=l,passed=bool(ok),detail=d) for k,l,ok,d in cases]


def _cross_models(con,cid,secret,now):
    from growth_lab import _measure,_proof
    from local_retrieval import _private
    from cloudru import valid_model_id
    rows=con.execute("""SELECT r.cid,r.model,r.prompt_id,r.answer_id,r.feedback_id,r.rating,r.outcome,
             p.content,a.content,f.content,c.title,x.system_profile FROM comparison_receipts x
        JOIN reflection_turns r ON r.answer_id=x.answer_id AND r.unselected=1
        JOIN conversations c ON c.id=r.cid JOIN messages p ON p.id=r.prompt_id AND p.role='user'
           AND p.conversation_id=r.cid AND p.model=r.model
        JOIN messages a ON a.id=r.answer_id AND a.role='assistant' AND a.conversation_id=r.cid AND a.model=r.model
        LEFT JOIN messages f ON f.id=r.feedback_id AND f.role='user' AND f.conversation_id=r.cid AND f.model=r.model
        WHERE p.id=(SELECT min(id) FROM messages WHERE conversation_id=r.cid) """
        +(" AND r.cid=? " if cid else "")+" ORDER BY r.answer_id DESC LIMIT 129",(cid,) if cid else ()).fetchall()
    groups={};more=len(rows)>128
    for tid,model,uid,aid,fid,rating,outcome,q,answer,feedback,title,profile in rows[:128]:
        if not valid_model_id(model) or not _concrete_task(q) or any(_private(x,secret) for x in (q,answer,title,model)):continue
        if feedback is None or _private(feedback,secret):fid,rating,outcome=None,"none","unknown"
        item=dict(conversationId=tid,promptId=uid,answerId=aid,feedbackId=fid,outcome=outcome,model=model)
        val,mid=_measure(con,item,answer,"reported_outcome",now,secret)
        bucket=groups.setdefault((q,profile),{}).setdefault(model,
                dict(model=model,success=0,failure=0,unknown=0,liked=0,disliked=0,sources=[]))
        field={"negative":"failure","positive":"success","unknown":"unknown"}[val]
        bucket[field]+=1
        if rating in {"like","dislike"}:bucket["liked" if rating=="like" else "disliked"]+=1
        if len(bucket["sources"])<4:
            bucket["sources"].append(dict(_proof(item,mid),outcome=field,rating=rating,ratingMessageId=fid if rating!="none" else None))
        else:more=True
    # One uncovered task must not crowd genuine comparable tasks off-screen.
    # An unpaired task is an evidence gap, not a contest between different prompts.
    result=[]
    for group in sorted(groups.values(),key=lambda g:-int(len(g)>1)):
        entries=list(group.values())
        if len(result)>=8:more=True;break
        if len(entries)>6:more=True
        result.append(dict(status=_comparison_status(entries),models=entries[:6],sameTask=True))
    return result,more


def _retries(con,selected,secret,now):
    """Only explicit failures followed immediately by the same task and a new
    committed answer in the same model/thread and with the same single lesson.
    These are chronological case notes, not an instruction to re-run anything.
    """
    from growth_lab import _measure,_proof
    from lesson_review import _single_advice
    from local_retrieval import _private
    from experience import _norm
    previous={};out=[];more=False
    for row in reversed(selected["entries"]):
        if not row["singleSelection"]:continue
        cid,uid,aid,model,ident,version=(row[k] for k in ("conversationId","promptId","answerId","model","memoryId","version"))
        got=con.execute("""SELECT p.content,a.content,c.title,origin.title FROM messages p
           JOIN messages a ON a.id=? AND a.role='assistant' AND a.model=p.model
           JOIN conversations c ON c.id=a.conversation_id LEFT JOIN conversations origin ON origin.id=?
           WHERE p.id=? AND p.role='user' AND p.conversation_id=c.id AND p.model=? AND c.id=?""",
           (aid,row["sourceId"],uid,model,cid)).fetchone()
        if not got or any(_private(v,secret) for v in (*got[:3],got[3] or "")):continue
        q,ans=got[:2]
        if not _concrete_task(q) or len(ans)>300 or not _single_advice(ans):continue
        value,fid=_measure(con,row,ans,"reported_outcome",now,secret)
        key=(cid,model,ident,version,q)
        before=previous.pop(key,None)
        if before is not None:
            prior,failed,old=before
            # Verify exact intervening explicitly negative user report and its
            # acknowledgement; no skipped visible exchange, unrelated topic,
            # model change or privately filtered acknowledgement.
            middle=con.execute("""SELECT id,role,content,model FROM messages WHERE conversation_id=?
                AND id>? AND id<? ORDER BY id LIMIT 3""",(cid,prior["answerId"],uid)).fetchall()
            if (len(middle)==2 and middle[0][0]==failed and [r[1] for r in middle]==["user","assistant"]
                    and all(m[3]==model and not _private(m[2],secret) for m in middle)):
                out.append(dict(memoryId=ident,version=version,model=model,
                           label="Повтор той же задачи после сообщения о неудаче",
                           status={"positive":"reported_success","negative":"reported_failure","unknown":"unknown"}[value],
                           changedAnswer=_norm(old)!=_norm(ans),**{"from":_proof(prior,failed),"to":_proof(row,fid)}))
        if value=="negative" and fid:previous[key]=(row,fid,ans)
    if len(out)>8:more=True
    return out[-8:][::-1],more


def model_comparison(con,cid,selected,secret=None):
    from growth_timeline import _now
    now=_now();groups,more=_cross_models(con,cid,secret,now);retries,cap=_retries(con,selected,secret,now)
    return dict(groups=groups,retries=retries,controls=_controls(),scope="local_observations",
                limited=bool(more or cap or selected["more"]),modelEvaluated=False)
