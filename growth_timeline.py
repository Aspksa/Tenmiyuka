"""Read-only local evidence for the existing growth tree; not an ability score.

Dates use UTC calendar days. Reports belong to the date they were made, not the
date of the advice. Applications and period counts refer only to retained,
single-selection trials for a currently valid note/version; multiple attached
notes cannot be attributed separately. No background job, raw quote, or model.
"""
from datetime import datetime, timedelta, timezone

from cloudru import ChatError
from lesson_review import _ID, _MODEL, _single_advice, _trial_entries
from local_retrieval import _private


def _now():
    return datetime.now(timezone.utc)


def _stamp(raw, now):
    if not isinstance(raw, str) or len(raw)>45:
        return None
    try:
        ts=datetime.fromisoformat(raw)
        if ts.tzinfo is None:return None
        ts=ts.astimezone(timezone.utc)
        return ts if ts<=now else None
    except (ValueError,TypeError,OverflowError):
        return None


def _counters():
    return dict(turns=0,applications=0,success=0,failure=0,liked=0,disliked=0)


def _reported(con, r, answer, now, secret):
    # The receipt retains at most one immediate reaction. A later grounded
    # outcome can coexist with a "liked" rating; do not make a new receipt.
    # Return at most one unambiguous report for each question. Conflicting
    # later outcomes stay undecided; never turn uncertainty into success.
    fid=r["feedbackId"];safe=[]
    if fid is not None and r["outcome"] in ("reported_success","reported_failure"):
        found=con.execute("SELECT created_utc FROM messages WHERE id=? AND role='user' AND conversation_id=?",
                          (fid,r["conversationId"])).fetchone()
        if found and (ts:=_stamp(found[0],now)):
            safe.append((r["outcome"],fid,ts))
    hits=con.execute("""SELECT e.detail,e.message_id,e.quote,u.content,u.created_utc
        FROM experience_candidates e JOIN messages u ON u.id=e.message_id AND u.conversation_id=e.cid
        JOIN experience_sources x ON x.candidate_id=e.id AND x.message_id=e.message_id
        WHERE e.cid=? AND e.kind='feedback' AND e.detail IN('success','failure')
        AND e.prior_id=? AND e.prior_quote=? AND e.message_id>? AND e.closed=0 AND e.superseded=0
        AND e.status IN('pending','accepted') AND u.role='user' AND u.model=?
        ORDER BY e.message_id DESC LIMIT 4""",
        (r["conversationId"],r["answerId"],answer,r["answerId"],r["model"])).fetchall()
    for kind,mid,quote,body,when in hits:
        if quote!=body.strip() or _private(body,secret):continue
        ts=_stamp(when,now)
        if ts:safe.append(("reported_"+kind,mid,ts))
    if len(hits)>=4 or len({p[0] for p in safe})>1:return None,True
    return (min(safe,key=lambda hit:hit[1]) if safe else None),False


def growth_timeline(con,cid="",secret=None):
    """Call within the caller's read transaction, with current secret for exclusion."""
    if not isinstance(cid,str) or (cid and not _ID.fullmatch(cid)):raise ChatError("Некорректный диалог.")
    now=_now(); today=now.date()
    periods={};events=[];pending=[];buckets={};daily={}
    def add(model,ts,field,ref):
        age=(today-ts.date()).days
        if 0<=age<30:
            day=ts.date().isoformat()
            row=daily.setdefault((model,day),dict(day=day,**_counters(),sources=[],moreSources=False))
            row[field]+=1
            if row[field]<=2:
                row["sources"].append(dict(metric=field,**ref))
            else:
                row["moreSources"]=True
        for days in (7,30):
            if not 0<=age<2*days:continue
            k=model,days
            if k not in periods:
                periods[k]=dict(model=model,days=days,label="7 дней" if days==7 else "30 дней",
                    current=_counters(),previous=_counters(),currentFrom=str(today-timedelta(days=days-1)),
                    previousFrom=str(today-timedelta(days=days*2-1)),through=str(today))
            periods[k]["current" if age<days else "previous"][field]+=1

    # reflection_turns is a retained, prospective sample (globally <=512).
    # Read a bounded number of recent sources and apply the current secret
    # filter again. Their raw content is never included in the response.
    rows=con.execute("""SELECT r.model,a.created_utc,a.content,p.content,c.title,r.cid,r.answer_id
        FROM reflection_turns r JOIN messages a ON a.id=r.answer_id AND a.conversation_id=r.cid
        AND a.role='assistant' AND a.model=r.model JOIN messages p ON p.id=r.prompt_id
        AND p.conversation_id=r.cid AND p.role='user' AND p.model=r.model JOIN conversations c ON c.id=r.cid """
        +("WHERE r.cid=? " if cid else "")+"ORDER BY r.answer_id DESC LIMIT 129",(cid,) if cid else ()).fetchall()
    for model,raw,answer,prompt,title,tid,aid in rows[:128]:
        ts=_stamp(raw,now)
        if not ts or not _MODEL.fullmatch(model) or any(_private(x,secret) for x in (model,answer,prompt,title)):continue
        add(model,ts,"turns",dict(conversationId=tid,messageId=aid,answerId=aid))
    trials=_trial_entries(con,cid,secret)
    for r in trials["entries"]:
        if not r["singleSelection"]:continue
        aid=r["answerId"]; tid=r["conversationId"]; model=r["model"]
        source=con.execute("""SELECT a.created_utc,a.content,c.title FROM messages a JOIN conversations c
            ON c.id=a.conversation_id WHERE a.id=? AND c.id=?""",(aid,tid)).fetchone()
        if not source or _private(source[2],secret):continue
        when=_stamp(source[0],now)
        if not when:continue
        if r["sourceId"] and r["sourceId"]!=tid:
            origin=con.execute("SELECT title FROM conversations WHERE id=?",(r["sourceId"],)).fetchone()
            if not origin or _private(origin[0],secret):continue
        label=r["text"] if not r["text"].startswith("Урок:") else "Подтверждённый урок"
        item=dict(memoryId=r["memoryId"],version=r["version"],model=model,label=label,
                  answerId=aid,promptId=r["promptId"],conversationId=tid)
        def ref(mid):
            return dict(conversationId=tid,messageId=mid,answerId=aid,memoryId=r["memoryId"],version=r["version"])
        def event(kind,mid,ts):
            events.append(dict(item,kind=kind,messageId=mid,when=ts.isoformat()))
        event("applied",aid,when);add(model,when,"applications",ref(aid))
        key=r["memoryId"],r["version"],model
        g=buckets.setdefault(key,dict(samples=0,allDays=set(),signals=[],**{k:item[k] for k in ("memoryId","version","model","label")}))
        g["samples"]+=1;g["allDays"].add(when.date())
        def signal(k,mid,ts):
            g["signals"].append((k,when.date(),dict(conversationId=tid,messageId=mid,answerId=aid,when=ts.isoformat())))
        fm={"one_question_limit_met":"format_met","one_question_limit_exceeded":"format_exceeded"}.get(r["formatCheck"])
        if fm:event(fm,aid,when);signal(fm,aid,when)
        fid=r["feedbackId"];rating=r["rating"]
        if rating in {"like","dislike"} and fid:
            fr=con.execute("SELECT created_utc FROM messages WHERE id=?",(fid,)).fetchone()
            date=_stamp(fr[0],now) if fr else None
            if date and date>=when:
                field="liked" if rating=="like" else "disliked"
                event(field,fid,date);add(model,date,field,ref(fid))
        result,conflict=_reported(con,r,source[1],now,secret)
        if result and result[2]>=when:
            kind,mid,tm=result
            event(kind,mid,tm);signal(kind,mid,tm);add(model,tm,"success" if kind=="reported_success" else "failure",ref(mid))
        elif not conflict and len(source[1])<=300 and _single_advice(source[1]):
            pending.append(dict(item,when=when.isoformat(),rating=rating))
    durable=[]
    for g in buckets.values():
        signals=g.pop("signals");all_days=g.pop("allDays")
        g["distinctDays"]=len(all_days)
        # Compare like with like: don't combine one practical success with a
        # punctuation check and claim a repeated effect. A single conflicting
        # signal in the same dimension prevents a "repeated success" badge.
        states=[("reported_failure","review","О неудаче отдельно сообщили после двух применений."),
                ("format_exceeded","review","В двух ответах превышен лимит вопросов."),
                ("reported_success","repeated","Есть сообщения об успехе в разные дни применения. Это не доказательство причины."),
                ("format_met","repeated","Лимит вопросов соблюдался в разные дни применения. Это проверка формы, не общей пользы.")]
        chosen=[];state="insufficient";reason="Пока недостаточно сопоставимых наблюдений в разные дни."
        for k,st,detail in states:
            hits=[s for s in signals if s[0]==k]
            if len({s[2]["answerId"] for s in hits})<2:continue
            if st=="repeated" and len({s[1] for s in hits})<2:continue
            if st=="repeated" and any(s[0]=={"reported_success":"reported_failure","format_met":"format_exceeded"}[k] for s in signals):continue
            chosen=hits;state=st;reason=detail;break
        if not chosen:chosen=signals
        durable.append(dict(g,state=state,reason=reason,sources=[s[2] for s in chosen[:4]]))
    events.sort(key=lambda e:(e["when"],e["messageId"]),reverse=True)
    pending.sort(key=lambda e:e["when"],reverse=True)
    priority={"review":0,"repeated":1,"insufficient":2}
    durable.sort(key=lambda e:(priority[e["state"]],-e["samples"],e["model"],e["memoryId"]))
    # Missing days are deliberately absent. A displayed zero means no retained
    # event of this type in the measured window, NOT zero ability or all-time use.
    dated={}
    for (model,day),rec in sorted(daily.items()):
        dated.setdefault(model,[]).append(rec)
    for (model,days),p in periods.items():
        p["series"]=[rec for rec in dated.get(model,()) if rec["day"]>=p["currentFrom"]]
    from growth_priorities import timeline_steps
    steps=timeline_steps(durable,pending)
    return dict(periods=sorted(periods.values(),key=lambda x:(x["model"],x["days"])),
                pendingOutcomes=pending[:8],durability=durable[:12],history=events[:24],nextSteps=steps,
                limits=dict(trials=32,reflections=128,moreReflections=len(rows)>128,
                    moreTrials=bool(trials["more"]) ,moreHistory=len(events)>24,
                    morePending=len(pending)>8,moreGroups=len(durable)>12,timezone="UTC"))
