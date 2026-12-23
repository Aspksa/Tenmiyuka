"""Small, read-only view over confirmed LOCAL notes, never input to Cloud.ru.

Edges describe common provenance or a shared subject. They do not assert that
one event caused another, that people are related or that a scene really happened.
"""
from itertools import combinations

from experience import note_importance
from local_retrieval import _private
from memory import _terms
from persistent_vectors import SENDABLE_NOTE

_MAX_NODES = 12
_SCAN = 48
_MAX_EDGES = 24
# Curated topics instead of fuzzy matching short fragments, boilerplate in auto
# notes, or private proper nouns. Being in one topic is not factual equivalence.
_TOPICS = {name: set(_terms(words)) for name,words in {
    "книга": "роман романа романом книга книги книгу рукопись рукописи глава главу главе",
    "машины": "машина машины автомобиль автомобили автопарк автопарка",
    "топливо": "ГСМ топливо топлива топливе бензин солярка",
    "оформление": "дизайн оформление шрифт шрифты цветовая палитра",
    "программа": "программа программу приложение приложения приложение браузер",
    "кофе": "кофе кофейный кофейная",
    "чай": "чай чая чаю чайник чаепитие",
    "библиотека": "библиотека библиотеке библиотеку",
    "сад": "сад саду прогулка прогулки",
    "совместная шутка": "юмор шутка шутки шутить шутишь",
}.items()}
# Only approved, version-matching experience rows can contribute priority or a
# precise message ID. Editing a note manually detaches that machine provenance.
_SELECT = """SELECT n.id,n.version,n.kind,n.text,n.source_id,c.title,
                    e.quote,e.detail,e.message_id,e.prior_id,n.updated_utc,e.closed,e.id,e.kind,e.prior_quote
             FROM memory_notes n LEFT JOIN conversations c ON c.id=n.source_id
             LEFT JOIN experience_candidates e ON e.memory_id=n.id
               AND e.status='accepted' AND e.superseded=0 AND e.cid=n.source_id
               AND e.note_version=n.version AND
               (n.text=e.text OR (e.closed=1 AND n.text=? || e.text))
             WHERE """+SENDABLE_NOTE+"""
             ORDER BY n.updated_utc DESC,n.id LIMIT ?"""
_AUTO_PREFIX = ("Художественный вкус Тэнмиюки", "Вымышленное событие", "Пользователь о предпочтении:",
                "Пользователь сообщил", "Важный момент со слов пользователя:", "Отзыв на конкретный ответ:",
                "Пользователь назвал", "Пользователь отметил", "Тэнмиюка обещала", "Открытая тема разговора,",
                "Закрыто пользователем (")


def _exact_sources(con,eid,cid,quote,kind,secret):
    if not eid:return [],False
    # Receipts can also be supporting evidence (e.g. the assistant's advice).
    # Count only actual same-speaker literal repetitions, never those other ids.
    role="assistant" if kind=="promise" else "user"
    rows=con.execute("""SELECT m.id,m.created_utc,m.content FROM experience_sources x JOIN messages m
        ON m.id=x.message_id AND m.conversation_id=? AND m.role=? WHERE x.candidate_id=?
        ORDER BY x.message_id LIMIT 10""",(cid,role,eid)).fetchall()
    return [dict(conversationId=cid,messageId=mid,observedAt=stamp) for mid,stamp,text in rows[:9]
            if text.strip()==quote and not _private(text,secret)],len(rows)>9


def _conflicts(con,sources,secret):
    """Pending claims are NEVER graph facts. Only a pinned current replacement, with both exact receipts."""
    from experience import _SELECT as CANDIDATES,_entry
    if not sources:return [],False
    rows=con.execute(CANDIDATES+" WHERE target_id IN ("+",".join("?" for _ in sources)+""")
        AND kind='preference' AND status='pending' AND superseded=0 AND closed=0 ORDER BY message_id DESC LIMIT 17""",
        tuple(sources)).fetchall()
    out=[]
    for row in rows[:16]:
        e=_entry(con,row);old=e.get("replacement")
        if not e["sourceValid"] or not old or not old["valid"] or (old["memoryId"],old["version"]) not in sources.values():continue
        title=con.execute("SELECT title FROM conversations WHERE id=?",(e["sourceId"],)).fetchone()
        if (not title or any(_private(x,secret) for x in (title[0],e["quote"],e.get("priorQuote") or "",old["quote"]))
            or e.get("priorQuote")):continue  # Endorsement alone does not state the new claim.
        if len(out)==4:return out,True
        out.append(dict(memoryId=old["memoryId"],version=old["version"],experienceId=e["experienceId"],
                        current=old["quote"],proposed=e["quote"],sourceId=e["sourceId"],messageId=e["messageId"],
                        status="pending-replacement"))
    return out,len(rows)>16


def _relation(first,second):
    from experience import decision_fields,_CHARACTER,_norm,_RESULT_TASTES
    # IDs point from known origin to its dependent note, not simply two
    # records in the same discussion or two messages sharing a topic.
    cid,kind,mid,_,q=first;other,detail,_,pid,claim=second
    if not cid or cid!=other or not mid or mid!=pid:return None
    if kind=="scene-decision" and detail=="scene-outcome":
        earlier,later=decision_fields(q),decision_fields(claim)
        if earlier and later and not earlier["outcome"] and later["outcome"] and _norm(earlier["choice"])==_norm(later["choice"]):
            return "decision-outcome","Названное автором последствие решения"
    if kind in {"scene-decision","scene-outcome"} and detail=="character":
        facts,taste=decision_fields(q),_CHARACTER.fullmatch(_norm(claim))
        if (facts and facts["outcome"] and taste and _RESULT_TASTES.get(taste["reason"])==
            (taste["taste"],_norm(facts["choice"]),_norm(facts["outcome"]))):
            return "outcome-position","Автор связал позицию с исходом сцены"
    if kind=="scene" and detail=="scene-tradition":
        return "event-tradition","Эпизод, названный основой традиции"
    return None


def graph(db, *, secret=None):
    """Bounded, local snapshot. Associations, duplicate material and drafts are separate."""
    from experience import _CLOSED
    from local_retrieval import fiction_text
    nodes,evidence,more=[],[],False
    with db._connect() as con:
        con.execute("BEGIN")
        rows=con.execute(_SELECT,(_CLOSED,_CLOSED,_SCAN+1)).fetchall()
        ordered=sorted(rows[:_SCAN],key=lambda row:note_importance(row[6] or row[3],row[7])!='important')
        for ident,version,kind,text,cid,title,quote,detail,mid,prior,updated,closed,eid,ek,pq in ordered:
            if (any(_private(x,secret) for x in (text,title or "",quote or "",pq or "")) or
                    (not cid and text.startswith(_AUTO_PREFIX))):continue
            if len(nodes)==_MAX_NODES:more=True;break
            receipts,extra=_exact_sources(con,eid,cid,quote,ek,secret)
            fictional=detail in {"character","scene","scene-tradition","scene-outcome","scene-decision"} or fiction_text(text)
            nodes.append(dict(memoryId=ident,version=version,kind=kind,text=text,sourceTitle=title,
                importance=note_importance(quote or text,detail),status="closed" if closed else "current",
                sourceId=cid,messageId=mid,updatedAt=updated,scope="fiction" if fictional else "general",
                sourceCount=len(receipts),sources=receipts,moreSources=extra))
            if version>1:
                previous=con.execute("""SELECT version,changed_utc FROM memory_versions
                    WHERE note_id=? AND version=? AND action<>'revoked' ORDER BY seq DESC LIMIT 1""",(ident,version-1)).fetchone()
                if previous:nodes[-1]["previousVersion"]=dict(version=previous[0],when=previous[1],status="historical")
            terms=set(_terms(quote or text))
            topics={k for k,words in _TOPICS.items() if words.intersection(terms)}
            evidence.append(((cid,detail,mid,prior,quote),{i for i in (mid,prior) if i is not None},topics))
        active={n["memoryId"]:(n["memoryId"],n["version"]) for n in nodes if n["status"]=="current"}
        conflicts,extra=_conflicts(con,active,secret)
        more|=extra
    groups={}
    for n in nodes:
        key=(n["kind"],n["scope"],n["status"],n["text"])
        groups.setdefault(key,[]).append(n["memoryId"])
    duplicates=[dict(memoryIds=ids,count=len(ids)) for ids in groups.values() if len(ids)>1]
    candidates=[]
    for i,j in combinations(range(len(nodes)),2):
        a,b=nodes[i],nodes[j]
        if a["scope"]!=b["scope"]:continue
        lhs,ids,topics=evidence[i];rhs,refs,subjects=evidence[j]
        directed=_relation(lhs,rhs)
        if not directed and (rev:=_relation(rhs,lhs)):directed=rev;i,j=j,i
        if directed:rank=0;kind,why=directed
        elif a["text"]==b["text"] and a["kind"]==b["kind"] and a["status"]==b["status"]:
            rank,kind,why=1,"exact-copy","Дословное совпадение, не независимое подтверждение"
        elif lhs[0] and lhs[0]==rhs[0] and ids & refs:
            rank,kind,why=2,"shared-source","Общая исходная реплика"
        elif topics & subjects:
            rank,kind,why=3,"topic","Общая тема: "+", ".join(sorted(topics & subjects)[:2])
        elif lhs[0] and lhs[0]==rhs[0]:
            rank,kind,why=4,"same-dialogue","Один диалог-источник"
        else:continue
        candidates.append((rank,i,j,kind,why))
    degree=[0]*len(nodes);edges=[]
    for rank,i,j,kind,why in sorted(candidates):
        if len(edges)>=_MAX_EDGES or degree[i]>=4 or degree[j]>=4:
            more=True;continue
        degree[i]+=1;degree[j]+=1
        edges.append(dict(source=nodes[i]["memoryId"],target=nodes[j]["memoryId"],reason=why,kind=kind))
    return dict(nodes=nodes,edges=edges,conflicts=conflicts,duplicates=duplicates,more=more or len(rows)>_SCAN)
