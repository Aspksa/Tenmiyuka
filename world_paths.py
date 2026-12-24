"""Conservative navigation of public evidence, no network/LLM/storage."""
import re
from collections import Counter
from datetime import datetime, timezone, timedelta
from urllib.parse import urlsplit


def _tokens(text):
    return re.findall(r'[^\W_]+',str(text).casefold())


def _key(row):
    # A title alone (especially an agency's generic title) is not evidence
    # of syndicated text. Preserve numbers and negations; never erase a source.
    title=tuple(_tokens(row.get('title','')))
    words=tuple(_tokens(row.get('excerpt','')))
    return (title,words) if len(title)>=4 and len(words)>=10 else ('url',row['url'])


def enough(rows):
    unique={_key(r):r for r in rows}
    return len(unique)>=3 and len({r['publisher'] for r in unique.values()})>=2


def _stamp(value):
    try:
        dt=datetime.fromisoformat(value.replace('Z','+00:00'))
        return dt.astimezone(timezone.utc) if dt.tzinfo else None
    except (ValueError,TypeError,AttributeError,OverflowError):return None


_MONTHS="января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()
_EVENT=re.compile(r"(?P<verb>состоял(?:ся|ось|ась)|прошл(?:а|о|и)|произош(?:ло|ёл|ел|ла)|открыл(?:ся|ась|ось)|took place on|was held on)\s+(?P<date>\d{4}-\d{2}-\d{2}|\d{1,2} (?:"+"|".join(_MONTHS)+r") \d{4})(?![\d-])",re.I)


def _events(row):
    # Only past-tense event markers; no guesses from bare dates, publication,
    # future plans or conditional language. Keep short literal evidence.
    for sentence in re.split(r"(?<=[.!?])\s+|[\r\n]+",row.get("excerpt","")):
        m=_EVENT.search(sentence)
        if not m or re.search(r"\b(?:не|если|будет|бы|мог|могла|могло|якобы|нет|if|not|would|reportedly)\b",sentence,re.I) or "?" in sentence:continue
        value=m["date"]
        try:
            if "-" in value:day=datetime.strptime(value,"%Y-%m-%d").date()
            else:
                d,month,y=value.lower().split();day=datetime(int(y),_MONTHS.index(month)+1,int(d)).date()
        except (ValueError,TypeError):continue
        yield dict(sourceId=row["id"],url=row["url"],date=day.isoformat(),label="Событие по тексту: "+m[0],quote=m[0],title=row["title"])


def navigate(rows,plan,checked_at):
    """Publication chronology and possible originals, not dates/causes of actual events."""
    groups={}; primary=[]; timeline=[];events=[];other=[];fresh=Counter(dated=0,undated=0,stale=0,future=0,revisionOnly=0,ambiguous=0)
    query=plan['query']; cat=plan.get('category','');lang=plan.get('language','ru')
    days={'day':1,'month':30,'year':365}.get(next((s.get('timeRange') for s in plan.get('steps',[]) if s.get('timeRange')), ''))
    now=_stamp(checked_at)
    for r in rows[:12]:
        ident=r['id'];ref=dict(sourceId=ident,url=r['url'])
        events.extend(list(_events(r))[:2]);key=_key(r)
        groups.setdefault(key,dict(sourceIds=[],title=r['title'],reason='Совпадают слова заголовка и выдержки. Не независимое подтверждение.'))['sourceIds'].append(ident)
        host=urlsplit(r['url']).hostname or ''
        # A first-party domain alone is not evidence that it originated a story.
        reason=None
        if r.get('sourceProvider')=='crossref':reason='DOI ведёт к оригинальной работе. Это библиографическая запись, а не проверка выводов.'
        elif r.get('sourceProvider')=='github':reason='Исходная карточка публичного репозитория, не подтверждение чужих утверждений.'
        elif r.get('sourceHint') and ('Домен названного проекта' in r['sourceHint'] or 'государственного учреждения' in r['sourceHint']):reason=r['sourceHint']
        elif host in ('www.nasa.gov','cneos.jpl.nasa.gov') and re.search(r'nasa|наса|asteroid|астероид',query,re.I):reason='Публикация ведомства по названной теме; исходное авторство нужно сверить.'
        if reason:primary.append(dict(**ref,reason=reason))
        date=r.get('sourceDate');kind=r.get('dateKind'); t=_stamp(date);status='undated'
        if kind=='revision':status='revisionOnly'
        elif date and kind in ('reported-publication','page-publication'):
            status='dated'
            if t and now and t>now+timedelta(minutes=5):status='future'
            elif t and now and days and t<now-timedelta(days=days):status='stale'
            elif not t and days:status='ambiguous'
            timeline.append(dict(**ref,date=date,label='Публикация; не дата события',title=r['title'],status=status))
        else:other.append(ident)
        fresh[status]+=1
    # Sort by UTC instants where known; for a calendar-only record do not invent
    # a time or claim intra-day precedence. UI retains exact supplied date.
    timeline.sort(key=lambda i:((_stamp(i['date']).date().isoformat() if _stamp(i['date']) else i['date'][:10]),_stamp(i['date']).isoformat() if _stamp(i['date']) else '',i['sourceId']))
    groups=[g for g in groups.values() if len(g['sourceIds'])>1]
    follow=[]
    seed=plan.get('seed') or query
    # Carry one short literal version ONLY when it follows the user's named
    # topic in a result title. It is an editable hypothesis, never an executed instruction.
    for row in rows:
        hit=re.search(r'(?<![\w.-])([A-Za-z][A-Za-z0-9_-]{1,24})\s+v?(\d{1,4}(?:\.\d{1,3}){1,3})(?![\w.])',row['title'])
        if hit and hit[1].casefold() in _tokens(seed) and hit[2] not in seed and len(seed)+len(hit[2])+1<=200:
            follow.append(dict(query=seed+' '+hit[2],reason='Версия из заголовка об указанном продукте; уточнить отдельным поиском.',sourceId=row['id']));break
    terms={'ru':('официальное сообщение','первоисточник','уточнение даты публикации'),'en':('official statement','original source','publication date'),'zh-CN':('官方声明','原始来源','发布日期')}[lang]
    if not primary or groups or not rows:
        # Never suggest raw excerpts, URLs, imperative text or tracking tokens from an
        # untrusted page as queries. Derive search anchors only from shared topic words.
        seed=plan.get('seed') or query
        in_query=set(_tokens(seed))
        titles={w for r in rows for w in _tokens(r['title']) if len(w)>=4}
        shared=[w for w in _tokens(seed) if w in titles and w in in_query]
        anchor=' '.join(dict.fromkeys(shared)) if len(set(shared))>=2 else seed
        # Keep the full topic when it fits: location, negation, versions and dates matter.
        q=seed+' '+(terms[0] if cat=='news' else terms[1])
        if len(q)<=200 and q!=query:follow.append(dict(query=q,reason='Не установлен первоисточник или обнаружена перепечатка. Новая отправка только после подтверждения.'))
        if rows and groups and anchor!=seed and len(anchor+' '+terms[1])<=200:
            follow.append(dict(query=anchor+' '+terms[1],reason='Совпадающие слова вашего запроса и заголовков; проверить источник перепечатки.'))
    if rows and (fresh['stale'] or fresh['undated'] or fresh['future'] or fresh['ambiguous']):
        q=(plan.get('seed') or query)+' '+terms[2]
        if len(q)<=200:follow.append(dict(query=q,reason='Есть материал без точной актуальной даты; проверить сведения заново.'))
    return dict(primaryCandidates=primary,storyGroups=groups,timeline=timeline,events=sorted(events,key=lambda e:e["date"])[:12],freshness=dict(fresh),followUps=follow[:3],undatedSourceIds=other)
