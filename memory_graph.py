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
                    e.quote,e.detail,e.message_id,e.prior_id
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


def graph(db, *, secret=None):
    """No query or mutation. Up to 12 exact notes and 24 labelled associations."""
    from experience import _CLOSED
    nodes, evidence, more = [], [], False
    with db._connect() as con:
        # A capped scan keeps opening the panel cheap even with a huge archive.
        rows = con.execute(_SELECT,(_CLOSED,_CLOSED,_SCAN+1)).fetchall()
    # Priority comes only from the user's own explicit marker and is used only
    # within this recent window. Stable ties keep the original recency order.
    ordered=sorted(rows[:_SCAN],key=lambda row:note_importance(row[6] or row[3],row[7])!='important')
    for ident,version,kind,text,cid,title,quote,detail,mid,prior in ordered:
        if _private(text,secret) or (not cid and text.startswith(_AUTO_PREFIX)):
            continue
        if len(nodes) == _MAX_NODES:
            more=True
            break
        title=title if title and not _private(title,secret) else None
        nodes.append({"memoryId":ident,"version":version,"kind":kind,"text":text,
                      "sourceTitle":title,"importance":note_importance(quote or text,detail)})
        # Prefer literal user evidence over generated prefixes/timestamps.
        terms=set(_terms(quote or text))
        topics={k for k,words in _TOPICS.items() if words & terms}
        evidence.append((cid,{i for i in (mid,prior) if i is not None},topics))
    candidates=[]
    for i,j in combinations(range(len(nodes)),2):
        cid,ids,topics=evidence[i]
        other,refs,subjects=evidence[j]
        if cid and cid==other and ids & refs:
            rank,why=0,"Общая исходная реплика"
        elif topics & subjects:
            rank,why=1,"Общая тема: "+", ".join(sorted(topics & subjects)[:2])
        elif cid and cid==other:
            rank,why=2,"Один диалог-источник"
        else:
            continue
        candidates.append((rank,i,j,why))
    degree=[0]*len(nodes)
    edges=[]
    for rank,i,j,why in sorted(candidates):
        if len(edges)>=_MAX_EDGES or degree[i]>=4 or degree[j]>=4:
            more=True
            continue
        degree[i]+=1;degree[j]+=1
        edges.append({"source":nodes[i]["memoryId"],"target":nodes[j]["memoryId"],"reason":why})
    return {"nodes":nodes,"edges":edges,"more":more or len(rows)>_SCAN}
