"""Small, offline checks on explicitly supplied premises; no model, persistence or lookup.

The generated hint contains only fixed labels, not copied premises or values.
This isn't an evaluator of the model's hidden reasoning or external truth.
"""
from __future__ import annotations
from dataclasses import dataclass
import re
from reasoning_frames import interpret

KINDS=frozenset(('compare','verify','update','plan','uncertain'))
_LIT=re.compile(r'[`«»“”"<>]|^\s*>',re.M)
_LEADS=('сопоставь ','сравнй ','срани ','сравни-ка ','помоги выбрать','уточню:', 'исправление:', 'сравни ', 'что выбрать','поправка:', 'новое условие:', 'а почему именно так','а если срок важнее','а если цена важнее', 'что потеряю, если выберу',
        'если ', 'правило:', 'наблюдение:', 'до изменения:', 'цель:', 'тогда:')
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
    data={}; assumed=set();priority=None;conflict=False;options=set()
    for line in parts[1:]:
        if line in _DEPTH:continue
        if p:=_PRI.fullmatch(line):
            conflict|=priority not in (None,p[1]);priority=p[1];continue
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
    return (data,assumed,priority,conflict) if options else None

def _winner(data,key):
    if ('А',key) not in data or ('Б',key) not in data:return None
    a,b=data[('А',key)],data[('Б',key)]
    return 'А' if a<b else 'Б' if b<a else '='

def _compare(table):
    data,assumed,priority,conflict=table
    if conflict:return Check('uncertain','Для одного условия даны несовместимые значения или приоритеты без явной поправки. Укажи расхождение, не выбирай удобную версию; спроси, какая действует.')
    wins={k:_winner(data,k) for k in ('цена','срок')}
    bits=['Сравни А и Б только по данным автора.']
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
        parts=_parts(u.get('content'))
        m=_matrix(parts)
        if m:
            data,assumed,priority,conflict=m
            if conflict:return None
            for key,cell,value in reversed(updates):
                if key=='priority':priority=value
                elif cell in data or cell in assumed:data[cell]=value;assumed.discard(cell)
                else:return None
            return data,assumed,priority,False
        if len(parts)!=1:return None
        q=parts[0].rstrip('?')
        if p:=_SET_PRIORITY.fullmatch(q):updates.append(('priority',None,p[1]))
        elif c:=_UPDATE.fullmatch(q):
            key,val=_metric(c[2]);updates.append(('cell',(_key(c[1]),key),val))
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
    consequence=re.fullmatch(r'что потеряю, если выберу (?:вариант )?([абab])',line)
    if not correction and not new_priority and not consequence and line not in {'а если срок важнее','а если цена важнее','а почему именно так'}:return None
    table=_prior(history)
    if not table or table[-1]:return None
    data,assumed,priority,conflict=table
    if new_priority:
        result=_compare((data,assumed,new_priority[1],False))
        return Check('update',result.hint+' Автор явно изменил приоритет внутри этого сравнения. Старые цены и сроки не менялись.')
    if consequence:
        name=_key(consequence[1]);wins=[_winner(data,k) for k in ('цена','срок')]
        if None in wins:return Check('uncertain','Для разбора последствий выбора не хватает сообщённых значений. Не подменяй их догадкой.')
        lost=[k for k,w in zip(('цена','срок'),wins) if w not in (name,'=')]
        return Check('compare',_compare(table).hint+' Если выбрать '+name+', '+('уступка по указанным критериям: '+', '.join(lost)+'.' if lost else 'уступки по этим двум критериям нет.')+' Не придумывай отдалённые последствия, для которых данных нет.')
    if line=='а почему именно так':
        c=_compare(table);return Check(c.kind,c.hint+' Обоснуй ответ различием критериев, а не утверждением, что ты уже выбрала такой вариант.')
    if correction:
        key,value=_metric(correction[2]);cell=(_key(correction[1]),key)
        if cell not in data and cell not in assumed:return None
        before=_winner(data,key);data[cell]=value;assumed.discard(cell);after=_winner(data,key)
        result=_compare((data,assumed,priority,False))
        changed=('Сравнение по этому критерию изменилось.' if before and after and before!=after else
                 'Сравнение по этому критерию осталось тем же.' if before and before==after else 'Сравнение пересчитано.')
        return Check('update',result.hint+' Автор явно заменил ровно одно условие. '+changed+' Это пересчёт условий, не свидетельство прежнего мнения или результата на деле.')
    new='срок' if 'срок' in line else 'цена'
    result=_compare((data,assumed,new,False))
    return Check('update',result.hint+' Это условный сценарий с другим приоритетом; не записывай его как постоянное предпочтение.')

# Propositional consequences: exact short affirmative/negated statements. Two
# stated links maximum. No world model, converse, guessed synonym or causation.
_PROP=r'[а-я][а-я-]*(?: [а-я][а-я-]*){1,5}'
_RULE=re.compile(r'(?:правило: )?если ('+_PROP+r'), то ('+_PROP+r')')
_FACT=re.compile(r'(факт:|известно, что|гипотеза:|предположение:) ('+_PROP+r')')
_ASK=re.compile(r'(?:следует ли(?: из этого)?, что|можно ли заключить, что) ('+_PROP+r')\?')
def _atom(p):
    t=p.split()
    if any(w in {'или','либо','и','если','то','вряд','без','ни','может','возможно','кажется','иногда','обычно','якобы','все','всегда','вероятно'} for w in t):return None
    if 'не' in t:
        if t.count('не')!=1 or t.index('не') in (0,len(t)-1):return None
        return (' '.join(x for x in t if x!='не'),False)
    return (p,True)

def _logic(parts):
    if not parts:return None
    asks=_ASK.fullmatch(parts[-1])
    if not asks or not (goal:=_atom(asks[1])):return None
    rules=[];known=set();supposed=set()
    for line in parts[:-1]:
        if r:=_RULE.fullmatch(line):
            a,b=_atom(r[1]),_atom(r[2])
            if not a or not b or len(rules)>=2:return None
            rules.append((a,b))
        elif f:=_FACT.fullmatch(line):
            a=_atom(f[2])
            if not a:return None
            (known if f[1] in {'факт:','известно, что'} else supposed).add(a)
        else:return None
    if not rules:return None
    closure=set(known)
    for _ in rules:closure.update(b for a,b in rules if a in closure)
    if any((p,not sign) in closure for p,sign in closure):
        return Check('uncertain','В явных посылках или их прямых следствиях одновременно получаются утверждение и его отрицание. Покажи несовместимые посылки вместо однозначного вывода.')
    direct=set(closure)
    # A strict rule permits the contrapositive, never the converse. Russian
    # propositions here must be exact lexical pairs; ignore implied synonyms.
    for _ in rules:
        for a,b in rules:
            if a in closure:closure.add(b)
            if (b[0],not b[1]) in closure:closure.add((a[0],not a[1]))
    if any((p,not sign) in closure for p,sign in closure):
        return Check('uncertain','Заявленные условия несовместимы с одним из сообщённых фактов. Выдели расхождение, не делай произвольного вывода.')
    if goal in known:return Check('verify','Запрошенное утверждение уже прямо дано пользователем. Это посылка в его примере, не независимое доказательство.')
    if goal in closure and goal not in direct:
        return Check('verify','При явно заданном строгом условии его необходимое следствие отрицается, поэтому соответствующее основание исключается. Назови посылки; не смешивай этот способ проверки с обратным утверждением.')
    if goal in direct:
        return Check('verify','Запрошенное утверждение следует в прямом направлении из данных условий и указанного факта. Обоснуй вывод только этими посылками. Логическое следование не устанавливает причину события или достоверность самих условий.')
    if (goal[0],not goal[1]) in closure:
        return Check('verify','При заявленных посылках следует отрицание проверяемого утверждения. Назови конкретную посылку; это условный вывод, а не проверка реального мира.')
    if supposed:return Check('uncertain','Для вывода по явным правилам недостаточно подтверждённых в примере посылок. Гипотезу можно рассмотреть условно, но не подставлять как установленный факт.')
    # In a broken chain identify precisely which written premise lacks a bridge.
    # Only expose ordinal labels (the raw propositions stay in the user's data).
    for pos,(source,target) in enumerate(rules,1):
        if target==goal and source not in closure and (source[0],not source[1]) not in closure:
            return Check('uncertain',f'Для вывода не хватает основания условия №{pos}. Покажи конкретный незаполненный переход в словах автора: какую предпосылку надо подтвердить. Не добавляй недостающее правило как факт.')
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

def check(text,history=(),*,memory_attached=False):
    parts=_parts(text)
    if not parts:
        frame=interpret(text,history)
        return Check(frame[0],_PREFIX+frame[1]) if frame else None
    depth=_DEPTH.get(parts[-1],'')
    if depth:parts=parts[:-1]
    if not parts:return None
    matrix=_matrix(parts)
    result=_compare(matrix) if matrix else (_follow(parts,history) or _logic(parts) or _fields(parts,memory_attached is True))
    if result is None and (frame:=interpret(text,history)):result=Check(*frame)
    return Check(result.kind,_PREFIX+result.hint+(' '+depth if depth else '')) if result else None
