"""Small, offline checks on explicitly supplied premises; no model, persistence or lookup.

The generated hint contains only fixed labels, not copied premises or values.
This isn't an evaluator of the model's hidden reasoning or external truth.
"""
from __future__ import annotations
from dataclasses import dataclass
from itertools import product
import re
from reasoning_frames import interpret, _REFUSAL

KINDS=frozenset(('compare','verify','update','plan','uncertain'))
_LIT=re.compile(r'[`«»“”"<>]|^\s*>',re.M)
_LEADS=('сопоставь ','сравнй ','срани ','сравни-ка ','помоги выбрать','уточню:', 'исправление:', 'сравни ', 'что выбрать','поправка:', 'новое условие:', 'а почему именно так','а если срок важнее','а если цена важнее', 'что потеряю, если выберу',
        'если ', 'правило:', 'факт:', 'известно, что', 'гипотеза:', 'предположение:', 'наблюдение:', 'до изменения:', 'цель:', 'тогда:')
_DEPTH={'коротко':'Ответь одним выводом с существенной оговоркой.',
        'по шагам':'Дай краткие проверяемые основания и итог, без внутреннего монолога.'}
_PREFIX='Локальная сверка явно указанных данных (не внешняя проверка и не ход мыслей модели). '

@dataclass(frozen=True)
class Check:
    kind:str
    hint:str

def _parts(text):
    if not isinstance(text,str) or not 1<=len(text)<=1600 or _LIT.search(text):return []
    s=text.casefold().replace('ё','е').strip()
    if not s.startswith(_LEADS):return []
    parts=[' '.join(x.split()) for x in re.split(r'(?<!\d)\.(?:\s+|$)|(?<=\d)\.(?=\s+|$)|[;\n]+',s) if x.strip()]
    if not 1<=len(parts)<=12:return []
    # Only repair control words in their grammatical slots. No edit distance
    # search in titles, values, names or filenames; the model gets raw input.
    parts[0]=re.sub(r'^(?:сопоставь|сравнй|срани|сравни-ка) (?=(?:вариант|два |[аa] и [бb]))','сравни ',parts[0])
    parts[0]=re.sub(r'^помоги выбрать(?=[: ,])','что выбрать',parts[0])
    parts[0]=re.sub(r'^(?:уточню|исправление): (?=(?:вариант )?[абab]\s*[:—-]|(?:теперь )?приоритет)','поправка: ',parts[0])
    for i,clause in enumerate(parts):
        m=re.fullmatch(r'(?:приоритет|приоритт|главное|важнее|для меня важнее)\s*[:—-]?\s*(стоимость|бюджет|дешевле|скорость|быстрее|срок доставки|цена|срок)',clause)
        if m:parts[i]='приоритет: '+('цена' if m[1] in {'стоимость','бюджет','дешевле','цена'} else 'срок')
    return parts

# Exact currency + duration units. Bare numbers, currencies other than RUB,
# upper bounds, ranges, priorities without an explicit request: never ranked.
_METRIC=r'(?:(?:(?:цена|стоимость)\s*[:=]?\s*)?([0-9]{1,8})(?:[,.]([0-9]{1,2}))?\s*(?:₽|руб\.?|рублей|рубля|рубль)|(?:(?:срок|доставка)\s*[:=]?\s*)?([0-9]{1,5})\s*(?:дней|дня|день))'
_OPTION=re.compile(r'(?:вариант )?([абab])\s*:\s*('+_METRIC+r')(?:\s*[,и]\s*('+_METRIC+r'))?')
_ONE=re.compile(_METRIC)
_PRI=re.compile(r'(?:приоритет|главное|важнее)\s*[:—-]?\s*(цена|срок)')
# A preference is not a hard limit. Recognize only exact inclusive upper bounds
# with the existing currency/day units; unknown cells never pass a constraint.
_LIMIT=re.compile(r'(бюджет|крайний срок):? (?:до|не более|не больше|максимум) ('+_METRIC+r')')
def _limit(line):
    m=_LIMIT.fullmatch(line)
    if not m:return None
    metric,value=_metric(m[2])
    if metric != ('цена' if m[1]=='бюджет' else 'срок'):return None
    return metric,value

def _key(s):return {'а':'А','a':'А','б':'Б','b':'Б'}[s]
def _metric(s):
    m=_ONE.fullmatch(s)
    return ('срок',int(m[3])) if m[3] else ('цена',int(m[1])*100+int((m[2] or '').ljust(2,'0')))
# Common one-line wording as well as a labelled form. Ordinal А/Б are bound
# to the two written alternatives; names, currencies and units are not guessed.
_NPRICE=r'([0-9]{1,8}(?:[,.][0-9]{1,2})?)\s*(?:₽|рублей|рубля|рубль)'
_NDAYS=r'([0-9]{1,5})\s*(?:дней|дня|день)'
_NATURAL=re.compile(r'что выбрать:\s*(?:за )?'+_NPRICE+r' через '+_NDAYS+r' или (?:за )?'+_NPRICE+
        r' через '+_NDAYS+r'\?(?: (?:для меня )?(?:важнее|главное) (цена|срок))?')
def _matrix(parts):
    if parts and (n:=_NATURAL.fullmatch(parts[0])):
        parts=['сравни а и б',f'а: {n[1]} ₽, {n[2]} дней',f'б: {n[3]} ₽, {n[4]} дней']+(
            ['приоритет: '+n[5]] if n[5] else [])+parts[1:]
    if not parts or not re.fullmatch(r'(?:сравни (?:варианты |вариант )?[аa] и [бb]|сравни два варианта|что выбрать[:, ]+[аa] или [бb])(?: по цене и сроку)?[?:]?',parts[0]):
        return None
    data={}; assumed=set();priority=None;conflict=False;options=set();limits={}
    for line in parts[1:]:
        if line in _DEPTH:continue
        if p:=_PRI.fullmatch(line):
            conflict|=priority not in (None,p[1]);priority=p[1];continue
        if limit:=_limit(line):
            metric,val=limit
            conflict|=metric in limits and limits[metric]!=val;limits[metric]=val;continue
        uncertain=line.startswith(('гипотеза: ','предположение: '))
        if uncertain:line=line.split(': ',1)[1]
        m=_OPTION.fullmatch(line)
        if not m:return None
        name=_key(m[1]);options.add(name)
        for token in (m[2],m[6]):
            if not token:continue
            k,val=_metric(token);cell=(name,k)
            if uncertain:
                assumed.add(cell);continue
            conflict|=cell in data and data[cell]!=val
            data[cell]=val
    return (data,assumed,priority,conflict,limits) if options else None

def _winner(data,key):
    if ('А',key) not in data or ('Б',key) not in data:return None
    a,b=data[('А',key)],data[('Б',key)]
    return 'А' if a<b else 'Б' if b<a else '='

def _compare(table):
    data,assumed,priority,conflict,limits=table
    if conflict:return Check('uncertain','Для одного условия даны несовместимые значения или приоритеты без явной поправки. Укажи расхождение, не выбирай удобную версию; спроси, какая действует.')
    wins={k:_winner(data,k) for k in ('цена','срок')}
    bits=['Сравни А и Б только по данным автора.']
    if limits:
        fit={}
        for name in ('А','Б'):
            violated=[key for key,v in limits.items() if (name,key) in data and data[name,key]>v]
            missing=[key for key in limits if (name,key) not in data]
            if violated:
                fit[name]='excluded'
                bits.append(name+': превышено обязательное ограничение ('+', '.join(violated)+').')
            elif missing:
                fit[name]='unknown'
                bits.append(name+': для проверки ограничения нет значения ('+', '.join(missing)+').')
            else:
                fit[name]='qualified'
                bits.append(name+': укладывается во все указанные обязательные пределы.')
        if fit['А']!='qualified' or fit['Б']!='qualified':
            suitable=[name for name in ('А','Б') if fit[name]=='qualified']
            if len(suitable)==1 and 'unknown' not in fit.values():
                bits.append('Только '+suitable[0]+' подходит по обязательным ограничениям. Не заменяй это предпочтением по цене или сроку.')
                if assumed:bits.append('Есть предположение: не считай его сообщённым фактом.')
                return Check('compare',' '.join(bits))
            if all(x=='excluded' for x in fit.values()):
                bits.append('Ни один вариант не укладывается в названные пределы. Не выбирай нарушающий их вариант без явного изменения условий.')
            else:
                bits.append('Нельзя однозначно определить допустимый выбор: для другого варианта или обоих не хватает указанного значения. Не подставляй предположение вместо него.')
            return Check('uncertain',' '.join(bits))

    if assumed:bits.append('Есть явно помеченное предположение: не считай его сообщённым фактом.')
    for k,label in [('цена','По цене'),('срок','По сроку')]:
        if wins[k]=='=':bits.append(label+' варианты равны.')
        elif wins[k]:
            delta=abs(data[('А',k)]-data[('Б',k)])
            margin=(str(delta//100)+(','+f'{delta%100:02d}' if delta%100 else '')+' ₽' if k=='цена' else str(delta)+' дн')
            bits.append(label+' выигрывает '+wins[k]+'; разница '+margin+'.')
        else:
            missing=[name for name in ('А','Б') if (name,k) not in data]
            bits.append(label+' нет сравнимых значений: '+', '.join(missing)+'.')
    if priority and wins[priority] not in (None,'='):
        bits.append('По заданному приоритету («'+priority+'») выбор: '+wins[priority]+'. Не выдавай это за преимущество по всем свойствам.')
        kind='compare'
    elif not priority and None not in wins.values() and len(set(wins.values())-{'='})==1:
        picked=next(iter(set(wins.values())-{'='}))
        bits.append('На указанных двух критериях '+picked+' не хуже по обоим и лучше хотя бы по одному. Не добавляй недоказанных свойств.');kind='compare'
    elif not priority and set(wins.values())=={'А','Б'}:
        bits.append('Один вариант дешевле, другой быстрее. Покажи цену выбора; для единственной рекомендации нужен приоритет.');kind='compare'
    elif all(x=='=' for x in wins.values()):
        bits.append('Оба критерия дают равенство; оснований объявлять победителя нет.');kind='compare'
    else:
        bits.append('Однозначная рекомендация по имеющимся данным не обоснована. При необходимости задай один конкретный вопрос о недостающем различии.');kind='uncertain'
    return Check(kind,' '.join(bits))

_UPDATE=re.compile(r'(?:поправка|новое условие): (?:вариант )?([абab])\s*[:—-]\s*('+_METRIC+r')')
_SET_PRIORITY=re.compile(r"(?:поправка|новое условие): (?:теперь )?приоритет\s*[:—-]?\s*(цена|срок)")
def _prior(history):
    """Only contiguous completed user/assistant pairs from the already-sent suffix.
    At most one comparison and two explicit intervening revisions. No global memory."""
    updates=[]
    if not isinstance(history,(tuple,list)):return None
    for i in range(len(history)-2,max(-1,len(history)-7),-2):
        u,a=history[i:i+2]
        if not (isinstance(u,dict) and isinstance(a,dict) and u.get('role')=='user' and a.get('role')=='assistant'):return None
        answer=a.get('content')
        if not isinstance(answer,str) or _REFUSAL.match(answer.strip()):return None
        parts=_parts(u.get('content'))
        m=_matrix(parts)
        if m:
            data,assumed,priority,conflict,limits=m
            if conflict:return None
            for key,cell,value in reversed(updates):
                if key=='priority':priority=value
                elif key=='limit' and cell in limits:limits[cell]=value
                elif key=='limit':return None
                elif cell in data or cell in assumed:data[cell]=value;assumed.discard(cell)
                else:return None
            return data,assumed,priority,False,limits
        if len(parts)!=1:return None
        q=parts[0].rstrip('?')
        if p:=_SET_PRIORITY.fullmatch(q):updates.append(('priority',None,p[1]))
        elif c:=_UPDATE.fullmatch(q):
            key,val=_metric(c[2]);updates.append(('cell',(_key(c[1]),key),val))
        elif q.startswith(('поправка: ','новое условие: ')) and (limit:=_limit(q.split(': ',1)[1])):
            updates.append(('limit',limit[0],limit[1]))
        elif q in {'а если срок важнее','а если цена важнее'}:
            # «А если…» is hypothetical for one answer, not the author's new preference.
            # Don't use it as the effective priority for a subsequent factual correction.
            return None
        else:return None
    return None

def _follow(parts,history):
    if len(parts)!=1:return None
    line=parts[0].rstrip('?')
    correction=_UPDATE.fullmatch(line)
    new_priority=_SET_PRIORITY.fullmatch(line)
    limit=_limit(line.split(': ',1)[1]) if line.startswith(('поправка: ','новое условие: ')) else None
    consequence=re.fullmatch(r'что потеряю, если выберу (?:вариант )?([абab])',line)
    if not correction and not new_priority and not limit and not consequence and line not in {'а если срок важнее','а если цена важнее','а почему именно так'}:return None
    table=_prior(history)
    if not table or table[3]:return None
    data,assumed,priority,conflict,limits=table
    if limit:
        key,value=limit
        if key not in limits:return None
        limits[key]=value
        result=_compare((data,assumed,priority,False,limits))
        return Check('update',result.hint+' Автор явно пересмотрел один обязательный предел. Цены и сроки вариантов не менялись.')
    if new_priority:
        result=_compare((data,assumed,new_priority[1],False,limits))
        return Check('update',result.hint+' Автор явно изменил приоритет внутри этого сравнения. Старые цены и сроки не менялись.')
    if consequence:
        name=_key(consequence[1]);wins=[_winner(data,k) for k in ('цена','срок')]
        base=_compare(table)
        failed=[key for key,v in limits.items() if (name,key) in data and data[name,key]>v]
        absent=[key for key in limits if (name,key) not in data]
        detail=(' При выборе '+name+' нарушается обязательный предел ('+', '.join(failed)+').' if failed else '')
        if absent:detail+=' У выбранного варианта не установлено соблюдение ограничения ('+', '.join(absent)+').'
        if None in wins:return Check('uncertain',base.hint+detail+' Для полного разбора последствий не хватает сообщённых значений. Не подменяй их догадкой.')
        lost=[k for k,w in zip(('цена','срок'),wins) if w not in (name,'=')]
        return Check(base.kind,base.hint+detail+' Если выбрать '+name+', '+('уступка по указанным критериям: '+', '.join(lost)+'.' if lost else 'уступки по этим двум критериям нет.')+' Не придумывай отдалённые последствия, для которых данных нет.')
    if line=='а почему именно так':
        c=_compare(table);return Check(c.kind,c.hint+' Обоснуй ответ различием критериев, а не утверждением, что ты уже выбрала такой вариант.')
    if correction:
        key,value=_metric(correction[2]);cell=(_key(correction[1]),key)
        if cell not in data and cell not in assumed:return None
        before=_winner(data,key);data[cell]=value;assumed.discard(cell);after=_winner(data,key)
        result=_compare((data,assumed,priority,False,limits))
        changed=('Сравнение по этому критерию изменилось.' if before and after and before!=after else
                 'Сравнение по этому критерию осталось тем же.' if before and before==after else 'Сравнение пересчитано.')
        return Check('update',result.hint+' Автор явно заменил ровно одно условие. '+changed+' Это пересчёт условий, не свидетельство прежнего мнения или результата на деле.')
    new='срок' if 'срок' in line else 'цена'
    result=_compare((data,assumed,new,False,limits))
    return Check('update',result.hint+' Это условный сценарий с другим приоритетом; не записывай его как постоянное предпочтение.')

# Propositional consequences over a *declared strict rule set*. Up to 6
# rules, 3 conjunctive premises in one rule, no disjunction or fuzzy meaning.
# The path carries only rule numbers; author text remains unprivileged data.
_PROP=r'[а-я][а-я-]*(?: [а-я][а-я-]*){1,5}'
_RULE=re.compile(r'(?:правило: )?если ('+_PROP+r'(?: и '+_PROP+r'){0,2}), то ('+_PROP+r')')
_FACT=re.compile(r'(факт:|известно, что|гипотеза:|предположение:) ('+_PROP+r')')
_ASK=re.compile(r'(?:следует ли(?: из этого)?, что|можно ли заключить, что) ('+_PROP+r')\?')
_COUNTER_ASK=re.compile(r'(?:найди контрпример|есть ли контрпример),? (?:к выводу,? )?что ('+_PROP+r')\?')
_EFFECT_ASK=re.compile(r'если принять (?:гипотезу|предположение), какие следствия\?')
_HYP_ASK=re.compile(r'если принять (?:гипотезу|предположение), (?:следует ли, что|можно ли заключить, что) ('+_PROP+r')\?')
def _atom(p):
    t=p.split()
    if any(w in {'или','либо','и','если','то','вряд','без','ни','может','возможно','кажется','иногда',
                 'обычно','якобы','все','всегда','вероятно','только','даже','никогда','нет'} for w in t):return None
    if 'не' in t:
        # Restrict the negation to a simple predicate (e.g. «лампа не
        # горит»). Scope/multiword negative predicates need language meaning,
        # not deletion of a particle.
        if len(t)<3 or t.count('не')!=1 or t.index('не')!=len(t)-2:return None
        return (' '.join(x for x in t if x!='не'),False)
    return (p,True)

def _neg(atom):return atom[0],not atom[1]
def _chain_paths(seeds,rules,*,reverse=False):
    """Fixed-point Horn implication with optional sound partial contraposition.

    (A & B) -> C and not C do not rule out either A or B alone. Only if the
    remaining antecedents are established may their conjunction exclude the
    final one. Paths are one derivation, never a proof of real-world causation.
    """
    seen={atom:() for atom in seeds}
    for _ in range(1+2*(len(seen)+4*len(rules))):
        if any(_neg(p) in seen for p in seen):break
        changed=False
        for pos,(antecedents,target) in enumerate(rules,1):
            def add(atom,origins):
                if atom in seen:return False
                seen[atom]=tuple(sorted({pos,*(i for p in origins for i in seen[p])}))
                return True
            if all(p in seen for p in antecedents):changed|=add(target,antecedents)
            if reverse and _neg(target) in seen:
                for p in antecedents:
                    others=tuple(q for q in antecedents if q!=p)
                    if all(q in seen for q in others):
                        changed|=add(_neg(p),(*others,_neg(target)))
        if not changed:break
    return seen,any(_neg(p) in seen for p in seen)

def _path_hint(path):
    if len(path)<2:return ''
    return ' В этой цепочке участвуют условия '+', '.join('№'+str(i) for i in path)+'.'

# Enumerate a bounded, exact Boolean interpretation of author-declared strict
# rules. This may find countermodels missed by forward/partial reverse closure,
# but is never evidence that a symbolic example occurs in the real world.
def _models(known,rules,extra=()):
    atoms=sorted({p[0] for p in known|set(extra)} | {p[0] for ant,b in rules for p in (*ant,b)})
    if len(atoms)>8:return None
    rows=[]
    for bits in product((False,True),repeat=len(atoms)):
        row=dict(zip(atoms,bits))
        def holds(p):return row[p[0]]==p[1]
        if all(holds(p) for p in known) and all(not all(holds(p) for p in ant) or holds(b) for ant,b in rules):rows.append(row)
    return rows

def _advanced_logic(parts):
    if not parts:return None
    counter=_COUNTER_ASK.fullmatch(parts[-1]);effects=_EFFECT_ASK.fullmatch(parts[-1])
    if not counter and not effects:return None
    goal=_atom(counter[1]) if counter else None
    if counter and not goal:return None
    known=set();supposed=set();rules=[];ordered=[]
    for line in parts[:-1]:
        if r:=_RULE.fullmatch(line):
            ant=tuple(_atom(x) for x in r[1].split(' и '));b=_atom(r[2])
            if not all(ant) or not b or len(ant)>3 or len(set(ant))!=len(ant) or len(rules)>=6:return None
            if any(_neg(p) in ant for p in ant):return Check('uncertain','Одно правило требует утверждения и его отрицания одновременно. Проверь формулировку; такое основание не выполняется.')
            rules.append((ant,b))
            for p in (*ant,b):
                if p[0] not in ordered:ordered.append(p[0])
        elif f:=_FACT.fullmatch(line):
            a=_atom(f[2])
            if not a:return None
            (known if f[1] in {'факт:','известно, что'} else supposed).add(a)
            if a[0] not in ordered:ordered.append(a[0])
        else:return None
    if not rules:return None
    if counter:
        if goal[0] not in ordered:ordered.append(goal[0])
        rows=_models(known,rules,[goal,*supposed])
        if rows is None:return Check('uncertain','Для полной локальной проверки контрпримеров больше восьми разных утверждений. Не выдавай неполную проверку за доказательство.')
        if not rows:return Check('uncertain','Ни одной непротиворечивой комбинации для заданных фактов и правил. Не выводи утверждение из противоречия.')
        witness=next((r for r in rows if r[goal[0]]!=goal[1]),None)
        suffix=' Гипотезы не использовались как подтверждённые посылки.' if supposed else ''
        if witness is None:
            return Check('verify','При полном переборе допустимых комбинаций для данных строгих условий ни одна не отрицает проверяемый вывод.'+suffix+' Это условное следование, а не проверка истинности самих посылок.')
        # Only ordinals for first appearance of the normalized, unsigned atom.
        # The user text itself is never interpolated into the privileged hint.
        assignment=', '.join('№'+str(i)+'='+('истина' if witness[p] else 'ложь') for i,p in enumerate(ordered,1))
        return Check('verify','Найден логический контрпример: одна допустимая комбинация удовлетворяет всем заданным фактам и строгим правилам, но отрицает запрошенный вывод. Значения по порядку первого появления разных утверждений без частицы не: '+assignment+'.'+suffix+' Покажи сочетание простыми словами, не называй его произошедшим событием. Отсутствие следования не доказывает ложность вывода в мире.')
    if not supposed:return Check('uncertain','Для условного разбора не названа гипотеза. Не придумывай её вместо автора.')
    base_models=_models(known,rules,supposed)
    trial_models=_models(known|supposed,rules)
    if base_models is None or trial_models is None:return Check('uncertain','Для полной сверки совместимости больше восьми разных утверждений. Сначала сузь условия; не обещай доказанный результат.')
    if not base_models:return Check('uncertain','Сами указанные факты и правила несовместимы. Не строй последствия из противоречия.')
    if not trial_models:return Check('uncertain','Условное принятие заданной гипотезы несовместимо с посылками. Не выдавай произвольные последствия за следствия.')
    base,_=_chain_paths(known,rules);trial,_=_chain_paths(known|supposed,rules)
    newly={p:path for p,path in trial.items() if p not in base and p not in supposed and path}
    # Group implication targets by one explicit derivation length; avoid any
    # claim these are timings, causal probabilities or guaranteed event order.
    hops={p:len(path) for p,path in newly.items()}
    detail=[]
    for n in sorted(set(hops.values())):
        targets=[i for i,(_,b) in enumerate(rules,1) if b in newly and hops[b]==n]
        if targets:detail.append(str(n)+' услов. в цепочке: '+', '.join('№'+str(i) for i in targets))
    if not detail:return Check('uncertain','Прямое применение записанных правил к указанной гипотезе не добавило новых следствий сверх посылок. Не утверждай, что иных последствий в реальности нет.')
    return Check('verify','Раздели уже следующие из фактов выводы и новые прямые следствия только при принятии гипотезы: итоговые правила сгруппированы по числу условий в найденной цепочке ('+'; '.join(detail)+'). Объясни эти переходы по порядку зависимостей, не превращая условную гипотезу в факт. Это не прогноз времени или гарантия реального события.')

def _logic(parts):
    if not parts:return None
    ordinary=_ASK.fullmatch(parts[-1]);conditional=_HYP_ASK.fullmatch(parts[-1])
    if not (asks:=ordinary or conditional) or not (goal:=_atom(asks[1])):return None
    rules=[];known=set();supposed=set()
    for line in parts[:-1]:
        if r:=_RULE.fullmatch(line):
            ants=tuple(_atom(p) for p in r[1].split(' и '))
            b=_atom(r[2])
            if not all(ants) or not 1<=len(ants)<=3 or not b or len(rules)>=6 or len(set(ants))!=len(ants):return None
            if any(_neg(p) in ants for p in ants):
                return Check('uncertain','Одно строгое условие требует одновременно утверждение и его отрицание. Такую предпосылку нельзя считать выполненной; проверь формулировку.')
            rules.append((ants,b))
        elif f:=_FACT.fullmatch(line):
            a=_atom(f[2])
            if not a:return None
            (known if f[1] in {'факт:','известно, что'} else supposed).add(a)
        else:return None
    if not rules:return None
    direct,contradiction=_chain_paths(known,rules)
    if contradiction:
        return Check('uncertain','В явных посылках или их прямых следствиях одновременно получаются утверждение и его отрицание. Покажи несовместимые посылки вместо однозначного вывода.')
    closure,contradiction=_chain_paths(known,rules,reverse=True)
    if contradiction:
        return Check('uncertain','Заявленные условия несовместимы с одним из сообщённых фактов. Выдели расхождение, не делай произвольного вывода.')
    if conditional and not supposed:
        return Check('uncertain','Пользователь не назвал гипотезу для условной проверки. Не придумывай отсутствующую предпосылку.')
    # Conditional check never promotes a supposition into the known set;
    # if actual declared premises suffice already, distinguish this explicitly.
    if conditional:
        trial,conflict=_chain_paths(known|supposed,rules,reverse=True)
        if conflict:return Check('uncertain','При условном принятии этой гипотезы посылки противоречат друг другу. Не делай из противоречия произвольный вывод.')
        if goal in closure:
            return Check('verify','Запрошенное утверждение уже следует из заявленных посылок без принятия гипотезы.'+_path_hint(closure[goal])+' Это логическая проверка, не подтверждение действительности.')
        if _neg(goal) in closure:
            return Check('verify','Из заявленных посылок уже следует отрицание проверяемого утверждения без принятия гипотезы.'+_path_hint(closure[_neg(goal)])+' Это условный вывод, не проверка реального мира.')
        if goal in trial or _neg(goal) in trial:
            target=goal if goal in trial else _neg(goal)
            return Check('uncertain','Только при условном принятии гипотезы получается '+('проверяемое утверждение.' if target==goal else 'отрицание проверяемого утверждения.')+_path_hint(trial[target])+' Это не установленный факт.')
        return Check('uncertain','Даже при условном принятии гипотезы это утверждение и его отрицание не следуют из написанных условий.')
    if goal in known:return Check('verify','Запрошенное утверждение уже прямо дано пользователем. Это посылка в его примере, не независимое доказательство.')
    if goal in closure and goal not in direct:
        return Check('verify','При явно заданном строгом условии его необходимое следствие отрицается, поэтому соответствующее основание исключается, если прочие обязательные предпосылки установлены.'+_path_hint(closure[goal])+' Назови посылки; не смешивай этот способ проверки с обратным утверждением.')
    if goal in direct:
        return Check('verify','Запрошенное утверждение следует в прямом направлении из данных условий и указанного факта.'+_path_hint(direct[goal])+' Обоснуй вывод только этими посылками. Логическое следование не устанавливает причину события или достоверность самих условий.')
    if _neg(goal) in closure:
        return Check('verify','При заявленных посылках следует отрицание проверяемого утверждения.'+_path_hint(closure[_neg(goal)])+' Назови конкретную посылку; это условный вывод, а не проверка реального мира.')
    if supposed:
        trial,conflict=_chain_paths(known|supposed,rules,reverse=True)
        detail=(' При проверке гипотез вместе с посылками возникает противоречие.' if conflict else
                ' При условном принятии гипотез запрошенный вывод получается.' if goal in trial else
                ' При условном принятии гипотез получается отрицание проверяемого утверждения.' if _neg(goal) in trial else '')
        return Check('uncertain','Для вывода по явным правилам недостаточно подтверждённых в примере посылок. Гипотезу можно рассмотреть условно, но не подставлять как установленный факт.'+detail)
    # List the immediate unfilled antecedents without choosing among rival
    # chains. A known-false antecedent is a failed condition, not missing data.
    gaps=[]
    for pos,(sources,target) in enumerate(rules,1):
        if target==goal:
            if any(_neg(source) in closure for source in sources):
                gaps.append((pos,'противоречит сообщённой посылке'))
            else:
                missing=sum(source not in closure for source in sources)
                if missing:gaps.append((pos,'недостающих оснований: '+str(missing)))
    if len(gaps)==1 and gaps[0][1].startswith('недостающих'):
        pos,description=gaps[0]
        return Check('uncertain',f'Для вывода не хватает основания условия №{pos} ({description}). Покажи конкретный незаполненный переход в словах автора: какую предпосылку надо подтвердить. Не добавляй недостающее правило как факт.')
    if gaps:
        detail='; '.join('условие №'+str(i)+': '+desc for i,desc in gaps)
        return Check('uncertain','Ни одна непосредственно записанная цепочка не установила запрошенное утверждение ('+detail+'). Не объявляй его ложным и не придумывай недостающие данные.')
    return Check('uncertain','Запрошенный вывод не следует из прямого применения данных условий. Не обращай условие задом наперёд и не объявляй недоказанное ложным; уточни, какая посылка нужна.')

_FIELD=re.compile(r'(до изменения|после изменения|еще изменилось|наблюдение|гипотеза|цель|уже сделано|не хватает|тогда|сейчас): ([^:;!?]{2,160})')
def _fields(parts,memory):
    tail=parts[-1].rstrip('?')
    data={}
    for s in parts[:-1]:
        f=_FIELD.fullmatch(s)
        if not f or f[1] in data:return None
        data[f[1]]=f[2]
    keys=set(data)
    if tail in {'это причина','значит, это причина','почему это сработало'} and keys in (
            {'до изменения','после изменения'},{'до изменения','после изменения','еще изменилось'},{'наблюдение','гипотеза'}):
        if 'еще изменилось' in keys:line='Автор назвал ещё одно изменение; наблюдавшийся результат не позволяет выделить одну причину.'
        elif 'гипотеза' in keys:line='Отдели наблюдение пользователя от отдельно названной им гипотезы; последняя не подтверждена наблюдением автоматически.'
        else:line='Указаны только состояния до и после. Сам порядок событий не доказывает, что изменение стало причиной результата.'
        return Check('uncertain',line+' Если это важно для решения, назови одно доступное наблюдение, которое различит объяснения.')
    if tail in {'разбей на шаги','что делать дальше','с чего начать'} and keys in (
            {'цель','уже сделано'},{'цель','не хватает'},{'цель','уже сделано','не хватает'}):
        return Check('plan','Сам пользователь указал цель. '+('Не выдавай явно выполненную часть за следующий шаг. ' if 'уже сделано' in data else '')+
                    ('Сначала выясни или получи названную недостающую предпосылку; остальные шаги оставь условными. ' if 'не хватает' in data else '')+
                    'Выдели ближайший шаг. Если данных достаточно, дай 2–4 шага в порядке зависимостей с признаками готовности; последующие шаги зависят от недостающих условий. Не заявляй о выполнении.')
    if tail in {'подойдет ли прошлый урок','можно ли применить тот урок'} and keys=={'тогда','сейчас'}:
        if not memory:return Check('uncertain','К запросу не приложена подтверждённая запись памяти. Сравнить названные ситуации можно; содержание старого урока не придумывай.')
        return Check('verify',('Условия описаны одинаковыми словами. ' if data['тогда']==data['сейчас'] else 'Описания прошлого и текущего условий различаются. ')+
                     'Есть явно приложенная запись, но сам выбор записи не подтверждает её пригодность. Сопоставь её содержание с обеими ситуациями. Не обещай повторения результата.')
    return None

def _condition_task(text,memory):
    # Reuse the exact observable transfer-lab frame; never attach or search
    # lesson records here. Even selected memory may be unrelated to this task.
    if not isinstance(text,str) or not re.match(r'\s*задача:',text,re.I) or _LIT.search(text):return None
    if re.search(r'\b(?:в (?:нашей|этой) (?:сцене|истории)|по замыслу)\b',text,re.I):return None
    from growth_lab import _transfer_task
    frame=_transfer_task(text)
    if not frame or frame[0]!='condition':return None
    head='У задачи явно названо текущее условие. Рассматривай его отдельно от цели; не заменяй предположением. '
    if memory:
        return Check('plan',head+'Есть выбранные материалы памяти, но их выбор не доказывает переносимость прошлого урока. Сопоставь содержание урока и названное условие; при различиях объясни, что стоит проверить заново. Не обещай повторения результата.')
    return Check('plan',head+'Подтверждённая запись памяти не приложена. Реши текущую задачу по указанным данным; не утверждай, что применила прошлый урок, которого нет в запросе.')

def check(text,history=(),*,memory_attached=False):
    if result:=_condition_task(text,memory_attached is True):
        return Check(result.kind,_PREFIX+result.hint)
    parts=_parts(text)
    if not parts:
        frame=interpret(text,history)
        return Check(frame[0],_PREFIX+frame[1]) if frame else None
    depth=_DEPTH.get(parts[-1],'')
    if depth:parts=parts[:-1]
    if not parts:return None
    matrix=_matrix(parts)
    result=_compare(matrix) if matrix else (_follow(parts,history) or _advanced_logic(parts) or _logic(parts) or _fields(parts,memory_attached is True))
    if result is None and (frame:=interpret(text,history)):result=Check(*frame)
    return Check(result.kind,_PREFIX+result.hint+(' '+depth if depth else '')) if result else None
