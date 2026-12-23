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
def _clauses(text):
    if not isinstance(text,str) or not 1<=len(text)<=1200 or _LITERAL.search(text):
        return ()
    result=tuple(i.strip() for i in _SPLIT.split(text.strip()) if i.strip())
    return result if len(result)<=10 else ()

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

# Distinguish two rival explanations only when the author supplied both; one
# observation consistent with both cannot by itself decide between them.
_CAUSE_LABELS={'наблюдение':'seen','что заметил':'seen','результат':'seen',
               'версия а':'a','первое объяснение':'a','версия б':'b','второе объяснение':'b',
               'при версии а':'if_a','прогноз а':'if_a','при версии б':'if_b','прогноз б':'if_b',
               'проверка показала':'test','проверили':'test'}
_CAUSE_ASK={'что это доказывает','какая причина','что вероятнее','какая версия подходит','как отличить причины','причина или совпадение'}
def _cause(lines):
    if len(lines)==2 and re.fullmatch(r'после [^:;!?]{2,85} (?:стало|стали|начал[аи]?|изменил(?:ся|ась|ось)) [^:;!?]{1,75}',lines[0],re.I) and _cue(lines[1]) in {'это причина или совпадение','это из-за этого','значит, это причина','это доказательство','это могло совпасть'}:
        return 'uncertain','Пользователь описал последовательность во времени, но не проверку причины. Не делай причинного вывода и не выдумывай другое изменение. Назови одно различающее наблюдение.'
    if not lines or _cue(lines[-1]) not in _CAUSE_ASK:return None
    data={}
    for line in lines[:-1]:
        m=_FIELD.fullmatch(line)
        if not m or not (k:=_CAUSE_LABELS.get(_cue(m[1]))) or k in data:return None
        data[k]=m[2]
    if not {'seen','a','b'}<=data.keys():return None
    if data['a']==data['b']:return 'uncertain','Два объяснения записаны одинаково. Нельзя представить их как конкурирующие разные причины.'
    if {'test','if_a','if_b'}<=data.keys():
        candidates=[name for name in ('a','b') if data['if_'+name]==data['test']]
        if len(candidates)==1:
            return 'verify','Из двух явно записанных прогнозов с результатом проверки дословно совпал только прогноз '+('А' if candidates==['a'] else 'Б')+'. Это различает данные прогнозы в этом примере, но не доказывает причину или достоверность версии в мире.'
        return 'uncertain',('У обеих версий один и тот же наблюдавшийся прогноз.' if candidates else 'Ни один из двух явных прогнозов не совпал дословно с результатом.')+' По этой проверке нельзя выбрать причину; несовпадение формулировок не доказывает их ложность.'
    return 'uncertain','Есть одно наблюдение и две пользовательские версии. Не добавляй выдуманную третью причину и не выдавай совпадение во времени за доказательство. Предложи проверку, в которой две версии предсказывают разные наблюдаемые результаты.'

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

def interpret(text,history):
    lines=_clauses(text)
    if not lines:return None
    return _cause(lines) or _refs(lines,history) or _goal(lines,history)
