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
                scope="local_observations",modelEvaluated=False,transfer=transfer_lab(con,selected,secret))

# Transfer observations are separate from exact before/after comparisons: a
# rule chosen on two different tasks can be checked in both, but that is not
# evidence that the rule *caused* the result. No new lesson is created here.
# For a changed condition we require the author to name one and keep the
# objective identical. No guessed task classification or semantic matching.
_NAMED_CONDITION = re.compile(r"\s*задача:\s*([^;\n]+?)[;\n]+\s*условие:\s*([^;\n]+)\s*", re.I)
_TRANSFER_LITERAL = re.compile(r'[«»“”"`<>]|https?://|[^\w\s.,;:?!—–-]',re.I)
_TRANSFER_STOP = _GENERIC | {"задача","условие","срочно","теперь","сегодня","вчера","очень","чуть","сильнее","точно","лучше"}


def _transfer_words(text):
    # Use this only to collapse literal punctuation/case and simple repeated
    # words. It is not a synonym model and cannot establish independence.
    return tuple(re.findall(r"[\w-]+",text.casefold().replace("ё","е")))


def _transfer_task(prompt):
    from growth_comparison import _concrete_task
    if not isinstance(prompt,str) or not 1<=len(prompt)<=900 or _TRANSFER_LITERAL.search(prompt):return None
    if m:=_NAMED_CONDITION.fullmatch(prompt):
        task,condition=m.groups()
        if not _concrete_task(task) or not _anchored(condition):return None
        objective=_transfer_words(task)
        changed=_transfer_words(condition)
        if len(changed)>24:return None
        # Preserve the literal objective, collapse reorderings of condition
        # terms (word order alone is not a proven new circumstance).
        return "condition",objective,tuple(sorted(set(changed)))
    if re.match(r"\s*задача:",prompt,re.I) or not _concrete_task(prompt):return None
    words={w for w in _transfer_words(prompt) if len(w)>=4 and not w.isdigit() and w not in _TRANSFER_STOP}
    if not words:return None
    return "task",(),tuple(sorted(words))


def _distinct_contexts(keys,kind):
    if len(keys)<2:return False
    if kind=="condition":return True  # exact distinct, explicitly named
    # Nested phrases or a trivial addition to the same words do not constitute
    # independently different tasks. Require lexical differences on both
    # sides. The display explicitly calls this a literal distinction.
    for i,a in enumerate(keys):
        aset=set(a)
        for b in keys[i+1:]:
            bset=set(b)
            if aset<=bset or bset<=aset or len(aset&bset)*4>=len(aset|bset)*3:
                return False
    return True


def _transfer_status(contexts,distinct):
    if not distinct or any(r["unknown"] or not (r["positive"]+r["negative"]) for r in contexts):return "insufficient"
    positive=any(r["positive"] for r in contexts);negative=any(r["negative"] for r in contexts)
    if positive and negative:return "mixed"
    return "consistent_positive" if positive else "consistent_negative"


def _transfer_controls():
    a=_transfer_task("Как проверить журнал запуска?")
    b=_transfer_task("Как подготовить архив репетиции?")
    same=_transfer_task("КАК проверить журнал запуска?!")
    c=_transfer_task("Задача: Как проверить журнал запуска?; Условие: интернет отключен")
    d=_transfer_task("Задача: Как проверить журнал запуска?; Условие: интернет доступен")
    e=_transfer_task("Задача: Как подготовить архив репетиции?; Условие: интернет доступен")
    cases=(
        ("distinct_tasks","Разные прямо названные задачи",bool(a and b and a==same and _distinct_contexts([a[2],b[2]],"task")) and not _transfer_task("А что дальше?"),"Повтор одной формулировки и короткая отсылка не считаются переносом."),
        ("changed_condition","Общий замысел, разные условия",bool(c and d and e and c[:2]==d[:2] and c[2]!=d[2] and c[:2]!=e[:2]),"Сравниваются только прямо названные условия одной цели."),
        ("unknown_context","Неизвестный результат",_transfer_status([dict(positive=1,negative=0,unknown=0),dict(positive=0,negative=0,unknown=1)],True)=="insufficient","Неизвестный итог другой задачи не является успехом."),
        ("mixed_context","Неудача при переносе",_transfer_status([dict(positive=1,negative=0,unknown=0),dict(positive=0,negative=1,unknown=0)],True)=="mixed","Неудача сохраняется; причина эффекта не устанавливается."),
        ("one_context","Единственная задача",_transfer_status([dict(positive=2,negative=0,unknown=0)],False)=="insufficient","Несколько проб одной задачи не доказывают перенос."),
    )
    return [dict(key=k,label=l,passed=bool(ok),detail=d) for k,l,ok,d in cases]


def transfer_lab(con,selected,secret=None):
    """Use only the current, exact selected receipt and its intact evidence.

    Compare literal task formulations (not proof of semantic independence) or
    named conditions. Identical formulation, current rule, and model collapse
    into one context even across conversations. Labels disclose no prompt text.
    Every known outcome is a narrow existing measurement, never a guess about
    the model's learning; a format check is not success of work.
    """
    from experience import _real_advice
    now=_now();groups={};more=bool(selected["more"])
    for row in selected["entries"]:
        if not row["singleSelection"]:continue
        tid,model,ident,version=(row[k] for k in ("conversationId","model","memoryId","version"))
        origin=con.execute("""SELECT p.content,a.content,c.title,c0.title FROM messages p
            JOIN messages a ON a.id=? AND a.role='assistant' AND a.model=? AND a.conversation_id=p.conversation_id
            JOIN conversations c ON c.id=p.conversation_id LEFT JOIN conversations c0 ON c0.id=?
            WHERE p.id=? AND p.role='user' AND p.model=a.model AND p.conversation_id=?""",
            (row["answerId"],model,row["sourceId"],row["promptId"],tid)).fetchone()
        if (not origin or not _MODEL.fullmatch(model) or any(_private(x,secret) for x in (*origin[:3],origin[3] or ""))
                or (row["sourceId"] is not None and origin[3] is None)
                or not _real_advice(con,tid,row["answerId"])):continue
        parsed=_transfer_task(origin[0])
        note=_lesson(con,ident,version,secret)
        if not parsed or not note:continue
        kind,objective,context=parsed
        key=(ident,version,model,kind,objective)
        if key not in groups:
            if len(groups)>=12:more=True;continue
            groups[key]=dict(memoryId=ident,version=version,model=model,label=note[0] if not note[0].startswith("Урок:") else "Подтверждённый урок",
                            metric="question_limit" if note[1]==("question-count","one") else "reported_outcome",kind=kind,
                            contexts={},negative=[],capped=False,
                            ruleSource=(dict(conversationId=note[2],messageId=note[3],memoryId=ident,version=version)
                                        if isinstance(note[2],str) and type(note[3]) is int and note[3]>0 else None))
        g=groups[key]
        if context not in g["contexts"]:
            if len(g["contexts"])>=6:more=True;g["capped"]=True;continue
            g["contexts"][context]=dict(kind=kind,label=("Условие " if kind=="condition" else "Задача ")+str(len(g["contexts"])+1),**_bucket(),sources=[])
        bucket=g["contexts"][context]
        value,mid=_measure(con,row,origin[1],g["metric"],now,secret)
        if g["metric"]=="reported_outcome" and mid is not None:
            # A single author's report cannot independently verify two answers.
            # Even a contradictory active association forces abstention; don't
            # choose the favorable one or attempt to repair historical records.
            associated=con.execute("""SELECT answer_id FROM lesson_trials WHERE feedback_id=?
                UNION SELECT answer_id FROM reflection_turns WHERE feedback_id=?
                UNION SELECT prior_id FROM experience_candidates WHERE message_id=? AND kind='feedback'
                AND detail IN ('success','failure') AND closed=0 AND superseded=0
                AND status IN ('pending','accepted')""",(mid,mid,mid))
            if any(answer_id!=row["answerId"] for (answer_id,) in associated):
                value,mid="unknown",None
        bucket[value]+=1
        ref=_proof(row,mid)
        if len(bucket["sources"])<4:bucket["sources"].append(dict(ref,observation=value))
        else:more=True
        if value=="negative":g["negative"].append(ref)
    out=[]
    for g in groups.values():
        contexts=g["contexts"];negative=g.pop("negative")
        capped=g.pop("capped")
        g["status"]=_transfer_status(list(contexts.values()),not (capped or selected["more"]) and _distinct_contexts(list(contexts),g["kind"]))
        # A failure is an invitation to review, not a diagnosis of why it
        # happened. Do not frame an explicit limit violation as task failure.
        g["review"]=None
        if negative:
            fmt=g["metric"]=="question_limit"
            g["review"]=dict(kind="format" if fmt else "outcome",
               label="Проверить, почему превышен выбранный лимит вопросов." if fmt else "Уточнить причину неудачи со слов автора: пока она неизвестна.",sources=negative[:4])
        g["contexts"]=list(contexts.values())
        out.append(g)
    # Keep groups with multiple observed contexts visible before one-case
    # gaps, not groups with good outcomes before bad ones.
    out.sort(key=lambda g:-int(len(g["contexts"])>=2))
    return dict(groups=out[:6],controls=_transfer_controls(),limited=bool(more or len(out)>6),scope="local_observations",modelEvaluated=False)
