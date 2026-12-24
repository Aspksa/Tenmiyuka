"""Read-only evidence annotations. Pure text checks, not a truth or reputation score.

All annotations refer to returned *passages*, not a claim about a whole site.
No network, model, preference write or inference from private conversations.
"""
from collections import Counter, defaultdict
from decimal import Decimal
from itertools import combinations
import json
import re
from urllib.parse import urlsplit
from local_retrieval import _private

_TYPES={"official":"Домен учреждения или названного проекта","forum":"Форум или обсуждение","social":"Социальная площадка",
        "market":"Торговая площадка","media":"Издание","research":"Исследование или научный каталог","unknown":"Тип не определён"}
_FLAGS={
    "rumor":re.compile(r"\b(?:по слухам|неподтвержд[её]нн\w*|якобы|rumou?rs?|unconfirmed|reportedly)\b|据传|未经证实",re.I),
    "promotion":re.compile(r"\b(?:на правах рекламы|партн[её]рский материал|промокод|спонсорский материал|sponsored|advertisement|affiliate links?)\b|赞助内容|广告",re.I),
}
# Require a complete literal proposition for agreement/disagreement. A quote
# after "if", a question and a report about a future version are not equivalent.
_SUPPORT=re.compile(r"(формат|протокол|режим|format|protocol|mode) ([\w.+-]{1,28}) (поддерживается|не поддерживается|is supported|is not supported)\Z",re.I)
_MONEY=re.compile(r"(?<![\w\d.,/+-])(?P<amount>(?:[1-9]\d{0,2}(?:[ \u00a0\u202f]\d{3})+|0|[1-9]\d{0,8})(?:[.,]\d{1,2})?)\s*(?P<unit>RUB|USD|EUR|CNY|₽|€|руб(?:\.|лей|ля|ль)?|юан(?:ь|ей|я)|元)(?!\w)",re.I)
_OFFER=re.compile(r"(?:Товар:\s*|Модель:\s*|Product:\s*|Model:\s*|商品[:：]\s*)?(?P<name>[\w][\w +./()\-]{1,63}?)\s*(?:[:：]| — | – | - )\s*\Z",re.I)
_CAVEAT="Совпадение или расхождение выдержек не доказывает истину: возможна перепечатка, разные версии или условия."
_PRICES="Цены из процитированных предложений; доставка, комплектация, период и наличие могут различаться."


def _matches(host,domains):
    return any(host==d or host.endswith("."+d) for d in domains)


def _classify(url,query):
    from world_research import _PROJECT_DOCS
    parsed=urlsplit(url);h=parsed.hostname;path=parsed.path.lower()
    if (_matches(h,("reddit.com","stackoverflow.com","stackexchange.com","news.ycombinator.com"))
            or h.split(".")[0] in ("forum","forums","community","discuss") or re.match(r"^/(?:forum|forums|discussions)/",path)):return "forum"
    if _matches(h,("vk.com","vk.ru","weibo.com","x.com","twitter.com","t.me","bsky.app")):return "social"
    if _matches(h,("ozon.ru","wildberries.ru","amazon.com","market.yandex.ru","jd.com","tmall.com","taobao.com")):return "market"
    if _matches(h,("arxiv.org","biorxiv.org","medrxiv.org","crossref.org","pubmed.ncbi.nlm.nih.gov","openalex.org","doi.org")):return "research"
    if h.endswith((".gov",".gov.uk",".gov.cn",".gov.ru")) or any(re.search(pat,query,re.I) and _matches(h,domains) for pat,domains in _PROJECT_DOCS):return "official"
    if _matches(h,("reuters.com","apnews.com","bbc.com","bbc.co.uk","interfax.ru","tass.ru","ria.ru","xinhuanet.com")):return "media"
    return "unknown"


def _rows(rows,secret):
    from world_research import _safe_url,_publisher,_source_date
    out=[];urls=set();ids=set()
    for r in rows[:12] if isinstance(rows,(list,tuple)) else ():
        if not isinstance(r,dict):continue
        url=_safe_url(r.get("url"),secret);ident=r.get("id")
        if not url or not isinstance(ident,str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}",ident) or url in urls or ident in ids:continue
        title=r.get("title");quote=r.get("excerpt")
        if not title or not isinstance(title,str) or len(title)>180 or not quote or not isinstance(quote,str) or len(quote)>4000:continue
        if any(_private(s,secret) for s in (title,quote)) or (secret and secret in ident):continue
        date=_source_date(r.get("sourceDate"));dk=r.get("dateKind")
        if dk not in ("revision","reported-publication","page-publication"):date=None
        urls.add(url);ids.add(ident)
        out.append(dict(id=ident,url=url,publisher=_publisher(url),title=title,excerpt=quote,
                        deep=r.get("deep") is True,sourceDate=date,dateKind=dk if date else "unknown",accessedAt=_source_date(r.get("accessedAt"))))
    return out


def _currency(unit):
    u=unit.upper()
    if u=="₽" or u.startswith("РУБ"):return "RUB"
    if u=="€":return "EUR"
    if u=="元" or u.startswith("ЮАН"):return "CNY"
    return u


def _offers(r):
    result=[]
    # Compare only a literal price in a standalone labelled line. No
    # conversion, guessing dollars from $, yen from ¥, or handling ranges.
    for raw in re.split(r"[\r\n;]|(?<=[.!?])\s+",r["excerpt"])[:60]:
        line=raw.strip().rstrip(".")
        if len(line)>180:continue
        matches=list(_MONEY.finditer(line))
        if len(matches)!=1:continue
        m=matches[0]
        if m.end()!=len(line):continue
        before=line[:m.start()]
        if re.search(r"(?i)(?:\bот|\bдо|\bfrom|\bup to|\d[.,]\s*|\d[-–])\s*$",before):continue
        tag=_OFFER.fullmatch(before)
        product=tag['name'].strip() if tag else None
        if product and (product.casefold() in {"цена","стоимость","price","итого","скидка","акция","товар","модель","产品","型号","价格"}
                or re.search(r"(?i)\b(?:скидка|старая|прежняя|доставка|акция|discount|delivery|shipping|previous|monthly|ежемесячно|только)\b",product)):product=None
        amount=Decimal(re.sub(r"\s","",m['amount']).replace(",","."))
        result.append(dict(product=product,amount=format(amount,"f"),currency=_currency(m["unit"]),quote=line,sourceId=r["id"],url=r["url"]))
        if len(result)>=3:break
    return result


def analyze(rows,query,*,span="",secret=None):
    """Classify bounded normalized results; no I/O. Source IDs kept verbatim."""
    from world_research import _fresh
    if not isinstance(query,str) or len(query)>650 or _private(query,secret):rows=[];query=""
    span=span if span in ("day","month","year") else ""
    rows=_rows(rows,secret);sources=[];agreements=[];conflicts=[];prices=[];comparisons=[]
    anchors=defaultdict(list);claims=defaultdict(list);by_id={r["id"]:r for r in rows}
    for r in rows:
        kind=_classify(r["url"],query);flags=[key for key,pattern in _FLAGS.items() if pattern.search(r["title"]+" "+r["excerpt"])]
        sources.append(dict(sourceId=r["id"],url=r["url"],type=kind,label=_TYPES[kind],flags=flags,dateKind=r["dateKind"],
                            sourceDate=r["sourceDate"],freshness=_fresh(r["sourceDate"] if r["accessedAt"] else None,r["dateKind"],r["accessedAt"],span)))
        prices.extend(_offers(r))
        if flags:continue
        for line in re.split(r"[\r\n]+|(?<=[.!?。！？])\s+",r["excerpt"])[:40]:
            literal=line.strip()
            if len(literal)>170 or not literal or literal.endswith(("?","？","…")):continue
            sentence=literal.rstrip(".。");m=_SUPPORT.fullmatch(sentence)
            if m:
                claims[(m[1].casefold(),m[2].casefold())].append((r,literal,"не " not in m[3].lower() and " not " not in m[3].lower()))
            # Repeated result-card boilerplate (e.g. GDELT "page not read")
            # contains no proposition about the researched subject.
            anchored_number=re.search(r"\d(?:[.,]\d+)?\s*(?:км|мм|см|кг|кВт|km|kg|mm|Hz|percent|процент|%)",sentence,re.I)
            if m or (anchored_number and len(sentence)>=38 and len(sentence.split())>=6):
                anchors[literal].append(r)
    for quote,rr in anchors.items():
        by_domain={r["publisher"]:r for r in rr}
        if len(by_domain)<2:continue
        pair=list(by_domain.values())[:3]
        agreements.append(dict(quote=quote,sourceIds=[r['id'] for r in pair],urls=[r['url'] for r in pair]))
        if len(agreements)==4:break
    for target,group in claims.items():
        for (a,aq,ap),(b,bq,bp) in combinations(group,2):
            if a["publisher"]!=b["publisher"] and ap!=bp:
                conflicts.append(dict(label=" ".join(target),quotes=[aq,bq],sourceIds=[a["id"],b["id"]],urls=[a["url"],b["url"]]))
                break
        if len(conflicts)==4:break
    grouped=defaultdict(list)
    for p in prices:
        if p['product']:grouped[(p['product'],p['currency'])].append(p)
    for (product,currency),offers in grouped.items():
        domains={}
        for p in offers:domains.setdefault(by_id[p['sourceId']]['publisher'],p)
        if len(domains)<2:continue
        group=list(domains.values())[:4]
        comparisons.append(dict(product=product,currency=currency,quotes=[p['quote'] for p in group],sourceIds=[p['sourceId'] for p in group],
                                amounts=[p['amount'] for p in group],urls=[p['url'] for p in group]))
        if len(comparisons)==4:break
    warnings=["Тип и пометки определены по адресу и буквальным признакам, а не проверкой репутации."]
    if agreements or conflicts:warnings.append(_CAVEAT)
    if prices:warnings.append(_PRICES)
    from world_quality import enrich
    summary=dict(sources=sources,agreements=agreements,conflicts=conflicts,prices=prices,priceComparisons=comparisons,warnings=warnings,
                limits=dict(maxSources=12,priceComparison="exact-label-same-currency",domainIsNotIndependence=True))
    summary.update(enrich(rows,summary))
    return summary


def local_advice(db,query,secret=None,*,provider=None):
    """Exact public query/provider only. Previous ratings describe ANSWERS,
    never the correctness of sources, user traits, or training of a model."""
    from world_research import _safe_url,_publisher,_source_date
    result=dict(reviewed=0,counts=dict(supported=0,incorrect=0,uncertain=0),saved=[],history=[],guidance="",sourcePatterns=[],modelTrained=False)
    if provider not in ("wiki-en","wiki-ru","wiki-zh","searxng","github","commons","crossref","gdelt","stackexchange") or not isinstance(query,str) or not query or len(query)>650 or _private(query,secret):return result
    args=(provider,query);groups=defaultdict(Counter)
    with db._connect() as con:
        con.execute("BEGIN")
        for key,version,raw,checked in con.execute("""SELECT id,version,record_json,checked_at FROM world_sources
              WHERE provider=? AND query=? ORDER BY checked_at DESC,id LIMIT 8""",args):
            try:r=json.loads(raw)
            except (TypeError,ValueError):continue
            if not isinstance(r,dict) or not _safe_url(r.get('url'),secret) or any(_private(r.get(k),secret) for k in ('title','excerpt')):continue
            result['saved'].append(dict(id=key,version=version,title=r['title'],url=r['url'],checkedAt=_source_date(checked)))
        for key,stamp,complete in con.execute("""SELECT id,checked_at,complete FROM world_history WHERE provider=? AND query=?
                    ORDER BY id DESC LIMIT 5""",args):
            result["history"].append(dict(historyId=key,checkedAt=_source_date(stamp),complete=bool(complete)))
        # Count only a successfully delivered, still-existing answer. A
        # multi-source receipt does not identify which source helped or failed.
        for value,sources,n in con.execute("""SELECT r.feedback,r.sources_json,r.source_count FROM world_receipts r
            JOIN world_dispatch w ON w.digest=r.dispatch_digest JOIN chat_requests c ON c.request_id=w.request_id
               AND c.answer_id=r.answer_id AND c.status='complete'
            WHERE r.provider=? AND r.query=? AND r.feedback!='unchecked' ORDER BY r.answer_id DESC LIMIT 32""",args):
            if value not in result['counts']:continue
            try:items=json.loads(sources)
            except (TypeError,ValueError):continue
            if not isinstance(items,list) or not 1<=len(items)<=5 or len(items)!=n:continue
            if any(not isinstance(it,dict) or not _safe_url(it.get("url"),secret) or any(_private(it.get(k),secret) for k in ('title','excerpt')) for it in items):continue
            result['counts'][value]+=1;result["reviewed"]+=1
            if n==1:groups[_publisher(items[0]["url"])][value]+=1
    for host,c in sorted(groups.items(),key=lambda x:(-sum(x[1].values()),x[0]))[:5]:
        result["sourcePatterns"].append(dict(publisher=host,**{v:c[v] for v in result['counts']}))
    if result['counts']['incorrect'] or result['counts']['uncertain']:
        result['guidance']="В этой теме вы отмечали проблему с ответом. Сверьте цитату и дату со вторым источником."
    elif result['reviewed']:
        result['guidance']="Есть ваша оценка предыдущего ответа на этот точный публичный запрос. Это не рейтинг издания."
    return result
