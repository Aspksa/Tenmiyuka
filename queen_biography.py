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

def descriptor(normalized):
    """(facet, slot, value); only exact author's statement, never a question."""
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
                                  "больше всего любит ","интересуется ","держит ","не нарушает ","может ",
                                  "должна ","после ","видит ","бережет ","бережно ","особенно ")):return None
    else:return None
    # Narrow optional adverbs; same proposition has the same slot. Preserve
    # the complete original phrase and punctuation in storage and display.
    clause=re.sub(r"^мечтает (?:когда-нибудь |однажды )","мечтает ",clause)
    return _ATOMS.get(clause) or _soul_descriptor(clause) or _descriptive(clause)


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
    # Dates refer to authorship of the source, not a calendar date in fiction.
    return dict(entries=result[:24],limited=len(rows)>96 or len(result)>24)
