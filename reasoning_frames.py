"""Finite local reading of author-supplied task frames. No storage or lookup.
Never repair identifiers, infer who a pronoun means, or quote the author's prose
in a privileged prompt. A stored frame is not required: rebuild from the
bounded same-model history that the caller is already sending to the provider.
"""
from __future__ import annotations
import re

_LITERAL = re.compile(r'[`«»“”"<>]|^\s*>', re.M)
_REFUSAL=re.compile(r'^(?:нет[,!. ]+)?(?:(?:я )?не (?:могу|буду|продолжу)|остановимся|остановлюсь|я остановилась)(?=[,.!?\s]|$)',re.I)
_SPLIT = re.compile(r'(?<!\d)\.(?:\s+|$)|(?<=\d)\.(?=\s+|$)|[;\n]+')
def _clauses(text,limit=10):
    if not isinstance(text,str) or not 1<=len(text)<=1200 or _LITERAL.search(text):
        return ()
    result=tuple(i.strip() for i in _SPLIT.split(text.strip()) if i.strip())
    return result if len(result)<=limit else ()

def _cue(x):
    return ' '.join(x.casefold().replace('ё','е').rstrip('.!?').split())

def _users(history,n):
    if not isinstance(history,(tuple,list)): return
    for i in range(len(history)-2, max(-1,len(history)-2*n-1), -2):
        u,a=history[i:i+2]
        if not (isinstance(u,dict) and isinstance(a,dict) and u.get('role')=='user' and a.get('role')=='assistant'):
            break
        answer=a.get('content')
        if not isinstance(answer,str) or _REFUSAL.match(answer.strip()):break
        yield u.get('content')

# Values are opaque; use exact equality, including proper names/paths/case.
_LABELS={
    'цель':'goal','моя цель':'goal','задача':'goal','хочу в итоге':'goal',
    'обязательно':'must','условие':'must','важное условие':'must',
    'желательно':'wish','по возможности':'wish','лучше бы':'wish',
    'нельзя':'avoid','исключаем':'avoid',
    'уже сделано':'done','готово':'done','не хватает':'need','пока не хватает':'need',
}
_QUERY={'что дальше','какой следующий шаг','что делать дальше','с чего начать','как действуем дальше',
        'как теперь поступить','напомни цель и ограничения','разбей на шаги','что главное','как теперь планируем'}
_FIELD=re.compile(r'([а-яА-ЯёЁ ]{3,32}):\s*([^:;!?]{1,160})')
_GOALSTART=re.compile(r'(?:хочу|мне нужно|моя задача\s*[—-])\s+((?:подготовить|собрать|закончить|сделать|написать|выбрать|проверить|разобрать)\s+[^:;!?]{2,130})',re.I)
_DELTA=re.compile(r'(уточнение|добавлю|важное дополнение|поправка|уточню|исправление)\s*:\s*(.+)',re.I)

_NATURAL_FIELDS=(
    (re.compile(r'(?:обязательно (?:нужно )?|важно (?=сохранить |оставить ))([^:;!?]{2,130})',re.I),'must'),
    (re.compile(r'(?:желательно |по возможности )([^:;!?]{2,130})',re.I),'wish'),
    (re.compile(r'(?:только без |не используй |исключи )([^:;!?]{2,130})',re.I),'avoid'),
    (re.compile(r'(?:не хватает |пока нет )([^:;!?]{2,130})',re.I),'need'),
)
def _natural_field(line):
    for pattern,label in _NATURAL_FIELDS:
        if m:=pattern.fullmatch(line):return label,m[1].strip()
    return None

def _fields(lines):
    vals=[]
    for line in lines:
        if (m:=_FIELD.fullmatch(line)) and (k:=_LABELS.get(_cue(m[1]))):
            vals.append((k,m[2].strip()))
        elif natural:=_natural_field(line):vals.append(natural)
        else: return None
    return vals

def _frame(lines):
    if not lines:return None
    if (m:=_FIELD.fullmatch(lines[0])) and _LABELS.get(_cue(m[1]))=='goal':first=m[2]
    elif (m:=_GOALSTART.fullmatch(lines[0])):first=m[1]
    else:return None
    more=_fields(lines[1:])
    if more is None or any(k=='goal' for k,v in more):return None
    state={'goal':[first]}
    for k,v in more:
        if v not in state.setdefault(k,[]):state[k].append(v)
    return state

def _delta(lines):
    if len(lines)==1 and (natural:=_natural_field(lines[0])):return False,[natural]
    if not lines or not (m:=_DELTA.fullmatch(lines[0])):return None
    changes=_fields([m[2],*lines[1:]])
    if not changes or len(changes)>3 or any(k=='goal' for k,v in changes):return None
    replace=_cue(m[1]) in {'поправка','исправление'}
    # "Correction: mandatory: ..." replaces one unambiguous old value only.
    if replace and len({k for k,v in changes})!=len(changes):return None
    return replace,changes

def _strip_query(lines):
    return lines[:-1] if lines and _cue(lines[-1]) in _QUERY else lines

def _prior_goal(history):
    revisions=[]
    for raw in _users(history,5):
        old=_clauses(raw)
        if not old:return None
        lines=_strip_query(old)
        if state:=_frame(lines):
            for d in reversed(revisions):
                if not _apply(state,d):return None
            return state
        if d:=_delta(lines):revisions.append(d)
        elif not lines:continue # a same-frame question; no new fact introduced
        else:return None # this also breaks on topic change, stop, unrelated request
    return None

def _apply(state,d):
    replace,changes=d
    for k,v in changes:
        vals=state.setdefault(k,[])
        if replace and len(vals)>1:return False
        if replace:vals[:]=[v]
        elif v not in vals:vals.append(v)
    return True

def _goal(lines,history):
    body=_strip_query(lines)
    state=_frame(body); update=False
    if state is not None:
        if len(state)<2:return None # a standalone goal is only a potential future anchor
    else:
        d=_delta(body)
        if (not d and body) or (state:=_prior_goal(history)) is None:return None
        if d and not _apply(state,d):return 'uncertain','Правка относится сразу к нескольким старым условиям одной группы. Спроси, какое заменяется, вместо молчаливого удаления остальных.'
        update=bool(d)
    hard=set(state.get('must',()))
    avoid=set(state.get('avoid',()))
    if hard & avoid:
        return 'uncertain','Одна и та же явно указанная вещь одновременно обязательна и запрещена. Уточни одно противоречие, прежде чем строить план.'
    if set(state.get('done',())) & set(state.get('need',())):
        return 'uncertain','Одна и та же предпосылка отмечена и готовой, и недостающей. Сверь её состояние, не отмечай выполнение самостоятельно.'
    bits=['Сохрани единственную прямо поставленную цель из видимых реплик текущей задачи.']
    if update:bits.append('Обнови план только с учётом явного уточнения; цель не изменилась.')
    if 'must' in state:bits.append(f'Обязательных условий: {len(hard)}. Они ограничивают выбор.')
    if 'wish' in state:bits.append('Мягкие пожелания учитывай после обязательных условий.')
    if avoid:bits.append('Есть явное исключение: не возвращай его как предложение.')
    if 'done' in state:bits.append('Не выдавай явно выполненную часть за следующий шаг.')
    if 'need' in state:bits.append('Названа недостающая предпосылка. Не перескакивай через неё и не выдавай зависимый шаг за доступный сейчас.')
    bits.append('Если попросили план, дай 2–4 шага в порядке зависимостей с признаками готовности. Не заявляй о выполнении.')
    return ('update' if update else 'plan'),' '.join(bits)

# Numbered task graph: readiness/order comes from stated prerequisites, not
# model guesses. We expose only author-supplied step numbers, never descriptions.
_DAG_HEAD=re.compile(r'(?:план|проверь план|цель):\s*([^:;!?]{2,130})',re.I)
_DAG_STEP=re.compile(r'шаг ([1-6]):\s*([^:;!?]{1,130})',re.I)
_NUM_LIST=r'[1-6](?:\s*(?:,| и )\s*[1-6]){0,5}'
_DAG_DEP=re.compile(r'шаг ([1-6]) зависит от (?:шага |шагов )?('+_NUM_LIST+r')',re.I)
_DAG_STATUS=re.compile(r'(готово|заблокировано|разблокировано|отменить готовность):\s*('+_NUM_LIST+r')',re.I)
_DAG_ASK=_QUERY|{'проверь зависимости','какие шаги доступны','что можно сделать сейчас','есть ли противоречия в плане'}

def _numbers(s):
    return {int(i) for i in re.findall(r'[1-6]',s)}
def _dag_lines(lines):
    return lines[:-1] if lines and _cue(lines[-1]) in _DAG_ASK else lines
def _dag_delta(lines):
    if not lines or len(lines)>3:return None
    changes=[]
    for line in lines:
        if not (m:=_DAG_STATUS.fullmatch(line)):return None
        changes.append((_cue(m[1]),_numbers(m[2])))
    return changes
def _dag_frame(lines):
    if not lines or not _DAG_HEAD.fullmatch(lines[0]):return None
    nodes={};deps={};done=set();blocked=set();conflict=False
    for line in lines[1:]:
        if m:=_DAG_STEP.fullmatch(line):
            n=int(m[1]);conflict|=n in nodes and nodes[n]!=m[2];nodes[n]=m[2]
        elif m:=_DAG_DEP.fullmatch(line):
            deps.setdefault(int(m[1]),set()).update(_numbers(m[2]))
        elif m:=_DAG_STATUS.fullmatch(line):
            k=_cue(m[1])
            if k not in ('готово','заблокировано'):return None
            (done if k=='готово' else blocked).update(_numbers(m[2]))
        else:return None
    if not 2<=len(nodes)<=6:return None
    return nodes,deps,done,blocked,conflict

def _dag_prior(history):
    revisions=[]
    for raw in _users(history,5):
        old=_clauses(raw,16)
        if not old:return None
        body=_dag_lines(old)
        if state:=_dag_frame(body):
            for d in reversed(revisions):
                if not _dag_apply(state,d):return None
            return state
        if d:=_dag_delta(body):revisions.append(d)
        elif not body:continue
        else:return None
    return None

def _dag_apply(state,changes):
    nodes,_,done,blocked,_=state
    for kind,vals in changes:
        if not vals<=nodes.keys():return False
        if kind=='готово':done.update(vals)
        elif kind=='заблокировано':blocked.update(vals)
        elif kind=='разблокировано':
            if not vals<=blocked:return False
            blocked.difference_update(vals)
        else:
            if not vals<=done:return False
            done.difference_update(vals)
    return True

def _numhint(s):return ', '.join('№'+str(i) for i in sorted(s))
def _dag(lines,history):
    body=_dag_lines(lines)
    state=_dag_frame(body);update=False
    if state is None:
        d=_dag_delta(body)
        if (body and not d) or (state:=_dag_prior(history)) is None:return None
        if d and not _dag_apply(state,d):
            return 'uncertain','Поправка ссылается на отсутствующий шаг или неустановленную прежнюю отметку. Не меняй другие шаги; задай один вопрос о соответствующей отметке.'
        update=bool(d)
    nodes,deps,done,blocked,conflict=state
    if conflict:return 'uncertain','Одному номеру шага назначены разные описания. Сверь сам шаг прежде, чем строить порядок.'
    unknown=(set(deps)|set().union(*deps.values(),done,blocked))-nodes.keys()
    if unknown:return 'uncertain','План ссылается на неописанные шаги '+_numhint(unknown)+'. Уточни их назначение, не дополняй граф догадкой.'
    if done&blocked:return 'uncertain','Одни и те же шаги помечены готовыми и заблокированными ('+_numhint(done&blocked)+'). Уточни отметку; не объявляй их выполненными.'
    # Topological elimination: leftover nodes either form a dependency cycle
    # or depend on one. We never mislabel all leftover nodes as cycle members.
    peeled=set()
    for _ in nodes:
        ready={i for i in nodes.keys()-peeled if deps.get(i,set())<=peeled}
        if not ready:break
        peeled.update(ready)
    if len(peeled)!=len(nodes):
        return 'uncertain','В записанных зависимостях есть цикл; порядок для оставшихся шагов '+_numhint(nodes.keys()-peeled)+' нельзя вывести. Не утверждай, что любой из них можно выполнить первым.'
    mismatched={i for i in done if not deps.get(i,set())<=done}
    if mismatched:
        return 'uncertain','Шаги '+_numhint(mismatched)+' отмечены готовыми, но не отмечены готовыми их указанные предпосылки. Сверь состояние, не снимай отметки и не объявляй остальные шаги готовыми автоматически.'
    # Downstream blocks are consequences of the explicitly recorded blocker.
    impacted=set(blocked)
    for _ in nodes:impacted.update(i for i,parents in deps.items() if parents&impacted)
    ready={i for i in nodes.keys()-done-impacted if deps.get(i,set())<=done}
    waiting=nodes.keys()-done-impacted-ready
    bits=['Сверка только названных автором шагов, отметок и зависимостей.']
    if update:bits.append('Пересчитаны последствия указанной поправки к состоянию плана, не изменены описания или цель.')
    if done:bits.append('Со слов автора отмечены готовыми: '+_numhint(done)+'.')
    if blocked:bits.append('Явно заблокированы '+_numhint(blocked)+'.')
    if impacted-blocked:bits.append('Из-за этих блокировок пока недоступны зависимые шаги '+_numhint(impacted-blocked)+'.')
    if ready:bits.append('Ближайшие доступные шаги: '+_numhint(ready)+'. Не угадывай приоритет между шагами без указанной зависимости.')
    if waiting:bits.append('Ещё ждут указанных предпосылок: '+_numhint(waiting)+'.')
    if len(done)==len(nodes):bits.append('Все перечисленные шаги отмечены автором готовыми; это не самостоятельная проверка выполнения.')
    elif not ready:bits.append('По приведённым отметкам нет доступного нового шага. Сначала уточни названную блокировку.')
    bits.append('Назови один следующий шаг с условием готовности; не заявляй, что поручение выполнено.')
    return ('update' if update else 'plan'),' '.join(bits)

# Distinguish up to four rival explanations only when the author supplied
# every one. Literal forecast matching is not a measurement of probability.
_CAUSE_LABELS={'наблюдение':'seen','что заметил':'seen','результат':'seen',
               'версия а':'a','первое объяснение':'a','версия б':'b','второе объяснение':'b',
               'версия в':'c','третье объяснение':'c','версия г':'d','четвертое объяснение':'d',
               'гипотеза а':'a','гипотеза б':'b','гипотеза в':'c','гипотеза г':'d',
               'при версии а':'if_a','прогноз а':'if_a','при версии б':'if_b','прогноз б':'if_b',
               'при версии в':'if_c','прогноз в':'if_c','при версии г':'if_d','прогноз г':'if_d',
               'проверка показала':'test','проверили':'test'}
_CAUSE_ASK={'что это доказывает','какая причина','что вероятнее','какая версия подходит','как отличить причины','причина или совпадение'}
def _cause(lines):
    if len(lines)==2 and re.fullmatch(r'после [^:;!?]{2,85} (?:стало|стали|начал[аи]?|изменил(?:ся|ась|ось)) [^:;!?]{1,75}',lines[0],re.I) and _cue(lines[1]) in {'это причина или совпадение','это из-за этого','значит, это причина','это доказательство','это могло совпасть'}:
        return 'uncertain','Пользователь описал последовательность во времени, но не проверку причины. Не делай причинного вывода и не выдумывай другое изменение. Назови одно различающее наблюдение.'
    if not lines or _cue(lines[-1]) not in _CAUSE_ASK:return None
    data={};conflict=False
    for line in lines[:-1]:
        m=_FIELD.fullmatch(line)
        if not m or not (k:=_CAUSE_LABELS.get(_cue(m[1]))):return None
        conflict|=k in data and data[k]!=m[2]
        data[k]=m[2]
    variants=[x for x in ('a','b','c','d') if x in data]
    if 'seen' not in data or variants!=list('abcd'[:len(variants)]) or len(variants)<2 or any('if_'+name in data and name not in variants for name in 'abcd'):return None
    if conflict:return 'uncertain','Одной явно названной версии, проверке или прогнозу приписаны разные значения. Сверь расхождение, прежде чем сравнивать причины.'
    if len({data[v] for v in variants})!=len(variants):
        return 'uncertain',('Некоторые объяснения' if len(variants)>2 else 'Два объяснения')+' записаны одинаково. Нельзя представить их как конкурирующие разные причины.'
    if 'test' in data and all('if_'+v in data for v in variants):
        candidates=[name for name in variants if data['if_'+name]==data['test']]
        titles=dict(zip('abcd','АБВГ'))
        if len(candidates)==1:
            return 'verify','Из '+('двух' if len(variants)==2 else 'всех '+str(len(variants)))+' явно записанных прогнозов с результатом проверки дословно совпал только прогноз '+titles[candidates[0]]+'. Это различает данные прогнозы в этом примере, но не доказывает причину или достоверность версии в мире.'
        if len(candidates)>1:
            return 'uncertain',('У обеих версий один и тот же наблюдавшийся прогноз.' if len(variants)==2 else 'С результатом совпали несколько прогнозов: '+', '.join(titles[v] for v in candidates)+'.')+' По этой проверке нельзя выбрать причину; несовпадение формулировок не доказывает их ложность.'
        return 'uncertain',('Ни один из двух явных прогнозов' if len(variants)==2 else 'Ни один из явных прогнозов')+' не совпал дословно с результатом. По этой проверке нельзя выбрать причину; несовпадение формулировок не доказывает их ложность.'
    if 'test' in data and any('if_'+v in data for v in variants):
        return 'uncertain','Назван результат проверки, но не записаны прогнозы всех версий. Нельзя считать версию без прогноза исключённой; нужна недостающая проверяемая формулировка.'
    return 'uncertain','Есть одно наблюдение и '+('две пользовательские версии' if len(variants)==2 else str(len(variants))+' пользовательские версии')+'. Не добавляй выдуманную '+('третью причину' if len(variants)==2 else 'причину')+' и не выдавай совпадение во времени за доказательство. Предложи проверку, в которой версии предсказывают разные наблюдаемые результаты.'

_ROSTER={'участники':'people','люди':'people','события':'events','встречи':'events'}
_REFS={'people':{'кто из них','он или она','кому именно','кто именно','кого ты имеешь в виду'},
       'events':{'какое из них','какая именно встреча','о каком событии речь','когда это было'}}
def _refs(lines,history):
    if not lines:return None
    ask=_cue(lines[-1]); domains=[d for d,qq in _REFS.items() if ask in qq]
    if not domains:return None
    candidate=lines[:-1] if len(lines)>1 else _clauses(next(_users(history,1),None))
    if len(candidate)!=1 or not (m:=_FIELD.fullmatch(candidate[0])) or (d:=_ROSTER.get(_cue(m[1]))) not in domains:return None
    # Lists only. No ranking by mention order or assumptions about name/gender.
    items=[s.strip() for s in re.split(r',| и ',m[2])]
    if not 2<=len(items)<=4 or any(not re.fullmatch(r'[А-Яа-яЁё][А-Яа-яЁё -]{0,40}',s) for s in items) or len(set(items))!=len(items):return None
    return 'uncertain','В явном списке несколько '+('людей' if d=='people' else 'событий')+', а критерий выбора не указан. Назови неоднозначность и спроси, кого или что имели в виду. Не выбирай по порядку упоминания, полу или близости последнего слова.'

# Wisdom 4.0: author-framed decisions. Only explicitly named category labels
# are used for strategy selection. It is not safe to guess that free prose is
# a high-risk action or that an unknown action is reversible.
_STRATEGY_HEAD=re.compile(r'стратегия: ([^:;!?]{2,130})',re.I)
_STRATEGY_FIELDS={
    'тип задачи': {'выбор','план','поиск причины','проверка факта','объяснение'},
    'риск': {'высокий','низкий','неизвестен'},
    'обратимость': {'да','нет','неизвестна'},
    'данных достаточно': {'да','нет','неизвестно'},
}
_STRATEGY_ASK={'какую стратегию выбрать','как действовать','как лучше поступить'}
_STRATEGY_METHODS={
    'выбор': 'Сопоставь варианты по обязательным условиям, предпочтениям и цене компромисса.',
    'план': 'Разбей цель на зависимые шаги и назови признак готовности ближайшего.',
    'поиск причины': 'Раздели наблюдения и объяснения; подбери проверку, различающую версии.',
    'проверка факта': 'Сначала отдели проверяемое утверждение от источника и проверь достоверность источника.',
    'объяснение': 'Начни с главного вывода, затем дай один понятный пример и существенное ограничение.',
}
def _strategy_frame(lines):
    if not lines or not _STRATEGY_HEAD.fullmatch(lines[0]):return None
    data={};conflict=False
    for line in lines[1:]:
        m=_FIELD.fullmatch(line)
        if not m or (k:=_cue(m[1])) not in _STRATEGY_FIELDS or (v:=_cue(m[2])) not in _STRATEGY_FIELDS[k]:return None
        conflict|=k in data and data[k]!=v
        data[k]=v
    return (data,conflict) if 'тип задачи' in data else None

def _strategy_delta(lines):
    if len(lines)!=1 or not (m:=_DELTA.fullmatch(lines[0])) or _cue(m[1]) not in {'поправка','исправление'}:return None
    field=_FIELD.fullmatch(m[2])
    if not field or (k:=_cue(field[1])) not in _STRATEGY_FIELDS or (v:=_cue(field[2])) not in _STRATEGY_FIELDS[k]:return None
    return k,v

def _strategy_body(lines):
    return lines[:-1] if lines and _cue(lines[-1]) in _STRATEGY_ASK else lines

def _strategy_prior(history):
    revisions=[]
    for raw in _users(history,4):
        body=_strategy_body(_clauses(raw,8))
        if state:=_strategy_frame(body):
            data,conflict=state
            if conflict:return None
            for k,v in reversed(revisions):
                if k not in data:return None
                data[k]=v
            return data
        if d:=_strategy_delta(body):revisions.append(d)
        else:return None
    return None

def _strategy(lines,history):
    if not lines or _cue(lines[-1]) not in _STRATEGY_ASK:return None
    body=_strategy_body(lines);state=_strategy_frame(body);updated=False
    if state:
        data,conflict=state
        if conflict:return 'uncertain','Поля стратегии содержат разные указания для одной категории. Сверь исходные условия; не выбирай удобное значение.'
    elif (d:=_strategy_delta(body)) and (data:=_strategy_prior(history)) is not None:
        k,v=d
        if k not in data:return 'uncertain','Поправка адресует категорию, для которой прежнее значение не указано. Не утверждай, что она заменяет прошлое решение.'
        data[k]=v;updated=True
    else:return None
    bits=['Выбери подход по прямо указанному пользователем типу задачи.']
    if updated:bits.append('Пересмотри подход после явно исправленного условия; остальные категории сохранены.')
    bits.append(_STRATEGY_METHODS[data['тип задачи']])
    if data.get('данных достаточно')=='нет':
        bits.append('Автор указал нехватку данных: прежде решения назови одну недостающую предпосылку; возможный итог пока условен.')
        kind='uncertain'
    elif data.get('риск')=='высокий' or data.get('обратимость')=='нет':
        bits.append('Автор назвал высокий риск или необратимость. Начни с проверки ограничений и не предлагай необратимый пробный шаг.')
        kind='plan'
    elif data.get('риск')=='низкий' and data.get('обратимость')=='да' and data.get('данных достаточно')=='да':
        bits.append('Если проверка нужна, предложи небольшой обратимый пробный шаг и заранее определи критерий результата; не заявляй о выполнении.')
        kind='plan'
    else:
        bits.append('Неизвестны некоторые предпосылки для безопасного выбора пробного действия. Не считай риск низким или действие обратимым без данных.')
        kind='uncertain'
    return ('update' if updated else kind),' '.join(bits)

# Multiple perspectives: compare stated interests and constraints, not minds.
# Identical strings only. Keep literal user values in the ordinary chat text.
_VIEW_HEAD=re.compile(r'точки зрения: ([^:;!?]{2,130})',re.I)
_VIEW_FIELD=re.compile(r'(сторона|цель|ограничение) ([1-4]): ([^:;!?]{1,130})',re.I)
_VIEW_ASK={'сравни точки зрения','где разногласие','как учесть обе стороны'}
def _views(lines):
    if len(lines)<6 or not _VIEW_HEAD.fullmatch(lines[0]) or _cue(lines[-1]) not in _VIEW_ASK:return None
    values={};conflict=False
    for line in lines[1:-1]:
        if not (m:=_VIEW_FIELD.fullmatch(line)):return None
        key=(_cue(m[1]),int(m[2]));v=m[3].strip()
        conflict|=key in values and values[key]!=v;values[key]=v
    ns={i for k,i in values if k=='сторона'}
    if not 2<=len(ns)<=4 or ns!=set(range(1,len(ns)+1)) or any(i not in ns for k,i in values):return None
    if conflict or len({values['сторона',i] for i in ns})!=len(ns):
        return 'uncertain','Либо одной роли заданы несовместимые значения, либо стороны неоднозначны. Уточни их, прежде чем сравнивать взгляды.'
    if any(('цель',i) not in values for i in ns):return 'uncertain','Для одной или нескольких названных сторон не указана цель. Не придумывай её мнение; спроси о недостающем интересе.'
    goals={i:values['цель',i] for i in ns}
    common=len(set(goals.values()))==1
    clashed={(i,j) for i in ns for j in ns if values.get(('ограничение',j))==goals[i]}
    bits=['Рассмотри '+str(len(ns))+' явно описанные стороны отдельно. Не приписывай людям мотивы, которых автор не назвал.']
    bits.append('Цели записаны одинаково; проверь, действительно ли это общая цель.' if common else 'Формулировки целей различаются; одно различие слов не доказывает конфликт интересов.')
    if clashed:
        if any(i==j for i,j in clashed):bits.append('Цель одной из сторон дословно совпадает с её собственным ограничением. Проверь собственное противоречие.')
        cross=sorted((i,j) for i,j in clashed if i!=j)
        if cross:bits.append('Цель одной стороны дословно названа ограничением другой ('+', '.join('№'+str(i)+' → №'+str(j) for i,j in cross)+'). Уточни характер ограничения, не выдавай совпадение за доказанный конфликт.')
    bits.append('Предложи решение, которое учитывает записанные интересы; отдели предполагаемый компромисс от согласия сторон.')
    return ('uncertain' if clashed else 'compare'),' '.join(bits)

# Priority matrix with author-declared urgency and importance. They are
# independent dimensions: do not infer relative importance from action names.
_PRIORITY_HEAD=re.compile(r'(?:приоритеты|очередность): ([^:;!?]{2,130})',re.I)
_PRIORITY_TASK=re.compile(r'дело ([1-6]): ([^:;!?]{1,130})',re.I)
_PRIORITY_AXIS=re.compile(r'(срочно|важно) ([1-6]): (да|нет)',re.I)
_PRIORITY_ASK={'что важнее','что делать сначала','расставь приоритеты','как расставить приоритеты'}
def _priority_body(lines):
    return lines[:-1] if lines and _cue(lines[-1]) in _PRIORITY_ASK else lines

def _priority_frame(lines):
    if not lines or not _PRIORITY_HEAD.fullmatch(lines[0]):return None
    tasks={};axes={};conflict=False
    for line in lines[1:]:
        if m:=_PRIORITY_TASK.fullmatch(line):
            i=int(m[1]);conflict|=i in tasks and tasks[i]!=m[2];tasks[i]=m[2]
        elif m:=_PRIORITY_AXIS.fullmatch(line):
            k=(_cue(m[1]),int(m[2]));v=_cue(m[3]);conflict|=k in axes and axes[k]!=v;axes[k]=v
        else:return None
    if not 2<=len(tasks)<=6 or set(tasks)!=set(range(1,len(tasks)+1)) or any(i not in tasks for k,i in axes):return None
    return tasks,axes,conflict

def _priority_delta(lines):
    if len(lines)!=1 or not (m:=_DELTA.fullmatch(lines[0])) or _cue(m[1]) not in {'поправка','исправление'}:return None
    if not (m:=_PRIORITY_AXIS.fullmatch(m[2])):return None
    return (_cue(m[1]),int(m[2])),_cue(m[3])

def _priority_prior(history):
    revisions=[]
    for raw in _users(history,4):
        lines=_clauses(raw,20)
        if not lines:return None
        body=_priority_body(lines)
        if state:=_priority_frame(body):
            tasks,axes,conflict=state
            if conflict:return None
            for k,v in reversed(revisions):
                if k not in axes:return None
                axes[k]=v
            return tasks,axes,False
        if d:=_priority_delta(body):revisions.append(d)
        else:return None
    return None

def _priority(lines,history):
    if not lines or _cue(lines[-1]) not in _PRIORITY_ASK:return None
    body=_priority_body(lines);state=_priority_frame(body);updated=False
    if state is None:
        if not (d:=_priority_delta(body)) or (state:=_priority_prior(history)) is None:return None
        key,value=d
        if key not in state[1]:return 'uncertain','У названной категории задачи нет прежней отметки. Уточни её; чужие отметки не менялись.'
        state[1][key]=value;updated=True
    tasks,axes,conflict=state
    if conflict:return 'uncertain','Одна и та же отметка срочности или важности задана дважды с разным значением. Уточни её, не угадывай.'
    labels={('да','да'):'Срочно и важно',('нет','да'):'Важно, но не срочно',('да','нет'):'Срочно, но не важно',('нет','нет'):'Не срочно и не важно'}
    groups={k:set() for k in labels};unknown=set()
    for i in tasks:
        key=(axes.get(('срочно',i)),axes.get(('важно',i)))
        if key in groups:groups[key].add(i)
        else:unknown.add(i)
    bits=['Матрица срочности и важности по явным отметкам автора.']
    if updated:bits.append('Пересчитана одна поправка; остальные оценки сохранены.')
    bits.extend(labels[key]+': '+_numhint(ns)+'.' for key,ns in groups.items() if ns)
    if unknown:bits.append('Не хватает отметок для дел '+_numhint(unknown)+'. Не угадывай и не исключай их из возможных приоритетов.')
    if groups['да','да'] and not unknown:bits.append('Первыми рассмотрены срочные и важные дела.')
    bits.append('Не забывай важное несрочное ради одного только срока. Проверь зависимости и обязательства перед окончательным порядком; внутри группы порядок не задан.')
    return ('update' if updated else 'uncertain' if unknown else 'plan'),' '.join(bits)

def interpret(text,history):
    lines=_clauses(text,20)
    if not lines:return None
    if wisdom:=(_priority(lines,history) or (_strategy(lines,history) if len(lines)<=8 else None) or (_views(lines) if len(lines)<=14 else None)):return wisdom
    if len(lines)>16:return None
    # Wider frames are reserved for bounded numbered graphs or additional
    # explicitly enumerated rival predictions; don't extend old frame bounds.
    extended=_dag(lines,history) or (_cause(lines) if len(lines)<=12 else None)
    if extended:return extended
    return (_refs(lines,history) or _goal(lines,history)) if len(lines)<=10 else None
