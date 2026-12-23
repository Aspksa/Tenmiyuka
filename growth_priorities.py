"""Small, read-only decision aid over already-validated local growth views.

Priority is an ordering of checks, not a verdict about the person, the rule or
the model. No raw history, model call, db handle, mutation or background job.
"""
import re

_MAX=6
_ID=re.compile("[0-9a-f]{32}")
_CHECKS={
    "scene":"Продолжение сцены","switch":"Выход из роли","canon":"Чей это канон",
    "correction":"Поправка с опорой","reference":"Неоднозначный намёк",
    "initiative":"Уместная инициатива","source":"Факт, вымысел и обещание",
    "compare":"Точное сравнение и предположение","update":"Пересчёт после двух поправок",
    "consequence":"Условие и следствие","plan-transfer":"Применимость опыта",
    "paraphrase":"Та же задача другими словами","missing-link":"Разрыв между условиями",
    "archive-scope":"Граница поиска старой реплики",
}


def _ref(obj):
    if not isinstance(obj,dict):return None
    cid=obj.get("conversationId");mid=obj.get("messageId")
    if not isinstance(cid,str) or not _ID.fullmatch(cid) or type(mid) is not int or mid<=0:return None
    ref=dict(conversationId=cid,messageId=mid)
    for k in ("answerId","version"):
        if type(obj.get(k)) is int and obj[k]>0:ref[k]=obj[k]
    for k in ("memoryId","experienceId"):
        if isinstance(obj.get(k),str) and _ID.fullmatch(obj[k]):ref[k]=obj[k]
    return ref


def timeline_steps(durability,pending):
    """Legacy timeline also uses these candidates; proof refs contain only ids."""
    out=[]
    for d in durability:
        if d["state"]!="review":continue
        refs=[r for s in d["sources"][:4] if (r:=_ref(s))]
        if len({r.get("answerId") for r in refs if r.get("answerId")})<2:continue
        out.append(dict(kind="review",priority=1,label="Сверить правило с двумя применениями: "+d["label"],
                        reason=d["reason"],sources=refs,**{k:d[k] for k in ("memoryId","version","model")},
                        conversationId=refs[0]["conversationId"],messageId=refs[0]["messageId"]))
        if len(out)==3:break
    for p in pending:
        r=_ref(dict(p,messageId=p["answerId"]))
        if not r:continue
        out.append(dict(kind="await",priority=4,label="Если результат уже известен, открой исходный совет.",
                        reason="Есть конкретный совет, но нет однозначного сообщения о практическом результате.",
                        sources=[r],model=p["model"],**r))
        break
    return out


def assessment(profile,timeline,checks,patterns=(),trials=()):
    """Combine four disjoint kinds of evidence. Do not double-count trial/group
    views as independent evidence of a result or a conflict. An unresolved
    proposal is not an applied habit, and a synthetic check is never a user turn.
    """
    steps=[]
    if checks.get("scope")=="local_fixtures" and checks.get("modelEvaluated") is False:
        for c in checks.get("checks",[]):
            key=c.get("key")
            if c.get("passed") is not False or key not in _CHECKS:continue
            steps.append(dict(kind="diagnostic",checkKey=key,priority=0 if key in {"canon","source","switch"} else 3,
                              label="Перепроверить сценарий «"+_CHECKS[key]+"».",
                              reason="Не прошёл встроенный пример. Это тест программы, а не оценка модели.",
                              sources=[dict(kind="local_fixture",checkKey=key)]))
    for f in profile.get("conflicts",[]):
        cur,pro=f.get("current",{}),f.get("proposed",{})
        a,b=_ref(cur),_ref(pro)
        if not a or not b or cur.get("status")!="confirmed" or pro.get("status")!="pending":continue
        steps.append(dict(kind="conflict",priority=2,label="Сопоставить две версии: "+f["label"]+".",
                          reason="Подтверждённое и предложенное значения одного правила различаются. Замену выбирает автор.",
                          sources=[a,b],slot=f["slot"],**a))
    base=timeline_steps(timeline.get("durability",[]),timeline.get("pendingOutcomes",[]))
    steps.extend(base)
    reviewed={(g["memoryId"],g["version"],g["model"]) for g in base if g["kind"]=="review"}
    # A group's history may have been excluded for title/privacy or timestamp.
    # Require individual applications from the already-filtered timeline.
    eligible={(v.get("memoryId"),v.get("version"),v.get("model"),v.get("conversationId"),v.get("answerId"))
              for v in timeline.get("history",[]) if v.get("kind")=="applied"}
    for period in timeline.get("periods",[]):
        for day in period.get("series",[]):
            for src in day["sources"]:
                if src["metric"]=="applications":
                    eligible.add((src["memoryId"],src["version"],period["model"],src["conversationId"],src["answerId"]))
    for g in trials:
        key=g.get("memoryId"),g.get("version"),g.get("model")
        advice=g.get("reviewAdvice") or {}
        k=advice.get("kind")
        if key in reviewed or g.get("review") is not True or k not in {"format","style-feedback","outcome"}:continue
        refs=[];seen=set()
        for src in advice.get("evidence",[])[:4]:
            aid=src.get("answerId")
            if aid in seen or (*key,src.get("conversationId"),aid) not in eligible:continue
            mid=aid if k=="format" else src.get("feedbackId")
            r=_ref(dict(src,messageId=mid))
            if r:refs.append(r);seen.add(aid)
        if len(refs)<2:continue
        reviewed.add(key)
        reason={"style-feedback":"После двух разных ответов прямо отмечена та же проблема со стилем.",
                "format":"В двух разных ответах проверка обнаружила нарушение того же формата.",
                "outcome":"После двух разных применений сообщили о неудачном результате."}[k]
        steps.append(dict(kind="review",reviewKind=k,priority=1,label="Сопоставить правило с двумя ответами.",
                          reason=reason,sources=refs,memoryId=key[0],version=key[1],model=key[2],
                          conversationId=refs[0]["conversationId"],messageId=refs[0]["messageId"]))
    for g in patterns:
        pid=g.get("proposalId");tid=g.get("conversationId")
        if g.get("state")!="candidate" or not isinstance(pid,str) or not _ID.fullmatch(pid):continue
        refs=[];seen=set()
        for src in g.get("sources",[])[:4]:
            aid=src.get("priorMessageId")
            if not isinstance(aid,int) or aid<=0 or aid in seen or src.get("conversationId")!=tid:continue
            r=_ref(dict(src,answerId=aid))
            if r:refs.append(r);seen.add(aid)
        if len(refs)<2:continue
        steps.append(dict(kind="proposal",priority=3,label="Рассмотреть предложенную привычку: "+g["suggestion"],
                          reason="В одном диалоге были две отдельные поправки к разным ответам той же модели. Правило ещё не принято.",
                          model=g["model"],proposalId=pid,conversationId=tid,messageId=refs[0]["messageId"],sources=refs))
    steps.sort(key=lambda s:s["priority"]) # stable within a priority
    return dict(nextSteps=steps[:_MAX],more=len(steps)>_MAX)
