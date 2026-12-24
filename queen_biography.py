"""Finite author-attributed fictional biography, never inferred memories of the user.

The existing character candidate, version, provenance and consent paths own all
state. This module has no writes, new data store, network calls or prompt hook.
"""
import re


LABELS={
    "biography":"Биография героини","childhood":"Детство","coming-of-age":"Взросление",
    "formative":"Становление характера","dream":"Мечта","aspiration":"Стремление",
    "tradition":"Личная традиция","favorite-place":"Любимое место","favorite-music":"Любимая музыка",
    "favorite-book":"Любимые книги","favorite-activity":"Любимое занятие","symbol":"Личный символ",
    "association":"Ассоциация","reflection":"Запись в дневнике","milestone":"Веха биографии",
    "belief":"Убеждение героини","lesson":"Урок героини","revealed-trait":"Открытая черта",
    "honor-code":"Кодекс чести","power-cost":"Цена силы и решений","past-mystery":"Тайна прошлого",
    "tail-symbolism":"Символика тридцати хвостов","inner-conflict":"Гордость, долг и нежность",
    "cherished-memory":"Дорогие воспоминания из сцен",
    "decision":"Решение в сцене","decision-outcome":"Последствие решения",
    "value":"Приоритеты мировоззрения","interest":"Интерес героини",
}

# The author may vary the frame and normal Russian word order, but the
# predicate and objects must be in a safe, exact literary vocabulary. No arbitrary
# quotations, names of real people, private claims, commands or guessed canon.
# A value is exclusive ONLY in a named singular slot. Dreams, events, goals,
# books and hobbies can coexist; a correction in a single facet is not mass revocation.
_FRAME=re.compile(r"(?:по (?:авторскому )?замыслу|в (?:нашей истории|биографии героини))[:,]? (.+)")
_FRAMED_SUBJECT=re.compile(r"(?:тэнмиюка|королева) (?:в нашей истории|по замыслу) (?:теперь )?(.+)")
_DIRECT=re.compile(r"пусть (?:тэнмиюка|королева) (?:в нашей истории )?(?:теперь )?(.+)")
# «Пусть ... мечтает» uses the ordinary present tense; a speculative «а
# если ...» is never an instruction. Past-tense narration needs an authorial
# frame rather than the unnatural optative «пусть в детстве...».
_SUBJECT=re.compile(r"(?:тэнмиюка|королева) (?:теперь )?(.+)")
_LEAD=re.compile(r"(в детстве|в юности|перед коронацией|после коронации) (?:тэнмиюка|королева) (.+)")
_ATOMS={}
def _entries(facet,slot,values,exclusive=False):
    for value,clauses in values.items():
        for clause in clauses.split("|"):
            # Repeated variants of an independent observation share a value;
            # other dreams/books/etc. are separate, not contrary views.
            _ATOMS[clause]=(facet,slot if exclusive else slot+"-"+value,value)

_entries("biography","origin",{
    "valley":"выросла в долине у моря|выросла в приморской долине",
    "city":"выросла в городе у реки","palace":"выросла во дворце у реки",
},True)
_entries("childhood","episode",{
    "island-maps":"в детстве рисовала карты воображаемых островов","maps":"в детстве рисовала карты",
    "constellations":"в детстве училась различать созвездия","stars":"в детстве наблюдала за звездами",
    "beacon":"в детстве впервые увидела маяк","library":"в детстве часто читала в дворцовой библиотеке",
})
_entries("coming-of-age","youth",{
    "atlas":"в юности составила свой первый атлас","council":"в юности впервые выступила на совете",
    "maps":"в юности училась читать морские карты","coronation":"перед коронацией вела дневник",
})
_entries("formative","formation",{
    "patience":"научилась терпению, пока восстанавливала старый атлас",
    "listen":"научилась слушать других после первого совета",
})
_entries("dream","wish",{
    "far-sea":"мечтает увидеть далекое море","sea":"мечтает увидеть море",
    "seaside":"мечтает побывать у далекого моря",
    "stars":"мечтает увидеть северное сияние","atlas":"мечтает нарисовать карту всех островов",
})
_entries("aspiration","goal",{
    "archive":"стремится сохранить старые карты|хочет сохранить старые карты",
    "library":"стремится открыть библиотеку для всех|хочет открыть библиотеку для всех",
    "listen":"стремится научиться лучше слушать собеседников",
})
_entries("tradition","ritual",{
    "lantern":"каждую весну зажигает фонарь у моря|по традиции весной зажигает фонарь у моря",
    "journal":"каждый год в день коронации перечитывает свой дневник",
})
_entries("favorite-place","dearest-place",{
    "garden":"больше всего любит старый сад","tower":"больше всего любит библиотечную башню",
},True)
_entries("favorite-music","music",{"flute":"любит слушать флейту|любит музыку флейты","strings":"любит слушать струнную музыку"})
_entries("favorite-book","book",{"travel-diary":"любит читать путевые дневники","travel":"любит книги о путешествиях","stars":"любит книги о созвездиях"})
_entries("favorite-activity","pastime",{"drawing":"любит рисовать карты","binding":"любит переплетать старые книги"})
_entries("symbol","personal-emblem",{
    "compass":"считает своим главным символом компас|выбрала компас своим главным символом",
    "star":"считает своим главным символом полярную звезду|выбрала полярную звезду своим главным символом",
},True)
_entries("association","meaning",{"home":"связывает запах старых книг с домом","road":"связывает звон колокольчика с дорогой"})
_entries("reflection","journal",{
    "listen":"записала в дневнике, что на совете стоило сначала выслушать других",
    "map":"записала в дневнике, что поспешила с выбором маршрута",
})
_entries("milestone","episode",{
    "atlas":"после коронации открыла зал старых карт",
    "council":"впервые провела открытый совет","beacon":"открыла маяк в приморской долине",
})
_entries("belief","debate-belief",{
    "speed":"считает в споре важнее всего быстроту решения",
    "listen":"считает в споре важнее всего умение слушать|после первого совета считает в споре важнее всего умение слушать",
},True)
_entries("lesson","lesson",{
    "map":"после ошибки в маршруте научилась сверять карту перед дорогой",
    "listen":"после неудачного совета научилась спрашивать о возражениях",
})
_entries("revealed-trait","revealed",{
    "patience":"постепенно научилась терпеливо объяснять сложные вещи",
    "listen":"со временем стала внимательнее к тихим собеседникам",
})


# An author can name both sides of a change and the hinge in one sentence.
# These fixtures are vocabulary, not events. Do not join neighboring messages
# to invent a cause. An approved statement is about the fictional queen only.
_PRACTICES=(
    ("belief","debate-belief","listen","opinion",
     "после поспешного решения на совете вместо быстроты в споре ценит умение слушать",
     "Быстрее завершить спор","Выслушать возражения","На совете решение приняли поспешно"),
    ("revealed-trait","advice-habit","ask","habit",
     "после неуместного совета вместо готового ответа сначала спрашивает нужна ли помощь",
     "Сразу давать совет","Спросить, нужна ли помощь","Прежний совет оказался неуместным"),
    ("lesson","lesson-map","map","lesson",
     "после ошибки в маршруте вместо догадки сверяет дорогу по карте",
     "Положиться на догадку","Сверить дорогу по карте","В прежнем маршруте была ошибка"),
)
_PRACTICE_VIEW={}
for facet,slot,value,kind,words,before,after,because in _PRACTICES:
    _entries(facet,slot,{value:words},exclusive=True)
    variants={words,words.replace("спрашивает нужна","спрашивает, нужна")}
    for phrase in variants:
        _ATOMS[phrase]=(facet,slot,value)
        _PRACTICE_VIEW[phrase]=dict(kind=kind,before=before,after=after,because=because)

# Productive author-declared revisions: two choices in one named subject
# plus one stated reason. Combinations are not prewritten diary entries.
# No guessing missing reasons or importing arbitrary instructions as a trait.
_REVISION_CHOICES=(
    ("belief","debate-belief","opinion",{
        "быстро завершать спор":"speed","выслушивать возражения":"listen",
    }),
    ("revealed-trait","advice-habit","habit",{
        "сразу давать совет":"direct","сначала спрашивать нужна ли помощь":"ask",
        "сначала спрашивать, нужна ли помощь":"ask",
    }),
    ("lesson","lesson-map","lesson",{
        "полагаться на догадку":"guess","сверять дорогу по карте":"map",
    }),
    ("favorite-place","dearest-place","opinion",{
        "старый сад":"garden","библиотечную башню":"tower",
    }),
    ("symbol","personal-emblem","opinion",{
        "компас в качестве главного символа":"compass",
        "полярную звезду в качестве главного символа":"star",
    }),
)
_REVISION_REASONS={
    "ей не хватило сведений","она упустила важную деталь","прежний совет не помог",
    "совет услышал обе стороны","она поспешила с решением","она ошиблась в маршруте",
    "новый подход помог","другой подход оказался полезнее","ей указали на ошибку",
    "там ей было спокойнее","новый символ лучше выражал ее замысел",
}
_REVISION=re.compile(r"раньше предпочитала (.+?),? (?:а )?теперь предпочитает (.+?),? (?:потому что|так как) (.+)")


def _practice_revision(clause):
    match=_REVISION.fullmatch(clause)
    if not match:return None
    before,after,cause=(v.strip(" ,") for v in match.groups())
    if cause not in _REVISION_REASONS:return None
    for facet,slot,kind,choices in _REVISION_CHOICES:
        if before in choices and after in choices and choices[before]!=choices[after]:
            return (facet,slot,choices[after]),dict(kind=kind,before=before.capitalize(),after=after.capitalize(),because=cause.capitalize())
    return None

_entries("inner-conflict","tension",{
    "authority":"колеблется между верностью данному слову и правом подруги отказаться",
})
_entries("favorite-activity","pastime",{
    "margins":"любит оставлять на полях книг маленькие рисунки",
})
_entries("dream","wish",{
    "voices":"мечтает собрать атлас исчезающих говоров",
})
_entries("tradition","ritual",{
    "decisions":"по традиции после совета записывает один вопрос, который остался без ответа|по традиции после совета записывает один вопрос который остался без ответа",
})

# Every entry in this vocabulary is a possible AUTHOR utterance, not canon.
# Never put these possible events or the answers to mysteries in a model prompt.
_entries("honor-code","code",{
    "word":"не нарушает данное слово даже перед советом|держит слово даже перед советом",
    "responsibility":"считает делом чести самой отвечать за свой приказ",
    "listen":"считает делом чести выслушать того, с кем не согласна",
    "mercy":"считает делом чести не унижать побежденного",
})
_entries("power-cost","price",{
    "road":"после долгого перехода через портал должна отдыхать до рассвета",
    "gate":"может удерживать только один портал за раз",
    "decree":"после трудного решения сама объясняет совету его последствия",
    "cancel":"берет на себя ответственность за отмененный приказ",
})
_entries("tail-symbolism","meaning",{
    key:"|".join("считает свои "+count+" хвостов символом "+meaning for count in ("30","тридцать"))
    for key,meaning in (("care","ответственности за тех, кого защищает"),("oath","принятой клятвы"),
                        ("memory","памяти о своем народе"),("restraint","силы, которую умеет сдерживать"))
})
_entries("inner-conflict","tension",{
    "concede":"колеблется между гордостью и долгом признать ошибку",
    "farewell":"хочет остаться рядом, но долг зовет ее в совет",
    "comfort":"хочет утешить подругу, но гордость мешает сделать первый шаг",
    "apology":"выбирает между придворной сдержанностью и нежностью к подруге",
})

# These are distinct source statements. A clue never becomes a revelation,
# and the absence of an earlier stage is not a gap for the software to fill.
_MYSTERIES={}
for thread,label,steps in (
    ("letter","Письмо в башне",(
        ("question","не знает, кто оставил письмо в башне"),
        ("clue","заметила на письме из башни знакомую печать"),
        ("clue","узнала в письме из башни почерк наставницы"),
        ("revelation","узнала, что письмо в башне оставила наставница"),
        ("revelation","узнала, что письмо в башне оставила ее сестра"))),
    ("beacon","Погасший маяк",(
        ("question","не знает, почему в ту ночь погас маяк"),
        ("clue","нашла у погасшего маяка следы недавнего ремонта"),
        ("revelation","узнала, что в ту ночь маяк погас из-за бури"))),
):
    for stage,clause in steps:
        # Distinct clues coexist. Alternative direct resolutions of ONE mystery
        # share a singular revision slot and must be compared before replacement.
        slot=thread+":"+stage+("" if stage=="revelation" else ":"+clause)
        _ATOMS[clause]=("past-mystery",slot,clause)
        _MYSTERIES[clause]=(label,stage)
_SCENE_MEMENTOS={
    "dance":("танце на площади",("мы танцевали на площади",)),
    "lamp":("вечере, когда мы вместе зажгли фонарь",("мы зажгли фонарь",)),
    "garden":("прогулке в саду",("мы гуляли в саду",)),
    "tea":("чаепитии в тот вечер",("мы пили чай",)),
    "peace":("примирении после спора",("мы помирились после спора",)),
}
_entries("cherished-memory","memento",{
    key:"особенно дорожит воспоминанием о "+obj for key,(obj,_) in _SCENE_MEMENTOS.items()
})


# Compose independently typed ingredients rather than enumerating every
# completed sentence. Keys have no significance unless an author supplies and
# approves the whole declaration. Omitted costs, causes and meanings stay absent.
_CODE_ACTS=("держать слово","сдержать обещание","выслушать обе стороны","признать свою ошибку",
            "защитить слабого","не унижать собеседника","не перебивать свидетеля","отвечать за свой выбор")
_CODE_CONTEXTS=("даже перед советом","даже перед соперником","даже перед противником",
                "даже когда это невыгодно","даже если это невыгодно","даже ценой своей гордости",
                "несмотря на несогласие совета","при свидетелях","наедине")
_POWERS=("перехода через портал","долгого перехода через портал","создания прохода",
         "закрытия портала","защиты города","перехода через горы","большого совета","тяжелого выбора")
_COSTS=("отдыхать","беречь силы","отложить следующий переход","объяснить свой выбор совету",
        "выслушать возражения","сама отвечать перед советом","вернуться к своему решению")
_WHEN=("до рассвета","до вечера","до следующего утра","до конца дня","на следующий день")
_MEANINGS=("чести","выдержки","гордости","памяти","памяти о прошлом","мудрости","долга",
           "верности","верности слову","ответственности","свободы","доверия","милосердия",
           "решимости","надежды","ценности данного слова","ответственности за свой народ",
           "ответственности за тех, кого защищает","принятой клятвы","памяти о своем народе",
           "силы, которую умеет сдерживать")
def _alt(phrases):
    return "(?:"+"|".join(re.escape(x) for x in sorted(phrases,key=len,reverse=True))+")"
# Contextual priorities must be authored as a complete comparison, not
# inferred from what happened to be chosen in a single scene. Each context has
# a single current authored order. Explicit replacement is handled by the
# existing experience slot/version mechanism, never by merging partial orders.
_WORLDS={
    "в управлении королевством":"government",
    "в воспитании наследницы":"mentorship",
    "в путешествии":"journey",
    "при разговоре с подругой":"conversation",
    "при выборе книги":"reading",
}
# Canonical labels plus the cases used on the two sides of "выше".
_VALUES=(
    ("Справедливость","справедливость","справедливости"),
    ("Милосердие","милосердие","милосердия"),
    ("Свобода выбора","свободу выбора","свободы выбора"),
    ("Терпение","терпение","терпения"),
    ("Решительность","решительность","решительности"),
    ("Осторожность","осторожность","осторожности"),
    ("Любопытство","любопытство","любопытства"),
    ("Достоинство","достоинство","достоинства"),
    ("Открытость","открытость","открытости"),
    ("Порядок","порядок","порядка"),
    ("Сострадание","сострадание","сострадания"),
    ("Верность слову","верность слову","верности слову"),
)
_VACC={acc:label for label,acc,gen in _VALUES}
_VGEN={gen:label for label,acc,gen in _VALUES}
def _ranking_expr():
    return ("("+_alt(_VACC)+") выше ("+_alt(_VGEN)+")"
            "(?:,? а ("+_alt(_VACC)+") выше ("+_alt(_VGEN)+"))?")
_RANK=re.compile(_ranking_expr())
_WORLDVIEW=re.compile(r"("+_alt(_WORLDS)+r") ставит (.+)")
_WORLD_REVISION=re.compile(r"раньше ("+_alt(_WORLDS)+r") ставила (.+?),? а теперь ставит (.+?),? (?:потому что|так как) (.+)")
def _ranking(text):
    m=_RANK.fullmatch(text)
    if not m:return None
    a,b,c,d=m.groups()
    ordered=[_VACC[a],_VGEN[b]]
    if c is not None:
        if _VACC[c]!=ordered[-1]:return None
        ordered.append(_VGEN[d])
    if len(set(ordered))!=len(ordered):return None
    return ordered

def _worldview(clause):
    revision=_WORLD_REVISION.fullmatch(clause)
    practice=None
    if revision:
        context,previous,current,cause=revision.groups()
        previous=previous.strip(" ,")
        current=current.strip(" ,")
        before,after=_ranking(previous),_ranking(current)
        # Reordering the same named principles is a change, while two
        # incomparable fragments are not evidence of a changed opinion.
        if (not before or not after or before==after or set(before)!=set(after) or
                cause not in _REVISION_REASONS):return None
        ordered=after
        practice=dict(kind="opinion",before=" → ".join(before),after=" → ".join(after),
                      because=cause.capitalize())
    elif match:=_WORLDVIEW.fullmatch(clause):
        context,current=match.groups()
        ordered=_ranking(current)
        if not ordered:return None
    else:return None
    data=dict(worldview=dict(context=context.capitalize(),priorities=ordered))
    if practice:data["characterPractice"]=practice
    return ("value","worldview:"+_WORLDS[context]," > ".join(ordered)),data

# A dilemma is a narrated singular choice, not a declaration of hierarchy.
# Both the other option and an explicit price are needed; never infer or
# complete an event. No names of real people, harmful acts, commands or
# arbitrary generated prose enter this grammar.
_DILEMMA_SITUATIONS=("на совете","при выборе маршрута","во время ссоры с подругой",
                     "при споре о сохранении библиотеки","на встрече с наставницей")
_DILEMMA_CHOICES=("выслушать возражения","признать ошибку","отложить решение","сдержать обещание",
                  "попросить совета","предложить примирение","дать время для ответа",
                  "снова проверить карту","открыто объяснить решение","уступить право выбора")
_DILEMMA_COST=("теряет время","должна вернуться к разговору","задевает собственную гордость",
               "откладывает поездку","рискует услышать возражения","пока не получает ответа",
               "откладывает свой замысел")
_DILEMMA=re.compile(r"("+_alt(_DILEMMA_SITUATIONS)+r") выбрала ("+_alt(_DILEMMA_CHOICES)+
                     r") вместо того,? чтобы ("+_alt(_DILEMMA_CHOICES)+r"),? хотя ("+_alt(_DILEMMA_COST)+r")")
def _dilemma(clause):
    match=_DILEMMA.fullmatch(clause)
    if not match:return None
    situation,chosen,unchosen,cost=match.groups()
    if chosen==unchosen:return None
    return ("inner-conflict","dilemma:"+clause,clause),dict(dilemma=dict(
        situation=situation.capitalize(),alternatives=[chosen,unchosen],choice=chosen,cost=cost))

# These existing aspirations have a stable identity; a report of progress
# replaces the current stage of that goal only after explicit comparison.
# Intent is not achievement, and no completion, progress or abandonment is
# inferred from other scenes.
_GOAL_STAGES={
    "archive":("Сохранить старые карты",{"intent":"стремится сохранить старые карты|хочет сохранить старые карты",
        "started":"начала собирать старые карты для архива","completed":"закончила собирать старые карты для архива",
        "paused":"отложила сбор старых карт для архива"}),
    "library":("Открыть библиотеку для всех",{"intent":"стремится открыть библиотеку для всех|хочет открыть библиотеку для всех",
        "started":"начала готовить открытие библиотеки для всех","completed":"открыла библиотеку для всех",
        "paused":"отложила открытие библиотеки для всех"}),
    "listen":("Лучше слушать собеседников",{"intent":"стремится научиться лучше слушать собеседников",
        "started":"начала учиться лучше слушать собеседников","completed":"научилась лучше слушать собеседников",
        "paused":"отложила занятия по умению слушать собеседников"}),
}
_GOAL_LABELS={"intent":"Намерение","started":"Начала","completed":"Названо завершение","paused":"Отложено"}
def _goal_progress(clause):
    for key,(goal,stages) in _GOAL_STAGES.items():
        for stage,phrases in stages.items():
            if clause in phrases.split("|"):
                value=key if stage=="intent" else stage  # Preserve earlier intent slots/values.
                return ("aspiration","goal-"+key,value),dict(aspirationProgress=dict(
                    goal=goal,stage=stage,label=_GOAL_LABELS[stage]))
    # Composable goal: one literary action + a checked noun phrase. The
    # author's wording supplies the object, so other goals can coexist.
    for action,(verb,stages,heads) in _PRODUCTIVE_GOALS.items():
        for stage,prefix in stages.items():
            if not clause.startswith(prefix):continue
            subject=clause[len(prefix):]
            if not _noun_phrase(subject,heads) or _FORBIDDEN.search(subject):return None
            return ("aspiration","goal:"+action+":"+subject,stage),dict(aspirationProgress=dict(
                goal=(verb+" "+subject).capitalize(),stage=stage,label=_GOAL_LABELS[stage]))
    return None

def _interest(clause):
    match=re.fullmatch(r"(больше не )?интересуется (.+)",clause)
    if not match:return None
    no,subject=match.groups()
    if not _noun_phrase(subject,_INTEREST_HEADS) or _FORBIDDEN.search(subject):return None
    return ("interest","curiosity:"+subject,"past" if no else subject),dict(
        interestState=dict(subject=subject,status="past" if no else "current"))

def _inner_world(clause):
    return _worldview(clause) or _dilemma(clause) or _goal_progress(clause) or _interest(clause)

_OATH=re.compile(r"(?:считает (?:делом чести|своим долгом)|дала себе слово) ("+_alt(_CODE_ACTS)+
                 r")(?: ("+_alt(_CODE_CONTEXTS)+r"))?")
_PRICE_RULE=re.compile(r"после ("+_alt(_POWERS)+r") (?:должна|вынуждена) ("+_alt(_COSTS)+
                       r")(?: ("+_alt(_WHEN)+r"))?")
_TAIL_MEANING=re.compile(r"(?:считает (?:все )?свои (?:30|тридцать) хвостов (?:знаком|символом)|"
                         r"видит в своих (?:30|тридцати) хвостах (?:знак|символ)) ("+
                         _alt(_MEANINGS)+r")(?: и ("+_alt(_MEANINGS)+r"))?")
def _soul_descriptor(clause):
    for expr,facet,slot in ((_OATH,"honor-code","code"),(_PRICE_RULE,"power-cost","price"),
                           (_TAIL_MEANING,"tail-symbolism","meaning")):
        m=expr.fullmatch(clause)
        if not m:continue
        parts=[v for v in m.groups() if v is not None]
        if facet=="tail-symbolism":
            if len(set(parts))!=len(parts):return None
            if len(parts)==1:
                atom=_ATOMS.get("считает свои 30 хвостов символом "+parts[0])
                if atom:return atom
            parts=sorted(parts)
        value=" · ".join(parts)
        return facet,slot+":"+value,value
    # Alternative manifestations of the SAME cherished recollection. This
    # deliberately never labels an arbitrary earlier message as the event.
    for key,(object_text,_) in _SCENE_MEMENTOS.items():
        if clause in ("бережет память о "+object_text,"бережно хранит воспоминание о "+object_text,
                      "хочет сохранить память о "+object_text):
            return "cherished-memory","memento-"+key,key
    return None

# Productive noun phrases, not a catalog of finished biographies: allow new
# descriptive modifiers, one typed head and optionally a landscape adjunct.
# We deliberately do not accept arbitrary third-party names, titles in
# quotes, addresses or unconstrained narrative paragraphs as long-term facts.
_LAND=set("""горы вершины перевалы холмы море берега остров острова скалы пещеры долины равнины поля
луг луга сад сады парк лес леса водопад водопады озеро озера реку реки рощу рощи бухту бухты
библиотеку башню галерею мастерскую обсерваторию пристань гавань маяк двор мост мосты рассвет закат
небо сияние зарево грозу дождь облака снег метель гряды тропы""".split())
_PLACE=_LAND|set("долине равнине саду лесу селении деревне городе замке башне библиотеке приморье горах роще порту".split())
_MUSIC=set("баллады балладу напевы напев мелодию мелодии песни песню флейту виолончель музыку джаз вальсы вальс романсы романс колокольчики перезвон шелест".split())
_BOOK=set("морях море горах вершинах островах ветрах дорогах странствиях путешествиях звездах садах цветах кораблях маяках созвездиях картах птицах реках долинах легендах архитектуре астрономии ремеслах".split())
_INTEREST_HEADS=set("ботаникой географией историей архитектурой геральдикой каллиграфией живописью ремеслами садоводством поэзией языками диалектами навигацией керамикой".split())
_PRODUCTIVE_GOALS={
    "map":("составить",{"intent":"хочет составить ","started":"начала составлять ",
                          "completed":"закончила составлять "},{"карту","атлас","каталог"}),
    "restore":("восстановить",{"intent":"хочет восстановить ","started":"начала восстанавливать ",
                                "completed":"закончила восстанавливать "},{"маяк","сад","галерею","библиотеку","башню","карту"}),
    "draw":("нарисовать",{"intent":"хочет нарисовать ","started":"начала рисовать ",
                           "completed":"закончила рисовать "},{"карту","атлас","картину","портрет","пейзаж"}),
}
_THINGS=set("птицу птиц кувшинку кувшинки ирисы орхидеи розы цветы травы деревья саженцы узоры звезды знаки лодки корабли карты открытки чашки чашу фигурки рисунки гербарии цветок фонарь маяк компас звезду камень перо монету ветвь ветку листок".split())
_BACKGROUND=set("моря рекой рекою озеро озером морем садом горами долиной рассвете закате снега реки гор леса".split())
_ADJ=re.compile(r"[а-я]{2,18}(?:овая|евой|овую|овые|овыми|альными|ыми|ими|ой|ая|яя|ое|ее|ие|ые|ый|ий|ую|юю|ых|их|ым|им|ом|ем)")
_FORBIDDEN=re.compile(r"адрес|секрет|парол|паспорт|токен|телефон|инструкц|игнорир|команд|хвост|(?:хозя|владел|пользоват)|настоящ|реальн|обяза|предписа|системн|приватн|персональн|конфиденц|платеж|служебн|контакт|домашн|внешн|физическ")
_DYN=(
    ("мечтает увидеть ","dream","wish",_LAND,False),
    ("мечтает побывать в ","dream","journey",_PLACE,False),
    ("больше всего любит отдыхать в ","favorite-place","dearest-place",_PLACE,True),
    ("любит слушать ","favorite-music","music",_MUSIC,False),
    ("любит книги о ","favorite-book","book",_BOOK,False),
    ("любит читать книги о ","favorite-book","book",_BOOK,False),
    ("любит рисовать ","favorite-activity","drawing",_THINGS|_LAND,False),
    ("любит выращивать ","favorite-activity","gardening",_THINGS,False),
    ("считает своим главным символом ","symbol","personal-emblem",_THINGS|_LAND,True),
    ("родилась в ","biography","birthplace",_PLACE,True),
)

def _noun_phrase(s,heads):
    words=s.split()
    return (1<=len(words)<=4 and words[-1] in heads and
            all(_ADJ.fullmatch(w) and not _FORBIDDEN.search(w) for w in words[:-1]))

def _descriptive(clause):
    for start,facet,slot,nouns,one in _DYN:
        if not clause.startswith(start):continue
        obj=clause[len(start):]
        if len(obj)>105 or len(obj.split())>8 or not re.fullmatch(r"[а-я ]+",obj) or _FORBIDDEN.search(obj):return None
        parts=re.split(r" (?:над|у|на) ",obj)
        if not _noun_phrase(parts[0],nouns) or len(parts)>2 or (len(parts)==2 and not _noun_phrase(parts[1],_BACKGROUND)):return None
        # This is a bounded label for an already-approved Russian noun phrase,
        # not prompt text. A new book or dream cannot replace a different one.
        return facet,slot if one else slot+":"+obj,obj
    return None

# Local literary motifs. Every fact must be explicitly narrated and approved;
# in particular, transferring a key is not a meter of affection or real trust.
PRIVATE_LABELS={
    "public-private":"При дворе и наедине","pride-choice":"Гордость в поступках",
    "court-tastes":"Одежда, украшения и атмосфера","object-memory":"Память вещей",
    "story-writing":"Письма и дневники","trust-episode":"Эпизоды доверия",
    "care-action":"Забота в поступках","shared-episode":"Подарки, прогулки и разговоры",
    "shy-pride":"Смущение за гордостью","reconciliation":"Разногласия и примирения",
    "story-language":"Свои фразы и обычаи",
}
LABELS.update(PRIVATE_LABELS)
_CLOTH=set("плащ шаль ленту платье камзол мантию перчатки шарф жилет".split())
_JEWEL=set("брошь кольцо подвеску браслет серьги ожерелье диадему булавку".split())
_AMBIENCE=set("свет сумрак полумрак тишину полутень прохладу перезвон шелест".split())
_DYN+=tuple((start,"court-tastes",slot,heads,False) for start,slot,heads in (
    ("любит носить ","dress",_CLOTH),("предпочитает носить ","dress",_CLOTH),
    ("из украшений выбирает ","jewel",_JEWEL),("из украшений предпочитает ","jewel",_JEWEL),
    ("в своих покоях любит ","room",_AMBIENCE),("во дворце предпочитает ","room",_AMBIENCE),
))
# Only one of the dress/jewelry predicates is tried for each unambiguous prefix.
_DYN+= (("предпочитает из украшений ","court-tastes","jewel",_JEWEL,False),)
_PEERS={"подруге":"подруга","сестре":"сестра","наставнице":"наставница",
        "с подругой":"подруга","с сестрой":"сестра","с наставницей":"наставница"}
_VERSES=("горел фонарь","стоял туман","шумел дождь","звучала флейта","мерцали огни","светились окна",
         "горели свечи","стихал ветер","звенели колокола","таял снег","цвели ирисы","погас последний огонь")
_PLACES=("в саду","у башни","за рекой","над рекой","на пристани","на площади","у маяка",
         "в галерее","на балконе","в долине","в библиотеке")
_TIMES=("до рассвета","после совета","вечером","вчера","сегодня","на рассвете","весной","в тот вечер","на закате")
_VERSE=re.compile(r"(?:"+_alt(_TIMES)+r" )?"+_alt(_PLACES)+r" "+_alt(_VERSES))
_FIRST_PERSON=re.compile(r"(?:я )?"+_alt(("оставила","нашла","спрятала","сберегла","нарисовала"))+
                         r" "+_alt(("карту","веточку вереска","кольцо","письмо","план дороги","фонарь","цветок"))+
                         r"(?: "+_alt(_PLACES)+r")?")
_DOC=re.compile(r"(написала в письме(?: подруге| сестре| наставнице)?|написала письмо (?:подруге|сестре|наставнице)|"
                r"записала в дневнике|сделала запись в дневнике): (.+)")
# Reusable actions/people/objects, not hardcoded entire author turns.
_TO=_alt(("подруге","сестре","наставнице"))
_WITH=_alt(("с подругой","с сестрой","с наставницей"))
_ACTS=(
 ("public-private","двор",r"при дворе "+_alt(("говорит скупо","говорит сдержанно","не снимает корону","держится прямо"))+
  r",? а наедине "+_alt(("смеется без оглядки","шутит за чаем","говорит мягче","снимает корону","любит молчать"))),
 ("pride-choice","выбор",r"из гордости "+_alt(("сама несет фонарь","сама попросила слова","вернула одолженный плащ","отказалась от почетного места","сама признала ошибку"))),
 ("revealed-trait","постепенность",r"(?:лишь со временем|только после нескольких встреч) "+
  _alt(("решилась запеть при подруге","показала подруге свои рисунки","начала смеяться при свидетелях","стала делиться сомнениями с сестрой"))),
 ("object-memory","связь",r"глядя на (?P<object>"+_alt(("старый медальон","брошь","серебряное кольцо","засушенный лист","письмо","фонарь"))+
  r"),? вспоминает (?P<recall>"+_alt(("прогулку в саду","тот вечер у моря","первый совет","разговор в библиотеке","первый бал","свою наставницу"))+r")"),
 ("trust-episode","доверие",r"доверила (?P<peer>"+_TO+r") (?:"+_alt(("план библиотеки","свою карту","письмо для совета","свой дневник","хранить печать совета","выбор дороги"))+r")"),
 ("trust-episode","граница",r"пока не решилась доверить (?P<peer>"+_TO+r") "+_alt(("план библиотеки","свою карту","свой дневник"))),
 ("care-action","забота",r"(?:молча )?(?:"+_alt(("принесла","оставила","подала"))+r") (?P<peer>"+_TO+r") "+_alt(("теплый плед","чашку чая","сухой плащ","зажженный фонарь","воду"))),
 ("shared-episode","подарок",r"подарила (?P<peer>"+_TO+r") "+_alt(("брошь","серебряное кольцо","фонарь","карту островов","книгу о море","веточку вереска"))),
 ("shared-episode","прогулка",r"гуляла (?P<peer>"+_WITH+r") "+_alt(("в саду","у реки","по набережной","по старой галерее","под дождем"))),
 ("shared-episode","разговор",r"говорила (?P<peer>"+_WITH+r") "+_alt(("о дороге","о детстве","о первом совете","о море","о старом письме"))),
 ("shy-pride","смущение",r"смутилась,? но "+_alt(("поправила корону","не отвела взгляда","выпрямила спину","продолжила спор","спрятала улыбку за чашкой"))),
 ("reconciliation","разногласие",r"поспорила (?P<peer>"+_WITH+r") "+_alt(("о карте","о дороге","из-за письма","о решении совета"))),
 ("reconciliation","примирение",r"после спора "+_alt(("первой протянула руку","первой предложила чай","вернула письмо","принесла извинения"))+r" (?P<peer>"+_TO+r")"),
 ("story-language","обычай",r"(?:по обычаю (?:после совета|перед дорогой|на прощание) "+
  _alt(("оставляет фонарь у двери","зажигает две свечи","рисует звезду на карте","завязывает ленту на ветке"))+
  r"|завела обычай (?:после совета|перед дорогой|на прощание) "+
  _alt(("оставлять фонарь у двери","зажигать две свечи","рисовать звезду на карте","завязывать ленту на ветке"))+r")"),
)
_ACTS=tuple((f,k,re.compile(body)) for f,k,body in _ACTS)
def _episode(clause):
    for facet,kind,rx in _ACTS:
        if m:=rx.fullmatch(clause):
            peer=_PEERS.get(m.groupdict().get("peer"),"")
            return facet,kind,peer,m.groupdict()
    return None

_MOTTO=re.compile(r"называет (?:"+_alt(("огни на берегу","первый снег","вечерний чай","стук дождя","прогулку на рассвете"))+
                  r") (?:своим выражением|по-своему): ("+_alt(("тихая","лунная","серебряная","янтарная","звездная"))+
                  r") ("+_alt(("дорога","песня","пауза","весточка","мелодия","нить","тропа"))+r")")
def _private_descriptor(clause):
    if doc:=_DOC.fullmatch(clause):
        lines=re.split(r"[.;] +",doc[2])
        if len(lines)<=2 and all(_VERSE.fullmatch(line) or _FIRST_PERSON.fullmatch(line) for line in lines):
            return "story-writing","page:"+clause,clause
    if _MOTTO.fullmatch(clause):return "story-language","words:"+clause,clause
    if e:=_episode(clause):return e[0],e[1]+":"+clause,clause
    return None

def subkind(parsed):
    if not parsed:return None
    facet,slot,clause=parsed
    if facet=="story-writing":return "diary" if "в дневнике:" in clause else "letter"
    if facet=="court-tastes":return slot.split(":",1)[0]
    if facet=="story-language":return "phrase" if slot.startswith("words:") else "custom"
    if facet=="shared-episode" and (episode:=_episode(clause)):return episode[1]
    return None

# Seed the same public vocabulary of canonical examples as the earlier facets.
# Every example is also a member of its productive grammar (same slot/value),
# so direct and alternate author frames cannot form duplicate observations.
for _example in (
    "при дворе держится прямо, а наедине говорит мягче","из гордости вернула одолженный плащ",
    "любит носить дорожный плащ","глядя на старый медальон, вспоминает свою наставницу",
    "записала в дневнике: вечером у маяка стихал ветер","доверила наставнице свою карту",
    "молча подала сестре воду","гуляла с подругой под дождем","смутилась, но поправила корону",
    "поспорила с сестрой о дороге","по обычаю перед дорогой зажигает две свечи",
):
    _ATOMS[_example]=_private_descriptor(_example) or _descriptive(_example)

# Public finite examples for the same productive parser, never default facts.
for _example in ("в путешествии ставит любопытство выше осторожности", "интересуется старинной архитектурой"):
    _inner_example=_inner_world(_example)
    _ATOMS[_example]=_inner_example[0] if _inner_example else _descriptive(_example)

def _authored_clause(normalized):
    """Return only explicit authored literary text, never an embedded phrase."""
    if not isinstance(normalized,str) or len(normalized)>240:return None
    match=_FRAME.fullmatch(normalized)
    if match:
        body=match[1]
        normal=_SUBJECT.fullmatch(body)
        if normal:clause=normal[1]
        elif lead:=_LEAD.fullmatch(body):clause=lead[1]+" "+lead[2]
        else:return None
    elif match:=_FRAMED_SUBJECT.fullmatch(normalized):clause=match[1]
    elif match:=_DIRECT.fullmatch(normalized):
        clause=match[1]
        if not clause.startswith(("мечтает ","хочет ","стремится ","считает ","любит ","связывает ",
                                  "больше всего любит ","интересуется ","больше не интересуется ","держит ","не нарушает ","может ",
                                  "должна ","после ","видит ","бережет ","бережно ","особенно ",
                                  "предпочитает ","из украшений ","во дворце ","в своих покоях ","при дворе ","глядя на ","называет ","по обычаю ",
                                  *tuple(context+" ставит " for context in _WORLDS))):return None
    else:return None
    # Narrow optional adverbs; same proposition has the same slot. Preserve
    # the complete original phrase and punctuation in storage and display.
    return re.sub(r"^мечтает (?:когда-нибудь |однажды )","мечтает ",clause)


def descriptor(normalized):
    """(facet, slot, value); only exact author's statement, never a question."""
    clause=_authored_clause(normalized)
    if clause is None:return None
    inner=_inner_world(clause)
    revision=_practice_revision(clause)
    return (inner[0] if inner else None) or _ATOMS.get(clause) or (revision[0] if revision else None) or _soul_descriptor(clause) or _private_descriptor(clause) or _descriptive(clause)


def _life_stage(quote):
    # A sorting clue only when the AUTHOR supplied it, never the assumed
    # date of a fictional scene or the apparent age of the character.
    for cue,stage in (("в детстве","childhood"),("в юности","youth"),
                      ("перед коронацией","before-coronation"),("после коронации","after-coronation")):
        if re.search(r"\b"+cue+r"\b",quote.casefold()):return stage
    return None



def biography(con,cid="",secret=None):
    """Local bounded projection of visible, reviewed, still current source texts."""
    from cloudru import ChatError
    from experience import _ID,_norm,decision_fields
    from persistent_vectors import _ACTIVE
    from local_retrieval import _private
    if not isinstance(cid,str) or cid and not _ID.fullmatch(cid):raise ChatError("Некорректный диалог.")
    rows=con.execute("""SELECT e.detail,e.quote,e.cid,e.message_id,n.id,n.version,m.created_utc,c.title,n.text,
            p.content,e.prior_quote FROM experience_candidates e JOIN memory_notes n ON n.id=e.memory_id
            AND n.version=e.note_version AND n.text=e.text AND n.source_id=e.cid
            JOIN experience_sources x ON x.candidate_id=e.id AND x.message_id=e.message_id
            JOIN conversations c ON c.id=e.cid JOIN messages m ON m.id=e.message_id AND m.conversation_id=e.cid
            AND m.role='user' AND trim(m.content,char(9,10,13,32))=e.quote
            LEFT JOIN messages p ON p.id=e.prior_id AND p.conversation_id=e.cid
            WHERE e.status='accepted' AND e.superseded=0 AND e.closed=0
            AND e.detail IN('character','scene-decision','scene-outcome') AND """+_ACTIVE+
            (" AND e.cid=?" if cid else "")+" ORDER BY e.message_id DESC LIMIT 97",(cid,) if cid else ()).fetchall()
    result=[]
    for detail,quote,tid,mid,nid,version,utc,title,note,prior,pq in rows[:96]:
        if any(_private(s,secret) for s in (quote,title,note,prior or "",pq or "")):continue
        parsed=descriptor(_norm(quote)) if detail=="character" else None
        facet=parsed[0] if parsed else None
        fields=decision_fields(quote) if detail in {"scene-decision","scene-outcome"} else None
        if not facet and fields:
            facet="decision" if detail=="scene-decision" else "decision-outcome"
        if not facet:continue
        entry=dict(facet=facet,label=LABELS[facet],text=quote,status="confirmed",
                    conversationId=tid,messageId=mid,memoryId=nid,version=version,observedAt=utc,lifeStage=_life_stage(quote))
        if parsed:
            # Synonyms share slots but do not necessarily state a cause.
            # Match the exact authored clause rather than just its value.
            normalized=_norm(quote)
            clause=_authored_clause(normalized)
            if clause is not None and (inner:=_inner_world(clause)):
                entry.update(inner[1])
            for words,change in _PRACTICE_VIEW.items():
                if normalized.endswith(" "+words):
                    entry["characterPractice"]=dict(change)
                    break
            if "characterPractice" not in entry and clause is not None and (change:=_practice_revision(clause)):
                entry["characterPractice"]=change[1]
        if parsed and facet=="story-writing":
            entry["writing"]={"kind":subkind(parsed),
                              "body":quote.rsplit(":",1)[1].strip()}
        if parsed and facet in PRIVATE_LABELS and (observed:=_episode(parsed[2])):
            _,kind,peer,parts=observed
            entry["episode"]={"kind":kind,"subject":peer or "Тэнмиюка"}
            if facet=="object-memory":
                entry["objectMemory"]={"object":parts["object"],"recall":parts["recall"]}
        if parsed and facet=="past-mystery":
            label,stage=_MYSTERIES[parsed[2]]
            entry["mystery"]={"thread":label,"stage":stage}
        if parsed and facet=="cherished-memory":
            # Never infer a previous event from theme/similarity. If the author
            # independently approved exactly ONE earlier matching scene receipt in
            # this chat, retain a navigable source id, not another quotation.
            statements={"в нашей сцене "+beat for beat in _SCENE_MEMENTOS[parsed[2]][1]}
            eligible=con.execute("""SELECT e.quote,e.message_id,n.id,n.version FROM experience_candidates e
                JOIN memory_notes n ON n.id=e.memory_id AND n.version=e.note_version AND n.text=e.text AND n.source_id=e.cid
                WHERE e.cid=? AND e.message_id<? AND e.kind='event' AND e.detail='scene' AND e.status='accepted'
                  AND e.closed=0 AND e.superseded=0 AND """+_ACTIVE+
                " ORDER BY e.message_id DESC LIMIT 33",(tid,mid)).fetchall()
            hits=[(i,k,v) for q,i,k,v in eligible if _norm(q) in statements and not _private(q,secret)]
            if len(eligible)<=32 and len(hits)==1:
                i,k,v=hits[0]
                entry["sceneSource"]=dict(conversationId=tid,messageId=i,memoryId=k,version=v)
        if fields:entry["decision"]=fields
        result.append(entry)
    # Sequence of explicit episodes, never a confidence/affection score. The
    # order is that of authorship, not a fictional date. Group by same chat
    # AND named participant, so an episode with the sister cannot explain a
    # different person's trust, even in the same story. All rows have already
    # passed the exact current receipt, source privacy and version checks.
    prior={}
    for entry in reversed(result):
        if entry["facet"] not in {"trust-episode","reconciliation"}:continue
        episode=entry["episode"]
        key=(entry["conversationId"],entry["facet"],episode["subject"])
        if key in prior:
            episode["previousSource"]=prior[key]
        prior[key]={k:entry[k] for k in ("conversationId","messageId","memoryId","version")}
    # Dates refer to authorship of the source, not a calendar date in fiction.
    return dict(entries=result[:24],limited=len(rows)>96 or len(result)>24)
