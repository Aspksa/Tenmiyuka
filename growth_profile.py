"""Finite local portrait from reviewed observations, not an assessment of a person.

The caller supplies a connection (and can pin it to the rest of the tree's read
snapshot). No writes, network, prompt construction, old quotations, similarity
search or invented relationships. Only reviewable sources are counted.
"""
from itertools import combinations

from cloudru import ChatError
from experience import _correction, _ID, _slot, character_facet, decision_fields
from lesson_review import _LABELS
from local_retrieval import _private
from persistent_vectors import _ACTIVE
from persona import NAME, TAILS, TITLE
from queen_biography import LABELS as BIOGRAPHY_FACETS, biography

_SCAN=96
_FACETS={
    "understanding":("Понимание хозяина","Только то, что хозяин сообщил о себе или назвал полезным."),
    "character":("Характер королевы","Авторские черты и решения героини, не её реальные переживания."),
    "communication":("Манера общения","Явные пожелания, поправки и их проверяемые основания."),
    "story-reasoning":("Логика героини","Только выбор с названной автором причиной, последствием или пересмотром."),
    "scene":("Художественная сцена","Учтены описанные автором события, а не качество прозы."),
    "initiative":("Инициатива","Не измерено: нет отдельного подтверждения, что именно инициатива была полезна."),
}
_FICTION={**BIOGRAPHY_FACETS,"preference":"Вкусы героини","interest":"Интересы героини","trait":"Черты героини",
          "habit":"Привычки героини","value":"Принципы героини"}
# Only finite, demonstrably exclusive values of one slot. Two interests or
# distinct reactions in two conversations do not contradict one another.
_SLOTS={
    "fictional-trait:dispute-register":("Манера спора",{"situational-wit":"Сухая шутка о ситуации","plain":"Прямой ответ без подколов"}),
    # None values use literal, primary author quotes already validated by _ACTIVE;
    # dynamic literary noun phrases cannot be mapped to a fixed lookup table.
    **{"fictional-"+facet+":"+slot:(BIOGRAPHY_FACETS[facet],None)
       for facet,slot in (("symbol","personal-emblem"),("belief","debate-belief"),
                          ("favorite-place","dearest-place"),("biography","origin"),("biography","birthplace"))},
    "fictional-past-mystery:letter:revelation":("Разгадка письма",None),
    "fictional-past-mystery:beacon:revelation":("Разгадка маяка",None),
    "length":("Длина ответа",{"short":"Коротко","long":"Подробно"}),
    "theme":("Тема оформления",{"light":"Светлая","dark":"Тёмная"}),
    "address-frequency":("Частота обращения",{"each":"В каждом ответе","occasionally":"Не в каждом ответе"}),
    "humor":("Шутки в ответах",{"welcome":"Уместны","avoid":"Лучше без шуток"}),
    "fictional-taste:drink":("Напиток героини",{"tea":"Чай","coffee":"Кофе"}),
    "fictional-taste:leisure":("Досуг героини",{"garden":"Прогулки в саду","library":"Вечера в библиотеке"}),
    "fictional-taste:council":("Как решает совет",{"debate":"Открытое обсуждение","vote":"Короткое голосование"}),
    "fictional-taste:plan":("Подход героини",{"plan":"Чёткий план","improv":"Импровизация"}),
    "fictional-trait:council-voice":("Поведение на совете",{"listen":"Сначала слушает","speak":"Первой излагает позицию"}),
    "fictional-value:debate-priority":("Ценность в споре",{"clarity":"Ясность","tact":"Такт"}),
    "fictional-habit:council-ritual":("Перед советом",{"questions":"Записывает вопросы","reread":"Перечитывает заметки"}),
}


def _skill(kind,detail,quote,prior):
    if detail=="character" and (facet:=character_facet(quote,prior)) in _FICTION:
        return "character","queen-"+facet,_FICTION[facet]
    if detail in {"scene-decision","scene-outcome"}:
        fields=decision_fields(quote)
        if not fields:return None
        if fields["revision"]:return "story-reasoning","reconsidered","Названный пересмотр решения"
        if fields["outcome"]:return "story-reasoning","reported-consequence","Названное последствие"
        if fields["reason"]:return "story-reasoning","reported-reason","Названная причина"
        return "scene","depicted-choice","Описанный выбор"
    if detail in {"scene","scene-tradition"}:return "scene","depicted-event","Описанный эпизод"
    if detail=="observed-habit":
        return "communication","reviewed-habit","Привычка из поправок"
    if detail=="style-error":
        return "communication","style-feedback","Поправка к конкретному ответу"
    if detail in {"tone-reaction","success","failure"}:
        return "communication","reported-"+detail,{"tone-reaction":"Отзыв о тоне","success":"Сообщённый успех","failure":"Сообщённая неудача"}[detail]
    if detail in {"topic-reaction","emotion-context"}:
        return "understanding","past-impression","Названное впечатление от разговора"
    if detail=="topic-interest":
        return "understanding","named-interest","Названные интересы"
    if kind=="preference":
        slot=_slot(quote,prior)
        if slot and slot[0] in _LABELS:
            return "communication","declared-style","Прямое пожелание к общению"
        return "understanding","declared-preference","Явное предпочтение"
    return None


def _basis(con,eid,cid,value,secret):
    # A two-correction rule cannot outlive either corrected turn. Do not copy
    # either conversation into the portrait; ids are sufficient for navigation.
    rows=con.execute("""SELECT b.correction_id,b.answer_id,q.content,p.content,a.content,a.model,o.quote
        FROM habit_basis b JOIN experience_candidates o ON o.id=b.evidence_id AND o.cid=? AND o.detail='style-error'
          AND o.status IN('pending','accepted') AND o.superseded=0
        JOIN experience_sources r ON r.candidate_id=o.id AND r.message_id=o.message_id
        JOIN messages q ON q.id=b.correction_id AND q.id=o.message_id AND q.role='user' AND q.conversation_id=o.cid
        JOIN messages a ON a.id=b.answer_id AND a.id=o.prior_id AND a.role='assistant' AND a.conversation_id=o.cid AND a.model=q.model
        JOIN messages p ON p.id=b.prompt_id AND p.role='user' AND p.conversation_id=o.cid AND p.model=a.model
        WHERE b.candidate_id=? ORDER BY q.id LIMIT 3""",(cid,eid)).fetchall()
    if (len(rows)!=2 or rows[0][1]==rows[1][1] or rows[0][5]!=rows[1][5] or
            any(r[2].strip()!=r[6] or not (rule:=_correction(r[2])) or rule[2]!=value or
                any(_private(v,secret) for v in r[2:6]) for r in rows)):
        return None
    return {i for r in rows for i in r[:2]}


def growth_profile(con,cid="",secret=None):
    """Bounded, source-filtered snapshot. Counts cover only the returned scope."""
    if not isinstance(cid,str) or (cid and not _ID.fullmatch(cid)):
        raise ChatError("Некорректный диалог.")
    facets={k:dict(key=k,label=label,note=note,confirmed=0,pending=0,confidence="none",sources=[])
            for k,(label,note) in _FACETS.items()}
    params=(cid,) if cid else ()
    scope=" AND e.cid=?" if cid else ""
    rows=con.execute("""SELECT e.id,e.cid,e.message_id,e.prior_id,e.kind,e.detail,e.quote,e.prior_quote,e.text,
                e.status,e.target_id,e.target_version,n.id,n.version,c.title,q.content,p.content,fr.content
            FROM experience_candidates e JOIN conversations c ON c.id=e.cid
            JOIN experience_sources s ON s.candidate_id=e.id AND s.message_id=e.message_id
            JOIN messages q ON q.id=e.message_id AND q.role='user' AND q.conversation_id=e.cid
            LEFT JOIN messages p ON p.id=e.prior_id AND p.conversation_id=e.cid
            LEFT JOIN reaction_context rc ON rc.candidate_id=e.id
            LEFT JOIN messages fr ON fr.id=rc.source_id AND fr.conversation_id=e.cid AND fr.role='user'
            LEFT JOIN memory_notes n ON n.id=e.memory_id AND n.version=e.note_version
                AND n.source_id=e.cid AND n.text=e.text
            WHERE e.closed=0 AND e.superseded=0 AND (e.kind='preference' OR e.detail IN
                ('scene','scene-tradition','scene-decision','scene-outcome','style-error','tone-reaction','success','failure','topic-reaction','emotion-context'))
              AND (rc.source_id IS NULL OR fr.id IS NOT NULL)
              AND ((e.status='pending' AND e.memory_id IS NULL) OR
                (e.status='accepted' AND n.id IS NOT NULL AND """+_ACTIVE+"))"+scope+
            " ORDER BY e.message_id DESC,e.id LIMIT ?",(*params,_SCAN+1)).fetchall()
    observations=[]
    for eid,tid,mid,pid,kind,detail,q,pq,value,status,target,ver,nid,nver,title,current,prior,frame in rows[:_SCAN]:
        if (current.strip()!=q or any(_private(s,secret) for s in (q,pq or "",value,title,prior or "",frame or ""))
                or (pid is not None and prior is None) or (pq is not None and pq!=prior)):
            continue
        skill=_skill(kind,detail,q,pq)
        if not skill:
            continue
        refs={mid}
        if pid is not None:refs.add(pid)
        if detail=="observed-habit":
            witnesses=_basis(con,eid,tid,value,secret)
            if not witnesses:continue
            refs.update(witnesses)
        facet,key,label=skill
        st="confirmed" if status=="accepted" else "pending"
        src=dict(conversationId=tid,messageId=mid,experienceId=eid,status=st,skill=key,skillLabel=label)
        if st=="confirmed":src.update(memoryId=nid,version=nver)
        f=facets[facet]
        f[st]+=1
        if len(f["sources"])<3:f["sources"].append(src)
        slot=_slot(q,pq) if kind=="preference" else None
        if detail=="style-error" and (rule:=_correction(q)):
            slot=_slot(rule[2]) # same criterion, NOT evidence of a stable preference
        observations.append((src,slot,refs,target,ver,q))
    for f in facets.values():
        f["confidence"]="confirmed" if f["confirmed"] else "proposed" if f["pending"] else "none"

    conflicts=[];links=[];pairs=set();limited=len(rows)>_SCAN
    for (a,sa,ra,ta,va,qa),(b,sb,rb,tb,vb,qb) in combinations(observations,2):
        same_slot=sa is not None and sb is not None and sa[0]==sb[0]
        if (same_slot and sa!=sb and sa[0] in _SLOTS and {a["status"],b["status"]}=={"confirmed","pending"}
                and not ({"style-feedback"} & {a["skill"],b["skill"]})):
            cur,new,cs,ns,tar,tv=(a,b,sa,sb,tb,vb) if a["status"]=="confirmed" else (b,a,sb,sa,ta,va)
            # Pinned, exact previous memory/version, or concurrent alternatives
            # within the same source conversation. Never swap in a stale target.
            if (tar==cur["memoryId"] and tv==cur["version"]) or (tar is None and cur["conversationId"]==new["conversationId"]):
                name,vals=_SLOTS[sa[0]]
                if vals is None or cs[1] in vals and ns[1] in vals:
                    current_value,proposed_value=((qa,qb) if cur is a else (qb,qa)) if vals is None else (vals[cs[1]],vals[ns[1]])
                    if len(conflicts)<4:
                        conflicts.append(dict(slot=sa[0],label=name,current=dict(cur,value=current_value),
                            proposed=dict(new,value=proposed_value),reason="Два разных значения одного правила; замена не принята."))
                    else:limited=True
            continue
        if a["conversationId"]!=b["conversationId"] or a["skill"]==b["skill"]:continue
        reason="Общая исходная реплика" if ra&rb else "Один критерий привычки" if same_slot and sa==sb else None
        if not reason:continue
        pair=tuple(sorted((a["skill"],b["skill"])))+(reason,)
        if pair in pairs:continue
        pairs.add(pair)
        if len(links)>=6:limited=True;continue
        links.append({"from":a["skill"],"to":b["skill"],"fromLabel":a["skillLabel"],"toLabel":b["skillLabel"],
                      "reason":reason,"sources":[a,b]})
    from soul_development import development
    bio=biography(con,cid,secret)
    return dict(development=development(con,cid,secret,biography_view=bio),biography=bio,facets=list(facets.values()),conflicts=conflicts,links=links,limited=limited,
                canon=dict(protected=True,name=NAME,title=TITLE,tails=TAILS,source="persona.py",
                    note="Это заданный образ. Наблюдения из переписки его не меняют."))
