"""Small matched cases from real retained receipts; not a controlled experiment.

Same literal task, conversation, actual model and note version. Observations before
the very first attachment must come from prospective, unselected turns. Dates,
titles and source prose are never part of the JSON. No rules are enacted here.
"""
import re
from growth_timeline import _now, _reported
from lesson_review import _MODEL, _RESULT, _format, _lesson, _single_advice, _style_receipt
from local_retrieval import _private

# Identical follow-ups such as "Что дальше?" could describe wholly different
# tasks even in one thread. Do not treat them as comparable baselines.
_CONTEXT_ONLY = re.compile(
    r"\b(?:это(?:т|го|му|м|й)?|эта|эту|эти|того|этим|такой|такое|сюда|"
    r"он[аи]?|него|не[её]|тут|там|выше|ниже|прежн\w*|предыдущ\w*|дальше)\b", re.I)
_GENERIC = set("как какой какая какие что чего чем когда кто мне нас этом тогда теперь еще ещё дальше "
               "сделай сделаем сделаем делай делать надо можно нужно помочь помоги снова заново "
               "пожалуйста ответь скажи подскажи проверить проверь начать найти исправить попробуй".split())


def _anchored(q):
    return (3 <= len(q) <= 900 and not _CONTEXT_ONLY.search(q)
            and any(len(w)>=4 and w not in _GENERIC for w in re.findall(r"[\w-]+",q.lower())))


def _bucket():
    return dict(positive=0,negative=0,unknown=0)


def _status(b,a):
    # A missing baseline, conflicting outcomes, or an unreported use must not
    # become a claim of benefit through a percentage over just the known rows.
    if b["unknown"] or a["unknown"] or not sum(b.values()) or not sum(a.values()):
        return "insufficient"
    if (b["positive"] and b["negative"]) or (a["positive"] and a["negative"]):return "mixed"
    if bool(a["positive"])==bool(b["positive"]):return "unchanged"
    return "positive_shift" if a["positive"] else "negative_shift"


def _measure(con,row,answer,metric,now,secret,cutoff=None):
    if metric=="question_limit":
        flag=_format(("question-count","one"),answer)
        return ({"one_question_limit_met":"positive","one_question_limit_exceeded":"negative"}.get(flag,"unknown"),None)
    if len(answer)>300 or not _single_advice(answer):return "unknown",None
    report,ambiguous=_reported(con,row,answer,now,secret)
    if ambiguous or not report or (cutoff is not None and report[1]>=cutoff):return "unknown",None
    return ("positive" if report[0]=="reported_success" else "negative"),report[1]


def _proof(row,feedback=None):
    return dict(conversationId=row["conversationId"],messageId=feedback or row["answerId"],
                promptId=row["promptId"],answerId=row["answerId"])


def _controls():
    # Fixed local question/answer/feedback; the same production classifiers
    # decide expected failure, unknown, and an ambiguous question-mark count.
    cases=(
        ("failure","Явный неуспех","Открой журнал.","Не помогло.","negative"),
        ("approval","Одобрение без проверки","Открой журнал.","Мне понравился ответ.","unknown"),
        ("ambiguous_advice","Два действия, один отзыв","Открой журнал и проверь программу.","Помогло.","unknown"),
        ("compound_questions","Лимит вопросов","Начнём с письма? Или с главы?",None,"negative"),
        ("quoted_questions","Вопросы внутри цитаты","Он написал: «Кто? Где?»",None,"unknown"))
    out=[]
    from experience import _norm
    for key,label,reply,feedback,expected in cases:
        if feedback is None:
            v=_format(("question-count","one"),reply)
            actual={"not_checked":"unknown","one_question_limit_exceeded":"negative","one_question_limit_met":"positive"}.get(v,"unrecognized")
        else:
            result=_RESULT.fullmatch(_norm(feedback))
            actual=("negative" if result["neg"] else "positive") if result and _single_advice(reply) else "unknown"
        detail={"negative":"Неуспех должен быть виден.","unknown":"Недостаточно данных; успех не присваивается."}[expected]
        out.append(dict(key=key,label=label,passed=actual==expected,detail=detail))
    return out


def lesson_lab(con,selected,secret=None):
    cases={};now=_now();more=selected["more"]
    for row in selected["entries"]:
        if not row["singleSelection"]:continue
        tid,model,ident,version=(row[k] for k in ("conversationId","model","memoryId","version"))
        source=con.execute("""SELECT p.content,a.content,c.title,c0.title FROM messages p
           JOIN messages a ON a.id=? AND a.role='assistant' AND a.model=?
           JOIN conversations c ON c.id=a.conversation_id LEFT JOIN conversations c0 ON c0.id=?
           WHERE p.id=? AND p.role='user' AND p.conversation_id=c.id AND p.model=a.model AND c.id=?""",
           (row["answerId"],model,row["sourceId"],row["promptId"],tid)).fetchone()
        if (not source or not _MODEL.fullmatch(model) or not _anchored(source[0])
                or any(_private(x,secret) for x in (*source[:3],source[3] or ""))):continue
        q,ans=source[:2]
        key=(tid,model,ident,version,q)
        if key not in cases:
            if len(cases)>=12:more=True;continue
            note=_lesson(con,ident,version,secret)
            if not note:continue
            metric="question_limit" if note[1]==("question-count","one") else "reported_outcome"
            g=cases[key]=dict(memoryId=ident,version=version,model=model,conversationId=tid,
                       label=note[0] if not note[0].startswith("Урок:") else "Подтверждённый урок",metric=metric,
                       before=_bucket(),after=_bucket(),sources=dict(before=[],after=[]),issues=[],observations={},slot=note[1])
            first=con.execute("""SELECT min(t.prompt_id) FROM lesson_trials t JOIN messages a ON a.id=t.answer_id
                WHERE t.note_id=? AND t.version=? AND a.model=? AND a.conversation_id=?""",(ident,version,model,tid)).fetchone()[0]
            # Bounded by reflection_turns' global retention (512). LIMIT is
            # after exact comparison, not cherry-picked by outcome/format.
            baseline=con.execute("""SELECT r.answer_id,r.prompt_id,r.feedback_id,r.outcome,a.content,f.content
                FROM reflection_turns r JOIN messages p ON p.id=r.prompt_id AND p.conversation_id=r.cid
                  AND p.role='user' AND p.model=r.model JOIN messages a ON a.id=r.answer_id AND a.conversation_id=r.cid
                  AND a.role='assistant' AND a.model=r.model LEFT JOIN messages f ON f.id=r.feedback_id
                  AND f.conversation_id=r.cid AND f.role='user' AND f.model=r.model
                WHERE r.unselected=1 AND r.cid=? AND r.model=? AND r.answer_id<? AND p.content=?
                ORDER BY r.answer_id DESC LIMIT 5""",(tid,model,first,q)).fetchall()
            if len(baseline)>4:more=True
            for aid,uid,fid,outcome,ans0,raw in baseline[:4]:
                if _private(ans0,secret):continue
                if raw is None or _private(raw,secret):fid,outcome=None,"unknown"
                b=dict(conversationId=tid,answerId=aid,promptId=uid,feedbackId=fid,outcome=outcome,model=model)
                value,mid=_measure(con,b,ans0,metric,now,secret,first)
                g["before"][value]+=1;g["sources"]["before"].append(_proof(b,mid))
        g=cases[key]
        value,mid=_measure(con,row,ans,g["metric"],now,secret)
        g["after"][value]+=1
        proof=_proof(row,mid)
        if len(g["sources"]["after"])<4:g["sources"]["after"].append(proof)
        else:more=True
        if value=="negative":
            cause="format" if g["metric"]=="question_limit" else "outcome"
            g["observations"].setdefault(cause,[]).append(proof)
        correction=_style_receipt(con,row,g["slot"],secret)
        if correction:g["observations"].setdefault("correction",[]).append(_proof(row,correction))
    labels={"outcome":"Два отдельных сообщения о неудаче; причина пока неизвестна.",
            "format":"В разных ответах превышен тот же лимит вопросов.",
            "correction":"После разных ответов автор отдельно указал на ту же ошибку стиля."}
    for g in cases.values():
        g.pop("slot")
        for reason,refs in g.pop("observations").items():
            if len({r["answerId"] for r in refs})>=2:
                g["issues"].append(dict(kind=reason,label=labels[reason],sources=refs[:4]))
        g["status"]=_status(g["before"],g["after"]);g["unknownAfter"]=g["after"]["unknown"]
    return dict(comparisons=list(cases.values()),controls=_controls(),limited=bool(more),
                scope="local_observations",modelEvaluated=False)
