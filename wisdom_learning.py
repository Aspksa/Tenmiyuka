"""Evidence-based curriculum over the existing local, validated read snapshot.

This is a projection, not a second store, a semantic evaluator, model
training, or a scheduler. A lack of evidence is not a lack of intelligence.
All chronology is retained SQLite message order, not a fabricated timestamp.
"""
from collections import defaultdict

from growth_priorities import _ref
from growth_lab import _status

_METRICS={"reported_outcome":"Практический результат со слов автора",
          "question_limit":"Соблюдение лимита вопросов"}
_KEYS=("positive","negative","unknown")
_CHECK_SCOPE="local_fixtures"


def _counts(value):
    return {k:value.get(k,0) for k in _KEYS}


def _total(value):
    return sum(value[k] for k in _KEYS)


def _refs(rows):
    # Keep only the navigation data and explicit observation. Never copy a
    # raw prompt, quoted lesson, advice, or a user/model identity from prose.
    result=[]
    for row in rows:
        ref=_ref(row)
        if not ref or type(row.get("answerId")) is not int or row["answerId"]<=0:
            continue
        if type(row.get("promptId")) is int and row["promptId"]>0:
            ref["promptId"]=row["promptId"]
        if row.get("observation") in _KEYS:
            ref["observation"]=row["observation"]
        result.append(ref)
    return result


def _complete(counts,refs,metric):
    # Display caps and a shared feedback ID are never promoted to evidence.
    if len(refs)!=_total(counts) or len({r["answerId"] for r in refs})!=len(refs):
        return False
    if len({r["messageId"] for r in refs})!=len(refs):
        return False
    if metric=="question_limit":
        return all(r["messageId"]==r["answerId"] for r in refs)
    return sum(r["messageId"]>r["answerId"] for r in refs)==counts["positive"]+counts["negative"]


def _label(metric):
    return ("Один вопрос за раз" if metric=="question_limit" else "Проверяемый урок")


def _fixtures(checks):
    if checks.get("scope")!=_CHECK_SCOPE or checks.get("modelEvaluated") is not False:
        return {}
    return {c["key"]:c for c in checks.get("checks",[]) if isinstance(c.get("key"),str)
            and type(c.get("passed")) is bool}


def learning(lab,checks,journal,health):
    """The caller supplies current, source-validated lab/check/journal/health views.

    Every retained lesson remains grouped by exact note version and actual
    model; different literal tasks/conditions aren't proof of semantic
    independence. Format is separate from task success. No writes or calls.
    """
    transfer=lab.get("transfer",{})
    evidence_ok=(lab.get("scope")=="local_observations" and lab.get("modelEvaluated") is False
                 and transfer.get("scope")=="local_observations" and transfer.get("modelEvaluated") is False)
    evidence_limited=bool(lab.get("limited") or transfer.get("limited"))
    limited=bool(evidence_limited or journal.get("limited") or health.get("limited"))
    groups=defaultdict(list)
    if evidence_ok:
        for group in transfer.get("groups",[])[:6]:
            if group.get("metric") not in _METRICS:continue
            groups[(group["memoryId"],group["version"],group["model"],group["metric"])].append(group)
    skills=[];gaps=[];plan=[];history=[];links=[];comparisons=[]
    # Stable ordinal within this projection; do not make a new lasting identity.
    by_rule={}
    fixture=_fixtures(checks)

    def gap(key,label,detail,sources,priority,check_keys,skill=None):
        keys=[k for k in check_keys if k in fixture]
        gaps.append(dict(key=key,label=label,detail=detail,sources=sources[:4]))
        plan.append(dict(key=key,label=label,detail=detail,priority=priority,sources=sources[:4],checkKeys=keys))
        if skill:links.append(dict(from_=skill,to=key,label="Следующая проверка"))

    for i,((mid,version,model,metric),rows) in enumerate(groups.items(),1):
        key="skill-"+str(i);by_rule[(mid,version,model,metric)]=key
        all_refs=[];counts=dict.fromkeys(_KEYS,0);contexts=0;context_details=[];single_complete=True
        supported_group=False;review=[]
        for g in rows:
            complete=True;refs=[];bucket=dict.fromkeys(_KEYS,0)
            for ctx in g["contexts"]:
                contexts+=1
                subtotal=_counts(ctx)
                for k,v in subtotal.items():counts[k]+=v;bucket[k]+=v
                r=_refs(ctx["sources"]);refs.extend(r)
                kind=ctx["kind"] if ctx["kind"] in {"task","condition"} else "task"
                context_details.append(dict(key=key+"-context-"+str(contexts),
                    label=("Условие " if kind=="condition" else "Задача ")+str(contexts),
                    kind=kind,sources=r,**subtotal))
                complete=complete and _complete(subtotal,r,metric)
            complete=complete and _complete(bucket,refs,metric)
            single_complete=single_complete and complete
            if (complete and g["status"]=="consistent_positive" and len(g["contexts"])>=2
                    and all(ctx["positive"]>0 and not ctx["negative"] and not ctx["unknown"] for ctx in g["contexts"])):
                supported_group=True
            all_refs.extend(refs)
            review.extend(_refs((g.get("review") or {}).get("sources",[])))
        complete=single_complete and _complete(counts,all_refs,metric)
        state=("review" if counts["negative"] else
               "supported_contexts" if supported_group and complete and not evidence_limited and not counts["unknown"] else
               "insufficient")
        refs=sorted(all_refs,key=lambda r:r["answerId"],reverse=True)
        rule_source=_ref(rows[0].get("ruleSource"))
        detail=("Наблюдения в разных буквально названных задачах или условиях; не причинное доказательство."
                if state=="supported_contexts" else
                "Есть отрицательные наблюдения; причина пока не установлена." if state=="review" else
                "Недостаточно проверенных сопоставимых наблюдений; не оценка интеллекта.")
        label=rows[0]["label"]+" · "+str(i)
        skill=dict(key=key,label=label,memoryId=mid,version=version,model=model,metric=metric,
                   state=state,detail=detail,contexts=contexts,contextsCount=contexts,contextDetails=context_details,
                   sources=refs[:8],ruleSource=rule_source,**counts)
        skills.append(skill)
        seen=set()
        for r in refs:
            if r["answerId"] in seen:continue
            seen.add(r["answerId"])
            history.append(dict(key=key+"-"+str(r["answerId"]),skillKey=key,label=label,model=model,
                                metric=metric,state=r.get("observation","unknown"),order=r["answerId"],sources=[r]))
        if state=="review":
            label="Проверить нарушение формата" if metric=="question_limit" else "Разобрать неудачный результат"
            detail=("Сопоставить ответ с ограничением; затем проверить новую отдельную пробу."
                    if metric=="question_limit" else "Уточнить обстоятельства и причину неудачи у автора; не менять правило без проверки.")
            gap(key+"-review",label,detail,review or refs,1,("plan-transfer","missing-link"),key)
        if counts["unknown"]:
            gap(key+"-unknown","Уточнить результаты",
                "Непроверенный ответ и одобрение не считаются результатом. Если итог уже известен, зафиксировать его у исходного совета.",
                [r for r in refs if r.get("observation")=="unknown"],3,("source","plan-transfer"),key)
        if state=="insufficient" and not counts["unknown"]:
            gap(key+"-transfer","Проверить применимость опыта",
                "Нужны разные явно названные задачи или условия одной цели, с отдельным наблюдением в каждом.",
                refs,4,("plan-transfer","constraints"),key)
    if not skills:
        gap("practice","Нет проверяемых применений",
            "Выбрать текущий подтверждённый урок, проверить его в двух явно названных задачах, сообщить каждый результат; не придумывать опыт.",
            [],4,("plan-transfer","source"))
    if evidence_ok:
        for i,row in enumerate(lab.get("comparisons",[])[:12],1):
            metric=row["metric"]
            if metric not in _METRICS:continue
            before,after=_counts(row["before"]),_counts(row["after"])
            brefs,arefs=(_refs(row["sources"][k]) for k in ("before","after"))
            merged={k:before[k]+after[k] for k in _KEYS}
            state=_status(before,after)
            if (not _complete(before,brefs,metric) or not _complete(after,arefs,metric)
                    or not _complete(merged,brefs+arefs,metric) or lab.get("limited")):
                state="insufficient"
            comparisons.append(dict(key="comparison-"+str(i),label=row["label"]+" · "+str(i),model=row["model"],
                                    metric=metric,state=state,before=before,after=after,
                                    sources=dict(before=brefs,after=arefs),
                                    skillKey=by_rule.get((row["memoryId"],row["version"],row["model"],metric))))
    # Knowledge gaps evidence: not a guess about topics the assistant has
    # never learned. A stale record or unresolved confidence is a review task.
    counts=health.get("counts",{}) if health.get("scope")=="current_notes" else {}
    if counts.get("expired",0) or counts.get("invalidDate",0):
        gap("freshness","Сверить срок сведений","Истёкшие или неверно датированные записи требуют уточнения, а не переобучения.",
            [],2,("memory-dates",))
    if counts.get("conflictGroups",0):
        gap("conflict","Уточнить несовместимые сведения","В подтверждённых текущих записях есть разные значения; выбрать актуальный источник.",
            [],1,("memory-conflict",))
    if counts.get("sourceUnavailable",0):
        gap("source","Восстановить основание знания","Есть запись без доступного основания; не считать её подтверждённой.",
            [],2,("source","archive-scope"))
    # Mind journal records actual applied local reasoning hints, not verified
    # learned behaviors. A reported failure indicates a candidate review only.
    measured_sources={r["messageId"] for g in skills for r in g["sources"] if r.get("observation")=="negative"}
    if journal.get("scope")=="applied_local_checks" and journal.get("modelEvaluated") is False:
        for i,h in enumerate(journal.get("history",[])[:12],1):
            refs=[r for s in h.get("sources",[]) if (r:=_ref(s))]
            if not refs:continue
            if h.get("outcome")=="reported_failure":
                if any(r["messageId"] in measured_sources for r in refs):continue
                gap("mind-review-"+str(i),"Сверить итог рассуждения",
                    "После локальной проверки автор сообщил о неудаче; неизвестно, использовала ли модель подсказку и почему не получилось.",
                    refs,1,("missing-link","plan-transfer"))
            elif h.get("kind")=="uncertain" and h.get("outcome")=="unknown":
                gap("mind-gap-"+str(i),"Проверить недостающее основание",
                    "Локальная проверка выявила неопределённость или противоречие. Открыть вопрос и установить, появились ли недостающие данные.",
                    refs,3,("missing-link","consequence","source"))
    for k,c in fixture.items():
        if c["passed"] is False:
            gap("fixture-"+k,"Перепроверить встроенный контроль",
                "Не прошёл локальный пример программы, а не тест способностей модели.",
                [],0,(k,))
    if limited:
        gap("retention","Выборка ограничена",
            "Часть истории за пределами выборки. Не делать общий вывод о пользе на неполных наблюдениях.",
            [],3,())
    history.sort(key=lambda h:h["order"],reverse=True)
    plan.sort(key=lambda p:p["priority"])
    # Show consistent capped projections, never leave dangling graph links.
    # Prioritize the same plan/gap pairs; preserve distinct negative evidence.
    visible={p["key"] for p in plan[:12]}
    return dict(scope="local_observations",modelEvaluated=False,limited=bool(limited or len(plan)>12 or len(history)>24),
                skills=skills,gaps=[g for g in gaps if g["key"] in visible],plan=plan[:12],comparisons=comparisons[:12],
                history=history[:24],links=[{"from":l["from_"],"to":l["to"],"label":l["label"]} for l in links if l["to"] in visible],
                controls=[dict(key=k,label=c["label"],passed=c["passed"],detail=c["detail"]) for k,c in fixture.items()])
