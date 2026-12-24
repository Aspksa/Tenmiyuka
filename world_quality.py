"""Bounded, local and extractive: each annotation is traceable to one public excerpt."""
from collections import defaultdict
import re

_SENTENCE=re.compile(r'(?<=[.!?。！？])\s+|[\r\n;]+')
_METHOD=re.compile(r'\b(?:methods?|methodology|randomi[sz]ed|participants|cohort|surveyed|sample size|метод\w*|выборк\w*|участник\w*|опрошен\w*|рандомиз\w*)\b|研究方法|参与者',re.I)
_RESULT=re.compile(r'\b(?:results?|findings?|observed|found that|результат\w*|обнаруж\w*|установлено|наблюдал\w*)\b|研究结果|发现',re.I)
_LIMIT=re.compile(r'\b(?:limitations?|small sample|not representative|observational|ограничени\w*|нерепрезентатив\w*|мал\w* выборк\w*|наблюдательн\w*)\b|局限性',re.I)
_EXPERIENCE=re.compile(r'\b(?:я|мне|у меня|мой|моя|после обновления|i|my|in my experience)\b|我的|我认为',re.I)
_SPEC=re.compile(r'(?P<product>[\w][\w +./()\-]{1,63}?)(?:\s*[|:]\s*|\s+[–—-]\s+)(?P<field>разрешение|вес|масса|диагональ|память|объ[её]м памяти|мощность|частота|resolution|weight|size|memory|power|refresh rate)(?:\s*[:=]\s*|\s+)(?P<value>[\w][\w .,×xх/%°\-]{0,40})\Z',re.I)
_BOILER=re.compile(r'(page (?:not|was not) read|страниц[ауы] не (?:прочитана|читали)|карточка (?:ссылки|поиска)|сниппет отсутствует|описание отсутствует|заголовок в индексе GDELT|текст статьи не получен|метки вопроса:|ответы не получены|условия лицензии не загружены|запись DOI без аннотации|карточка репозитория без описания|метаданные:)',re.I)


def enrich(rows,summary):
    out={k:[] for k in ('claimEvidence','scienceNotes','discussionNotes','productSpecs','specComparisons')}
    tags={x['sourceId']:x for x in summary['sources']};specs=defaultdict(list)
    conflict={tuple(x) for pair in summary['conflicts'] for x in zip(pair['sourceIds'],pair['quotes'])}
    agree={ (i,a['quote']) for a in summary['agreements'] for i in a['sourceIds'] }
    def card(r,label,q,detail):return dict(sourceId=r['id'],url=r['url'],label=label,quote=q,detail=detail)
    for r in rows:
        t=tags[r['id']];kind=t['type'];flags=t['flags'];count=0
        for q in (s.strip() for s in _SENTENCE.split(r['excerpt'])[:56]):
            if not 8<=len(q)<=400 or _BOILER.search(q):continue
            stmt=not q.endswith(('?', '？','…','...'))
            if stmt and count<2 and len(out['claimEvidence'])<18:
                key=(r['id'],q);count+=1
                label=('Есть расхождение' if key in conflict else 'Признак рекламы' if 'promotion' in flags else 'Неподтверждённое сообщение' if 'rumor' in flags else 'Текст совпал в разных источниках' if key in agree else 'Личное свидетельство' if kind in ('forum','social') else 'Источник сообщает')
                out['claimEvidence'].append(card(r,label,q,'Цитата из показанного фрагмента; не независимая проверка истинности.'))
            if kind=='research' or (r.get('deep') and any(p.search(r['excerpt']) for p in (_METHOD,_RESULT))):
                for regex,label in ((_METHOD,'Метод или выборка'),(_RESULT,'Сообщаемый результат'),(_LIMIT,'Оговорка авторов')):
                    if regex.search(q) and len(out['scienceNotes'])<16 and not any(c['sourceId']==r['id'] and c['label']==label for c in out['scienceNotes']):
                        out['scienceNotes'].append(card(r,label,q,'Фрагмент публикации или аннотации; выводы авторов отдельно от проверки метода.'))
            if kind in ('forum','social','market') and _EXPERIENCE.search(q) and not flags and len(out['discussionNotes'])<12 and not any(c['sourceId']==r['id'] for c in out['discussionNotes']):
                out['discussionNotes'].append(card(r,'Личный опыт в обсуждении',q,'Одно сообщение, а не мнение большинства; покупка и авторство не проверены.'))
            m=_SPEC.fullmatch(q.rstrip('.'))
            if m and len(out['productSpecs'])<16:
                product=m['product'].strip();field=m['field'].lower();value=m['value'].strip()
                c=card(r,field,q,'Заявленная характеристика, без проверки комплектации.');c.update(product=product,field=field,value=value)
                out['productSpecs'].append(c);specs[(product,field)].append((r['publisher'],c))
    for (product,field),group in specs.items():
        ds={}
        for host,c in group:ds.setdefault(host,c)
        if len(ds)>1:out['specComparisons'].append(dict(product=product,field=field,values=list(ds.values())[:4],sameValue=len({c['value'] for c in ds.values()})==1))
    return out
