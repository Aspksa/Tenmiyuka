"""Reviewed fictional development. Derived local view, not additional lasting memory.

An arc is a sequence the author *named*. A tradition needs an explicitly nominated
practice plus an accepted event from the same chat. No word-similarity guesses,
autonomous acceptance, model call, or write when the view is opened.
"""
from collections import defaultdict
import re

# Closed literary cues; never store an arbitrary suffix as a long-term trait.
_ARCS={
    "открытого совета":("Открытый совет",(
        ("выслушала одного советника","записала возражения советника"),
        ("дала слово несогласному советнику","выслушала возражения при дворе"),
        ("впервые провела открытый совет","пригласила спорящих за один стол"))),
    "старого атласа":("Старый атлас",(
        ("нашла старый атлас","отметила белое пятно на карте"),
        ("сверила две карты","проверила путь к маяку"),
        ("закончила атлас","передала проверенную карту библиотеке"))),
    "приморского маяка":("Приморский маяк",(
        ("увидела погасший маяк","заметила береговой огонь"),
        ("вернулась к маяку в туман","проверила старый фонарь"),
        ("зажгла маяк","открыла маяк для путников"))),
}
_STAGES=("Начало","Испытание","Развязка")
_STAGE_CUES={"вначале":0,"сначала":0,"на испытании":1,"затем":1,"в финале":2,"в конце":2}
# Productive *titles*, not arbitrary instructions: 1–2 literary modifiers
# and a typed noun. The exact normalized name isolates arcs even in one chat.
_ADJECTIVES={"открытого":"открытый","старого":"старый","приморского":"приморский","звездного":"звёздный",
             "серебряного":"серебряный","забытого":"забытый","лунного":"лунный","тихого":"тихий",
             "тайного":"тайный","северного":"северный","зимнего":"зимний","нового":"новый",
             "вечернего":"вечерний","утреннего":"утренний","янтарного":"янтарный","малого":"малый"}
_ARC_HEADS={"совета":("открытого совета","совет"),"атласа":("старого атласа","атлас"),"маяка":("приморского маяка","маяк")}
_NAME=r"[а-я]+(?: [а-я]+){0,2}"
_CUE=r"вначале|сначала|на испытании|затем|в финале|в конце"
_ARC_PATTERNS=(
    re.compile(r"(?:по замыслу )?арка ("+_NAME+r"): ("+_CUE+r") (?:тэнмиюка|королева) (.+)"),
    re.compile(r"(?:по замыслу )?в арке ("+_NAME+r") (?:тэнмиюка|королева) ("+_CUE+r") (.+)"),
)


def _arc_name(name):
    words=name.split()
    if not words or words[-1] not in _ARC_HEADS or any(w not in _ADJECTIVES for w in words[:-1]):return None
    kind,noun=_ARC_HEADS[words[-1]]
    title=" ".join([*(_ADJECTIVES[w] for w in words[:-1]),noun]).capitalize()
    return title,_ARCS[kind][1]

# Event aliases are literal, completed, shared acts in fiction. ONE independently
# confirmed event is sufficient only because the author separately names the custom.
_RITUALS={
    "чай после совета":("Чай после совета",("в нашей сцене мы пили чай",)),
    "танец на площади":("Танец на площади",("в нашей сцене мы танцевали на площади",)),
    "прогулка в саду":("Прогулка в саду",("в нашей сцене мы гуляли в саду",)),
    "вечерний фонарь":("Вечерний фонарь",("в нашей сцене мы зажгли фонарь",)),
}
_RITUAL_RE=re.compile(r"(?:в нашей истории|по замыслу) (?:наша с тэнмиюкой общая традиция|"
                      r"мы с тэнмиюкой решили сделать нашей традицией)[:,]? (.+)")


def authored_stage(n):
    for pat in _ARC_PATTERNS:
        m=pat.fullmatch(n)
        if m:
            name,cue,act=m.groups(); rank=_STAGE_CUES[cue]
            schema=_arc_name(name)
            if schema and act in schema[1][rank]:return name,rank,act
    return None


def authored_tradition(n):
    m=_RITUAL_RE.fullmatch(n)
    return m[1] if m and m[1] in _RITUALS else None


_VALID=""" FROM experience_candidates e JOIN memory_notes n ON n.id=e.memory_id AND n.version=e.note_version
       AND n.source_id=e.cid AND n.text=e.text JOIN experience_sources s ON s.candidate_id=e.id AND s.message_id=e.message_id
       JOIN messages m ON m.id=e.message_id AND m.conversation_id=e.cid AND m.role='user'
       JOIN conversations c ON c.id=e.cid LEFT JOIN messages p ON p.id=e.prior_id AND p.conversation_id=e.cid
       WHERE e.status='accepted' AND e.superseded=0 AND e.closed=0 AND trim(m.content,char(9,10,13,32))=e.quote AND """


def tradition_basis(con,cid,uid,key,secret=None,pinned=None):
    """Previous qualifying confirmed episode; only the one source pinned at nomination can be reviewed later."""
    from persistent_vectors import _ACTIVE
    from local_retrieval import _private
    from experience import _norm
    if key not in _RITUALS:return None
    if pinned is not None and type(pinned) is not int:return None
    sql="SELECT e.message_id,e.quote,n.id,n.version,c.title,n.text"+_VALID+_ACTIVE+""" AND e.cid=?
       AND e.detail='scene' AND e.message_id<?"""+(" AND e.message_id=?" if pinned is not None else "")+" ORDER BY e.message_id DESC LIMIT 48"
    args=(cid,uid,pinned) if pinned is not None else (cid,uid)
    for mid,q,nid,version,title,note in con.execute(sql,args):
        if _norm(q) in _RITUALS[key][1] and not any(_private(x,secret) for x in (q,note,title)):
            return dict(conversationId=cid,messageId=mid,memoryId=nid,version=version)
    return None


def _warnings(con,cid,secret):
    from local_retrieval import _private
    from persona_reply import canon_conflict
    # Inspect at most 64 recent user turns, not all private text by substring search.
    scan="INDEXED BY conversation_messages" if cid else "NOT INDEXED"
    rows=con.execute("""SELECT x.id,x.cid,substr(x.body,1,160),c.title FROM
        (SELECT id,conversation_id AS cid,substr(content,1,161) AS body FROM messages """+scan+" WHERE role='user' "+
        ("AND conversation_id=? " if cid else "")+"""ORDER BY id DESC LIMIT 64) x JOIN conversations c ON c.id=x.cid
        WHERE length(x.body)<=160""",(cid,) if cid else ()).fetchall()
    return [dict(label="Постоянный канон",detail="Предложено изменить число хвостов. Канон не изменён: 30.",
                 sources=[dict(conversationId=tid,messageId=mid)])
            for mid,tid,q,title in rows if not _private(title,secret) and not _private(q,secret) and canon_conflict(q)][:4]


# Identical reported reason + same type of choice, not 'similar topics'.
_DOMAINS={
    **dict.fromkeys(("сначала выслушать обе стороны","отложить голосование","дать советнику слово"),"совет"),
    **dict.fromkeys(("проверить карту","составить план","действовать без плана"),"планирование"),
}


def _path(kind,label,detail,steps):
    steps=[dict(label=k,text=text,source=source) for k,text,source in steps]
    sources=[]
    for step in steps:
        if step["source"] not in sources:sources.append(step["source"])
    return dict(kind=kind,label=label,detail=detail,steps=steps,sources=sources)


def _paths(con,cid,secret,observations,rituals,bio,practices):
    """Assemble reversible receipts, not an interpretation of a person's inner life.

    History keys are literal dialogue + user message IDs, never nearest neighbor,
    theme, text similarity, assistant attribution or calendar coincidence.
    """
    from experience import _CHARACTER,_RESULT_TASTES,_norm,decision_fields
    from local_retrieval import _private
    from lesson_review import _trial_entries
    paths=[]
    decisions={};outcomes={};accepted_position={}
    for (tid,mid),(kind,q,source,prior_id) in observations.items():
        fields=decision_fields(q) if kind in {"scene-decision","scene-outcome"} else None
        if fields and kind=="scene-decision":
            steps=[("Решение",fields["choice"],source)]
            if fields["reason"]:steps.append(("Названная причина",fields["reason"],source))
            decisions[tid,mid]=(fields,steps)
        elif fields and kind=="scene-outcome" and (tid,prior_id) in decisions:
            old,steps=decisions[tid,prior_id]
            if old["outcome"] or _norm(old["choice"])!=_norm(fields["choice"]):continue
            steps=list(steps)
        elif kind=="character" and (tid,prior_id) in outcomes:
            match=_CHARACTER.fullmatch(_norm(q))
            if not match or match["reason"] not in _RESULT_TASTES:continue
            prior,steps,pointer=outcomes[tid,prior_id]
            proof=(match["taste"],_norm(prior["choice"]),_norm(prior["outcome"]))
            if proof!=_RESULT_TASTES[match["reason"]]:continue
            steps=steps+[("Принятая позиция",q,source)]
            accepted_position[pointer]=_path("decision-conviction","От опыта к позиции",
                "Связь назвал автор; это позиция героини, а не переобучение модели.",steps)
            continue
        else:continue
        if not fields["outcome"]:continue
        steps.append(("Последствие",fields["outcome"],source))
        if fields["revision"]:steps.append(("Вывод героини",fields["revision"],source))
        pointer=(tid,mid)
        outcomes[pointer]=(fields,steps,pointer)
        # With no stated conclusion this remains only a decision and its
        # outcome. Don't promote a setback into an automatically learned rule.
        if fields["revision"]:
            accepted_position[pointer]=_path("decision-reflection","Разбор решения",
                    "Только указанные в сцене выбор, итог и вывод.",steps)
    paths.extend(accepted_position.values())

    # A convention and a recollection must independently reference the EXACT
    # same accepted source + version. A generic tearoom or common word is not
    # evidence of a shared tradition, nor is an isolated occurrence.
    for entry in bio["entries"]:
        src=entry.get("sceneSource")
        if not src or entry["facet"]!="cherished-memory":continue
        for ritual in rituals:
            seed,nomination=ritual["sources"]
            if src!=seed:continue
            one=observations.get((seed["conversationId"],seed["messageId"]))
            if not one or one[2]!=seed:continue
            memo={k:entry[k] for k in ("conversationId","messageId","memoryId","version")}
            steps=[("Эпизод",one[1],seed),("Традиция",ritual["label"],nomination),
                   ("Дорогое воспоминание",entry["text"],memo)]
            steps.sort(key=lambda i:i[2]["messageId"])
            paths.append(_path("remembered-custom","Эпизод, ставший традицией",
                               "Общий источник; важность встречи названа автором, а не угадана.",steps))

    # Actual trials remain in their originating chat, and are not proof that
    # the model has improved. Never display the original prompt/reply here.
    limit=False
    if practices:
        seen=set();trials=_trial_entries(con,cid,secret);limit=trials["more"]
        for row in trials["entries"]:
            key=(row["conversationId"],row["memoryId"],row["version"])
            form={"one_question_limit_met":"Не больше одного вопроса.","one_question_limit_exceeded":"Больше одного вопроса."}.get(row["formatCheck"])
            reported={"reported_failure":"Автор сообщил, что совет не помог.","reported_success":"Автор сообщил, что совет помог."}.get(row["outcome"])
            if (not row["singleSelection"] or key not in practices or not(form or reported)
                or row["sourceMessageId"]!=practices[key][1]["messageId"] or (*key,row["model"]) in seen):continue
            title=con.execute("SELECT title FROM conversations WHERE id=?",(row["conversationId"],)).fetchone()
            if not title or _private(title[0],secret):continue
            label,origin=practices[key]
            if row["promptId"]<=origin["messageId"]:continue
            applied=dict(origin,messageId=row["answerId"])
            steps=[("Принятое правило",label,origin),("Применение",form or "Одно выбранное правило.",applied)]
            if reported:steps.append(("Результат со слов автора",reported,dict(origin,messageId=row["feedbackId"])))
            paths.append(_path("habit-practice","Как проверялась манера ответа",
                "Модель: "+row["model"]+". Наблюдение об этом ответе, не оценка интеллекта.",steps))
            seen.add((*key,row["model"]))
    paths.sort(key=lambda entry:max(s["messageId"] for s in entry["sources"]),reverse=True)
    return paths[:6],len(paths)>6 or limit or bio["limited"]


# Literary rendering of closed, explicitly accepted clauses. Do not copy
# arbitrary assistant prose, invent a motive, or claim a real internal life.
_REASONS_FIRST={"ей нравится аромат":"мне нравится аромат","ей нравится вкус":"мне нравится вкус",
                "в прошлой сцене они пропустили деталь":"в прошлой сцене они пропустили деталь"}
_REVISION_FIRST={"она изменила мнение о плане":"Я изменила мнение о плане.",
                 "она решила пересмотреть свой подход":"Я решила пересмотреть свой подход.",
                 "она по-прежнему считала свой выбор верным":"Я по-прежнему считаю свой выбор верным."}
def _reflections(observations,stamps):
    from experience import _CHARACTER,_norm,decision_fields
    entries=[]; decisions={}
    for (cid,mid),(kind,q,src,pid) in observations.items():
        refs=[src]
        if kind=="character":
            m=_CHARACTER.fullmatch(_norm(q))
            if not m or not m["reason"]:continue
            # A taste sourced from a particular earlier outcome additionally
            # needs that event and the original choice to remain reviewed.
            from experience import _RESULT_TASTES
            if m["reason"] in _RESULT_TASTES:
                prior=decisions.get((cid,pid))
                if not prior:continue
                _,outcome,earlier=prior
                if (m["taste"],_norm(prior[0]["choice"]),_norm(outcome or ""))!=_RESULT_TASTES[m["reason"]]:continue
                refs=earlier+[src]
            reason=_REASONS_FIRST.get(m["reason"],m["reason"])
            line="Я предпочитаю "+m["taste"]+", потому что "+reason+"."
            label="Личная позиция"
        elif kind in ("scene-decision","scene-outcome"):
            f=decision_fields(q)
            if not f:continue
            if kind=="scene-decision":
                choice=f
            else:
                earlier=decisions.get((cid,pid))
                if not earlier or earlier[1] or _norm(earlier[0]["choice"])!=_norm(f["choice"]):continue
                choice,_,origins=earlier;refs=origins+[src]
            decisions[cid,mid]=(choice,f["outcome"],refs)
            if not choice["reason"] or not f["outcome"]:continue
            reason=choice["reason"]
            lead="Я решила "+choice["choice"]+"."
            result=f["outcome"][0].upper()+f["outcome"][1:]+"."
            ending=_REVISION_FIRST.get(_norm(f["revision"] or ""))
            line=lead+" "+result+(" "+ending if ending else "")
            label="Пересмотр решения" if ending and "по-прежнему" not in ending else "После решения"
        else:continue
        entries.append(dict(label=label,text=line,reason=reason,when=stamps[cid,mid],sources=refs))
    entries.reverse()
    return entries

def development(con,cid="",secret=None,*,biography_view=None):
    from experience import _norm,decision_fields
    from local_retrieval import _private
    from persistent_vectors import _ACTIVE
    from growth_profile import _basis
    from memory_ledger import _character_history
    rows=con.execute("""SELECT e.id,e.cid,e.message_id,e.prior_id,e.detail,e.quote,e.prior_quote,
            n.id,n.version,n.text,c.title,p.content,n.updated_utc"""+_VALID+_ACTIVE+""" AND e.detail IN
            ('scene','scene-tradition','scene-decision','scene-outcome','character','observed-habit')"""+(" AND e.cid=?" if cid else "")+
            " ORDER BY e.message_id DESC LIMIT 129",(cid,) if cid else ()).fetchall()
    diary=[];habits=[];decisions={};comparisons=[];stages=defaultdict(dict);rituals=[]
    observations={};practices={};stamps={}
    limited=len(rows)>128
    for eid,tid,mid,pid,detail,q,pq,nid,version,note,title,prior,updated in reversed(rows[:128]):
        if any(_private(x,secret) for x in (q,pq or "",note,title,prior or "")):continue
        source=dict(conversationId=tid,messageId=mid,memoryId=nid,version=version)
        observations[tid,mid]=(detail,q,source,pid)
        stamps[tid,mid]=updated
        if detail=="character" and version>1:
            h,extra=_character_history(con,nid,version,secret);limited|=extra
            for new,old in zip(h,h[1:]):
                if (old["version"]+1!=new["version"] or not all(i.get("sourceAvailable") and i.get("sourceTitle")
                      and (not cid or i.get("sourceId")==cid) for i in (old,new))):continue
                def hsrc(i):
                    return dict(conversationId=i["sourceId"],messageId=i["messageId"],memoryId=nid,version=i["version"])
                def approved(i):
                    # An endorsement alone does not say which fictional trait was proposed.
                    return i.get("priorQuote") or i["quote"]
                reason=re.search(r",? (?:потому что|так как) ([^.!?;]+)[.!]?$",approved(new),re.I)
                diary.append(dict(reason=reason[1] if reason else None,label="Пересмотр характера",detail="Автор подтвердил замену одной версии другой.",
                    before=approved(old),after=approved(new),sources=[hsrc(old),hsrc(new)],when=new["when"]))
        elif detail=="observed-habit":
            witnesses=_basis(con,eid,tid,note,secret)
            if witnesses:
                practices[(tid,nid,version)]=(note,source)
                refs=[dict(conversationId=tid,messageId=i) for i in sorted(witnesses) if i!=mid]
                habits.append(dict(label=note,detail="Две отдельные поправки и принятие правила. Это не проверка качества модели.",
                                  sources=[source,*refs]))
        elif detail=="scene-decision":
            f=decision_fields(q)
            if not f or not f["reason"]:continue
            key=(tid,_DOMAINS.get(_norm(f["choice"])),_norm(f["reason"]))
            if not key[1]:continue
            if key in decisions:
                of,old=decisions[key]
                if _norm(of["choice"])!=_norm(f["choice"]):
                    comparisons.append(dict(label="Решения: "+key[1],detail="Автор назвал одну причину: "+f["reason"]+
                        ". Причинная связь между решениями не установлена.",before=of["choice"],after=f["choice"],
                        sources=[old,source]))
            decisions[key]=(f,source)
        elif detail in {"scene","scene-tradition"}:
            n=_norm(q)
            if step:=authored_stage(n):
                name,rank,act=step
                slot=stages[(tid,name)].setdefault(rank,{})
                slot[act]=source
            elif (r:=authored_tradition(n)) and pid is not None:
                origin=tradition_basis(con,tid,mid,r,secret,pinned=pid)
                if origin:
                    rituals.append(dict(label=_RITUALS[r][0],detail="Подтверждён общий эпизод и автор отдельно назвал традицию.",
                                        sources=[origin,source]))
    arcs=[]
    for (_,name),ss in stages.items():
        # Two conflicting accepted alternatives in a stage = no assembled arc.
        if len(ss)<2 or any(len(vals)!=1 for vals in ss.values()):continue
        points=[dict(label=_STAGES[i],text=act,source=src) for i,vals in sorted(ss.items()) for act,src in vals.items()]
        arcs.append(dict(label=_arc_name(name)[0],detail=f"Указано автором этапов: {len(points)} из 3.",
                         stages=points,sources=[p["source"] for p in points]))
    if biography_view is None:
        from queen_biography import biography
        biography_view=biography(con,cid,secret)
    paths,more_paths=_paths(con,cid,secret,observations,rituals,biography_view,practices)
    limited|=more_paths
    result=dict(reflections=_reflections(observations,stamps),paths=paths,diary=sorted(diary,key=lambda x:x["when"],reverse=True),habits=habits[::-1],
                comparisons=comparisons[::-1],arcs=arcs[::-1],traditions=rituals[::-1])
    limited|=any(len(v)>6 for v in result.values())
    from soul_journal import project
    warnings=_warnings(con,cid,secret)
    checks,more_checks=_checks(con,cid,secret,observations,biography_view,practices,habits)
    return dict({k:values[:6] for k,values in result.items()},canonWarnings=warnings,limited=limited or more_checks,
                soulJournal=project(observations,stamps,paths,diary,warnings,biography_view,checks))


# Closed, independently specified action vocabulary. A declaration and a later
# accepted episode are different records. Matching the stated approach does not
# prove the declaration caused a choice, nor that any model gained intelligence.
# Grouping opposite choices lets the latest relevant event contradict a trait;
# an unrelated scene or a previous scene cannot silently "verify" it.
_PRACTICE_AFTER={
    "выслушать возражения":("council","listen"),
    "выслушивать возражения":("council","listen"),
    "быстро завершать спор":("council","speed"),
    "спросить, нужна ли помощь":("advice","ask"),
    "спросить нужна ли помощь":("advice","ask"),
    "сначала спрашивать, нужна ли помощь":("advice","ask"),
    "сначала спрашивать нужна ли помощь":("advice","ask"),
    "сразу давать совет":("advice","direct"),
    "сверить дорогу по карте":("map","map"),
    "сверять дорогу по карте":("map","map"),
    "полагаться на догадку":("map","guess"),
}
_PRACTICE_ACTIONS={
    "сначала выслушать обе стороны":("council","listen"),
    "выслушать возражения":("council","listen"),
    "быстро завершить спор":("council","speed"),
    "сразу дать совет":("advice","direct"),
    "спросить, нужна ли помощь":("advice","ask"),
    "спросить нужна ли помощь":("advice","ask"),
    "сначала спросить, нужна ли помощь":("advice","ask"),
    "сначала спросить нужна ли помощь":("advice","ask"),
    "сверить дорогу по карте":("map","map"),
    "проверить карту":("map","map"),
    "положиться на догадку":("map","guess"),
}
_PRACTICE_OUTCOMES={
    "council":{"совет нашел ошибку","совет не пришел к согласию",
               "совет услышал обе стороны","обсуждение затянулось"},
    "map":{"путники нашли дорогу","они не забыли детали","они пропустили деталь"},
    "advice":{"собеседник попросил совета","собеседник хотел выговориться",
              "собеседник отверг совет"},
}
_PENDING="Ожидает подтверждённого примера"
_APPLIED="Есть пример применения"
_REVIEWED="Автор назвал результат"


def _checks(con,cid,secret,observations,bio,practices,habits):
    """Bounded read-only verification of latest *separate* accepted sources.

    Fictional episodes are kept within the same conversation as the character
    change. Trial evidence is limited to the exact selected and current rule
    with independently valid correction witnesses and same-conversation source.
    Never promote an assistant's unreviewed scene, a missing response, or a
    rating to author-confirmed success.
    """
    from experience import _norm,decision_fields
    from local_retrieval import _private
    from lesson_review import _trial_entries

    decisions={}; outcomes={}
    for (tid,mid),(kind,q,source,prior_id) in observations.items():
        fields=decision_fields(q) if kind in {"scene-decision","scene-outcome"} else None
        if not fields:continue
        choice=_norm(fields["choice"])
        if kind=="scene-decision":
            domain=_PRACTICE_ACTIONS.get(choice)
            if domain:
                decisions[tid,mid]=(domain,fields,source)
                if fields["outcome"]:
                    outcomes[tid,mid]=(fields["outcome"],source)
        elif (old:=decisions.get((tid,prior_id))) and old[2]["messageId"]<mid and not old[1]["outcome"]:
            if choice==_norm(old[1]["choice"]):
                # Multiple accepted contradictory retellings of an outcome
                # should never make a decision count as reviewed.
                if (tid,prior_id) in outcomes:
                    outcomes[tid,prior_id]=None
                else:
                    outcomes[tid,prior_id]=(fields["outcome"],source)

    checks=[]
    for entry in bio["entries"]:
        practice=entry.get("characterPractice")
        if not practice:continue
        target=_PRACTICE_AFTER.get(_norm(practice["after"]))
        origin={k:entry[k] for k in ("conversationId","messageId","memoryId","version")}
        seed=observations.get((origin["conversationId"],origin["messageId"]))
        if not seed or seed[2]!=origin:continue
        steps=[("Изменение характера",practice["before"]+" → "+practice["after"],origin),
               ("Названная причина",practice["because"],origin)]
        status,state="pending",_PENDING
        # The newest comparable choice, rather than a favorable cherry-picked
        # scene, is displayed. Ordering is author message order, not plot time.
        for (tid,mid),(domain,fields,source) in reversed(tuple(decisions.items())):
            if not target or tid!=origin["conversationId"] or mid<=origin["messageId"] or domain[0]!=target[0]:
                continue
            found=outcomes.get((tid,mid))
            # «Проверить карту» can mean auditing a drawing, not navigating.
            # Accept that short variant only when route context was authored.
            if (_norm(fields["choice"])=="проверить карту"
                and _norm(fields["reason"] or "")!="дорога была незнакомой"
                and not (found and _norm(found[0] or "")=="путники нашли дорогу")):
                continue
            steps.append(("Позднее описанный выбор",fields["choice"],source))
            if domain==target:
                status,state="applied",_APPLIED
                if found:=outcomes.get((tid,mid)):
                    outcome,ref=found
                    if outcome and _norm(outcome) in _PRACTICE_OUTCOMES[target[0]]:
                        steps.append(("Итог со слов автора",outcome,ref))
                        status,state="reviewed",_REVIEWED
            else:
                state="Пример не подтверждает новый подход"
                if found:=outcomes.get((tid,mid)):
                    outcome,ref=found
                    if outcome and _norm(outcome) in _PRACTICE_OUTCOMES[target[0]]:
                        steps.append(("Итог другого выбора со слов автора",outcome,ref))
            break
        detail="Сопоставление по порядку принятых автором реплик, не по времени сюжета. Причинная связь не доказана."
        if status=="pending" and state==_PENDING:
            detail=("В просмотренных принятых репликах этого диалога пока нет позднего сопоставимого выбора." if target else
                    "Для этой позиции автоматическое сопоставление поступков не предусмотрено; изменение принято, применение не оценено.")
        path=_path("character-check","Проверка изменения характера",detail,steps)
        path.update(status=status,state=state)
        checks.append(path)

    # Communication practice evidence is the same verified trial ledger used
    # elsewhere, not an appraisal based on free-form replies or likes.
    limit=False
    if practices:
        trials=_trial_entries(con,cid,secret);limit=trials["more"]
        habit_refs={(h["sources"][0]["conversationId"],h["sources"][0]["memoryId"],
                     h["sources"][0]["version"]):h["sources"][1:] for h in habits}
        for key,(label,origin) in practices.items():
            steps=[("Принятое правило",label,origin)]
            for ref in habit_refs.get(key,()):
                steps.append(("Поправка, ставшая основанием","Независимый исходный отзыв.",ref))
            status,state="pending",_PENDING
            detail="Нет подтверждённой поздней пробы с единственным выбранным правилом в этом диалоге."
            for row in trials["entries"]:
                if ((row["conversationId"],row["memoryId"],row["version"])!=key or not row["singleSelection"]
                    or row["sourceId"]!=origin["conversationId"] or row["sourceMessageId"]!=origin["messageId"]
                    or row["promptId"]<=origin["messageId"]):continue
                title=con.execute("SELECT title FROM conversations WHERE id=?",(row["conversationId"],)).fetchone()
                if not title or _private(title[0],secret):continue
                ref=dict(conversationId=row["conversationId"],messageId=row["answerId"])
                format_check={
                    "one_question_limit_met":"Не больше одного вопроса.",
                    "one_question_limit_exceeded":"Больше одного вопроса.",
                }.get(row["formatCheck"])
                steps.append(("Проба с выбранным правилом",format_check or "Проверка формы не выполнялась.",ref))
                status,state="applied","Правило выбрано для пробы"
                if row["formatCheck"]=="one_question_limit_met":state="Формат соблюдён"
                elif row["formatCheck"]=="one_question_limit_exceeded":state="Формат не соблюдён"
                outcome={
                    "reported_success":"Автор сообщил, что совет помог.",
                    "reported_failure":"Автор сообщил, что совет не помог.",
                }.get(row["outcome"])
                rating={"like":"Ответ понравился.","dislike":"Ответ не понравился."}.get(row["rating"])
                if row["feedbackId"] and (outcome or rating):
                    steps.append(("Отзыв со слов автора",outcome or rating,
                                  dict(conversationId=row["conversationId"],messageId=row["feedbackId"])))
                    status,state="reviewed",_REVIEWED if outcome else "Автор оценил ответ, не результат"
                detail="Модель: "+row["model"]+". Наблюдения относятся к одному ответу, не к переобучению модели."
                break
            path=_path("habit-check","Проверка привычки общения",detail,steps)
            path.update(status=status,state=state)
            checks.append(path)
    checks.sort(key=lambda i:max(s["messageId"] for s in i["sources"]),reverse=True)
    return checks[:6],len(checks)>6 or limit
