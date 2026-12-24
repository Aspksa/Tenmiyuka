"""Offline retrieval of explicitly saved public excerpts, never private chat or files.

There is no second index to go stale after a withdrawal. The semantic component
is a small explicit multilingual vocabulary, not embeddings or model training.
Feedback is about a delivered answer; it is not evidence that a fact is true.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import json
import re

from local_retrieval import _private
from memory import _terms

_MAX_DOCUMENTS = 480
_MAX_RECEIPTS = 128
_MAX_RESULTS = 5
_GROUPS = (
    "машина автомобиль автомобили автомобиля автомашина vehicle car",
    "ремонт починка repair",
    "стоимость цена цены price cost",
    "топливо горючее fuel",
    "ветер ветра wind",
    "осадки дождь rainfall rain",
    "наводнение подтопление паводок flood flooding",
    "перекрытие перекрыли перекрыта перекрыто закрытие закрыли закрыта закрыто closure",
    "дорога трасса автодорога шоссе highway road",
    "репозиторий репозиториев репозитории repository repositories",
    "исследование исследования исследователи study research",
    "обзор отзывы отзыв review reviews",
    "смартфон смартфоны smartphone smartphones",
    "ограничение ограничения restriction restrictions",
    "лекарство препарат medicine medication",
    "сбой неполадка неисправность outage malfunction",
    "расписание график timetable schedule",
    "тайфун typhoon",
    "Владивосток Владивостока Владивостоке Vladivostok",
)
_CONCEPT = {t: i for i, words in enumerate(_GROUPS) for t in _terms(words)}
_STOP = set(_terms("какой какая какие найти найди покажи ищи поиск последнее последние свежие новые новости пожалуйста расскажи узнать что происходит today about the and was latest show news find in of to"))
_PROVIDERS = {"wiki-en", "wiki-ru", "wiki-zh", "searxng", "multi", "github", "commons",
              "crossref", "gdelt", "stackexchange", "rss-newsvl", "rss-deita", "vlnews", "deita", "cneos", "selected-rss"}

def _terms_of(text):
    return {t for t in _terms(text) if len(t) >= 2 and t not in _STOP}

def _concepts(terms):
    return {_CONCEPT[t] if t in _CONCEPT else t for t in terms}

def _coverage(q, doc):
    direct = len(q & doc)
    shared = len(_concepts(q) & _concepts(doc))
    return shared, direct

def _enough(q, shared):
    n = len(_concepts(q))
    return n and shared >= min(n, max(2, (2*n+2)//3))

def _read_json(raw):
    try:
        if isinstance(raw, str) and len(raw) <= 120000:
            return json.loads(raw)
    except (ValueError, RecursionError):
        pass
    return None

def _valid(row, secret):
    from world_research import _safe_url
    if not isinstance(row, dict):
        return False
    if not _safe_url(row.get("url"), secret):
        return False
    if any(_private(row.get(k), secret) for k in ("title", "excerpt")):
        return False
    qs = row.get("foundBy", [])
    return (len(row["title"]) <= 1500 and len(row["excerpt"]) <= 9000 and
            not _private(row.get("query", ""), secret) and isinstance(qs, list)
            and all(not _private(x, secret) for x in qs))

def _passage(text, q):
    # Keep an actual contiguous quote, with no interpolation or generated facts.
    candidates = []
    for para in re.findall(r'[^.!?\n]+[.!?]*', text):
        para = para.strip()
        for start in range(0, len(para), 240):
            part = para[start:start+320].strip()
            if part:
                candidates.append((_coverage(q, _terms_of(part)), part))
    if not candidates:
        return text.strip()[:320]
    return max(candidates, key=lambda x:x[0])[1]

def _ratings(con, q, eligible_sources, secret):
    # Full result of a successful dispatch, explicitly evaluated later by its
    # reader. Ignore votes after deletion/retraction. Never read conversation text.
    counts = defaultdict(Counter)
    rows = con.execute("""SELECT r.provider,r.query,r.feedback,r.sources_json,r.source_count
        FROM world_receipts r JOIN world_dispatch w ON w.digest=r.dispatch_digest
        JOIN chat_requests c ON c.request_id=w.request_id AND c.answer_id=r.answer_id AND c.status='complete'
        WHERE r.feedback IN ('supported','incorrect','uncertain') ORDER BY r.answer_id DESC LIMIT ?""",
        (_MAX_RECEIPTS,))
    for provider, query, feedback, raw, n in rows:
        if not isinstance(provider, str) or provider not in _PROVIDERS or _private(query, secret):
            continue
        query_terms = _terms_of(query)
        shared = _coverage(q, query_terms)[0]
        if not _enough(q, shared) or not _enough(query_terms, shared):
            continue
        items = _read_json(raw)
        if not isinstance(items, list) or not 1 <= len(items) == n <= 5 or not all(_valid(r,secret) for r in items):
            continue
        # A lesson is shown only while *all* cited URLs are still in this
        # relevant local selection. Never attribute a multi-source vote to one URL.
        if all((r["url"], r["title"], r["excerpt"]) in eligible_sources for r in items):
            counts[provider][feedback] += 1
    return counts

def recall(db, query, *, secret=None):
    """Return bounded local cited context; calls no provider, creates no records."""
    from world_research import _query, _source_date
    query = _query(query, secret)
    q = _terms_of(query)
    found = []
    eligible = set()
    more = False
    with db._connect() as con:
        con.execute("BEGIN")
        rows = con.execute("""SELECT id,version,url,record_json,checked_at FROM world_sources
              ORDER BY checked_at DESC,id LIMIT ?""", (_MAX_DOCUMENTS + 1,))
        for pos,(ident, version, url, raw, checked) in enumerate(rows):
            if pos == _MAX_DOCUMENTS:
                more = True
                break
            doc = _read_json(raw)
            if not q or not _valid(doc, secret) or doc["url"] != url:
                continue
            title, excerpt = doc["title"], doc["excerpt"]
            if not excerpt.strip():
                continue
            heading = _terms_of(title)
            shared, direct = _coverage(q, heading | _terms_of(excerpt))
            if not _enough(q, shared):
                continue
            eligible.add((url, title, excerpt))
            h = _coverage(q, heading)
            mode = "lexical" if len(_concepts(q & (heading | _terms_of(excerpt)))) >= shared else "concept"
            reason = ("Совпали слова или их формы." if mode == "lexical" else
                      "Совпали близкие понятия из локального словаря; проверьте контекст.")
            provider = doc.get("provider")
            found.append(((shared, direct, h[0], h[1]), provider if isinstance(provider,str) else None,
                          dict(id=ident, version=version, title=title, url=url, excerpt=_passage(excerpt,q),
                               checkedAt=_source_date(checked), match=mode, reason=reason)))
        ratings = _ratings(con, q, eligible, secret) if found else {}
    # Only an expressly confirmed success may change the *tie-break* among
    # otherwise equally relevant retrieval approaches. Never suppress evidence.
    def key(item):
        score,p,_ = item
        c = ratings.get(p,{})
        return score + (int(c.get("supported",0) > 0 and not c.get("incorrect",0) and not c.get("uncertain",0)),)
    results,seen = [],set()
    for _,_,row in sorted(found,key=key,reverse=True):
        if row["url"] in seen:
            continue
        results.append(row)
        seen.add(row["url"])
        if len(results) >= _MAX_RESULTS:
            break
    lessons = [dict(provider=p, **{k:c[k] for k in ("supported","incorrect","uncertain")},
                    reason=("Похожий запрос получил спорную оценку; проверьте источники ещё раз."
                            if c["incorrect"] or c["uncertain"] else
                            "Ваш положительный отзыв о похожем ответе учтён при равной релевантности."))
               for p,c in sorted(ratings.items())]
    context = "\n\n".join(f"[{i}] {r['title']}\n«{r['excerpt']}»\n{r['url']}" for i,r in enumerate(results,1))
    return dict(kind="saved-public-excerpts", results=results, lessons=lessons, context=context, truncated=more,
                notice=("Только явно сохранённые публичные выдержки. Поиск по словам, формам и словарю близких понятий. "
                        "Цитаты не проверялись заново; ничего не отправлено в интернет." +
                        (f" Проверены последние {_MAX_DOCUMENTS} записей." if more else "")))


def select_for_research(db, refs, secret=None):
    """Read exact current saved versions for a separately approved model context.

    Each returned source has a standard, deterministic 16-hex receipt ID and
    its original 32-hex save ID/version. No external lookup, no mutations.
    Missing/changed/revoked material invalidates the entire selection.
    """
    from cloudru import ChatError
    from world_research import _hash, _publisher, _safe_url, _source_date

    if (not isinstance(refs, list) or not 1 <= len(refs) <= 5 or
        any(not isinstance(r,dict) or set(r) != {"id","version"} or
            not isinstance(r["id"],str) or not re.fullmatch(r"[a-f0-9]{32}",r["id"]) or
            type(r["version"]) is not int or not 1 <= r["version"] <= 2**53-1 for r in refs) or
        len({r["id"] for r in refs}) != len(refs)):
        raise ChatError("Выберите от одного до пяти разных сохранённых версий.",400)
    result = []
    with db._connect() as con:
        con.execute("BEGIN")
        for ref in refs:
            row = con.execute("""SELECT provider,query,url,checked_at,record_json FROM world_sources
                                  WHERE id=? AND version=?""", (ref["id"],ref["version"])).fetchone()
            if not row:
                raise ChatError("Сохранённый источник изменён или удалён. Повторите выбор.",409)
            provider, query, url, checked, raw = row
            doc = _read_json(raw)
            if (not _valid(doc,secret) or url != doc["url"] or _safe_url(url,secret) != url or
                    _private(provider,secret) or _private(query,secret) or provider != doc.get("provider") or
                    query != doc.get("query") or doc.get("publisher") != _publisher(url) or
                    not _source_date(doc.get("accessedAt")) or not _source_date(checked) or
                    doc.get("kind") not in {"page-extract","search-snippet","pdf-extract"} or
                    doc.get("dateKind") not in {"unknown","reported-publication","page-publication","revision"} or
                    (doc.get("sourceDate") is not None and not _source_date(doc.get("sourceDate")))):
                raise ChatError("Сохранённый материал не прошёл проверку безопасности.",403)
            r = {k:doc.get(k) for k in ("title","url","publisher","excerpt","kind","sourceDate",
                                          "dateKind","accessedAt")}
            r.update(id=_hash(ref["id"],ref["version"],url)[:16], checkedAt=checked,
                     libraryId=ref["id"],libraryVersion=ref["version"], sourceProvider=doc.get("sourceProvider",provider))
            if _private(r["sourceProvider"],secret):
                raise ChatError("Закрытые данные в источнике.",403)
            result.append(r)
    if len({r["url"] for r in result}) != len(result):
        raise ChatError("Выберите только одну сохранённую версию каждого адреса.",400)
    return result
