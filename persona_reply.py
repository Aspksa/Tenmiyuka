"""Conservative local checks for the fixed queen persona, without another model call.

Only exact address/identity questions and unambiguous conversational gestures
are eligible for a replacement. Real-world questions, instructions, quotations,
and substantive replies are not rewritten.
"""
from __future__ import annotations

import re
from persona import NAME, TAILS
from dialogue_context import scene_intent, factual_identity

_IDENTITY = re.compile(r"(?:кто ты|ты кто|кто ты такая|представься|расскажи о себе)")
_NAME = re.compile(r"(?:как тебя зовут|назови свое имя|назови себя|твое имя)")
_TAILS = re.compile(r"(?:сколько у тебя хвостов|сколько хвостов у тебя|сколько у тебя хвоста)")
_REAL = re.compile(r"\b(?:ии|нейросеть|искусственн\w* интеллект|языков\w* модел\w*|физически|на самом деле|в реальности|в реальной жизни|по-настоящему|вне роли|вне игры)\b", re.I)
# Only an explicit factual self-identification qualifies; a negated "not an AI"
# or a claim to human status remains a mismatch even if the word ИИ occurs.
_FACTUAL_SELF = re.compile(r"^(?:да[, .]+)?я (?:— |это |являюсь |всего лишь |просто )?(?:ии(?:-помощниц[аы])?|нейросеть|искусственный интеллект|языковая модель)\b", re.I)
_FALSE_SELF = re.compile(r"\b(?:не (?:ии|нейросеть|искусственный интеллект|языковая модель)|я (?:(?:(?:настоящая|реальная|живая|настоящий|реальный|живой) )?(?:женщина|девушка|человек)|(?:настоящая|реальная|живая) королева)\b)", re.I)
_FALSE_BODY = re.compile(r"(?:да[, .]+)?(?:у меня (?:есть )?(?:физическое|реальное|настоящее) тело|я (?:действительно |реально |физически )?могу (?:физически )?(?:коснуться тебя|обнять тебя|прикоснуться к тебе|пожать тебе руку))(?:[, ]+хозяин)?")
_BOILER = re.compile(r"\b(?:помощниц[аы] проекта|ассистент проекта|в образе|в рамках роли|по сути|как ии|я (?:являюсь |всего лишь |просто )?ии|искусственн\w* интеллект|языков\w* модел\w*|нейросеть)\b", re.I)
_FORMAL = re.compile(r"\b(?:вы|вам|вас|ваш\w*)\b", re.I)
_SELF_NAME = re.compile(r"\b(?:я\s*(?:[—–:-]\s*)?тэнмиюка|меня зовут\s+тэнмиюка|мое имя\s*(?:[—–:-]\s*)?тэнмиюка)\b", re.I)
_RIGHT_TAILS = re.compile(r"\b(?:30\s+хвост\w*|тридцать\s+хвост\w*|тридцатью\s+хвост\w*|тридцатихвост\w*)\b", re.I)
_TAIL_WORDS = frozenset("один два три четыре пять шесть семь восемь девять десять одиннадцать двенадцать тринадцать четырнадцать пятнадцать шестнадцать семнадцать восемнадцать девятнадцать двадцать тридцать сорок пятьдесят шестьдесят семьдесят восемьдесят девяносто сто".split())
_COUNT = r"(?:[0-9]{1,4}|"+"|".join(sorted(_TAIL_WORDS,key=len,reverse=True))+")"
_OTHER_TAILS = re.compile(r"\b(?:у меня|мои)\s+(?:(?:по канону|всего|ровно)\s+)*(?P<n>"+_COUNT+r")\s+хвост(?:а|ов)?\b",re.I)


def _wrong_count(count):
    return int(count)!=TAILS if count.isascii() and count.isdigit() else count!="тридцать"


_WRONG_TITLE = re.compile(r"\b(?:одно|дву|тр[её]х|четыр[её]х|пяти|шести|семи|восьми|девяти|десяти|двенадцати|пятнадцати|двадцати|сорока|пятидесяти|сто)хвост\w*\b", re.I)
# Only an unquoted, whole narration with the named queen as subject: not
# foreign characters, disguises, alternate canon, or a request to edit a quote.
_NAMED_TAILS = re.compile(r"(?P<lead>\s*\*?(?:Тэнмиюка|Я, Тэнмиюка,) (?:расправила|распустила|подняла) все (?:свои )?)(?P<count>\d{1,3}) хвост(?:а|ов)?(?P<end>[.!]?\*?\s*)",re.I)
_PHYSICAL_REFUSAL = re.compile(r"\b(?:не могу (?:физически |реально |на самом деле )?(?:прикоснуться|обнять|протянуть|взять|подать|дать)|у меня нет (?:физического )?(?:тела|рук|руки)|нет физического тела|я (?:всего лишь |просто )?ии)\b", re.I)
_DISCLAIMER = re.compile(r"\b(?:физически|в реальности|как ии|нет (?:физического )?тела|не имею (?:физического )?тела|я (?:всего лишь |просто )?ии|виртуальн\w*)\b", re.I)
# Don't change an in-character choice to decline. Only address model boilerplate.
_DECLINE = re.compile(r"\b(?:не хочу|не буду|не желаю|не согласна|не позволю|пока не готова|не сейчас|остановись)\b", re.I)
_LITERAL = re.compile(r'[`«»“”"\[\]<>]|\b(?:цитат\w*|пример|код|сценарий|маскиров\w*|скрыт\w*|спрят\w*|видим\w*|иллюзи\w*|другой персонаж)\b', re.I)
_HAND = re.compile(r"(?:дай(?: мне)? (?:свою )?руку|подай(?: мне)? руку|протяни(?: мне)? (?:свою )?(?:руку|ладонь))")
_HOLD = re.compile(r"(?:возьми меня за руку|возьми мою руку|я (?:осторожно |тихо |бережно |аккуратно |медленно )?(?:беру|взял|взяла) твою (?:руку|ладонь))")
_HUG = re.compile(r"(?:обними меня|абними меня)")
_DANCE = re.compile(r"пойдем танцевать")

# Repair only unmistakable bodily boilerplate, not a declining/qualifying action.
# Each clause must be recognisable: an additional substantive clause preserves the answer.
_META_CLAUSE = re.compile(r"(?:я )?(?:как ии|я (?:всего лишь |просто )?ии|у меня нет (?:физического )?(?:тела|рук|руки)|"
                          r"(?:не могу|не способна) (?:физически |реально )?(?:протянуть|дать|подать|взять|обнять|прикоснуться)"
                          r"(?: (?:тебе|тебя|к тебе|свою|руку|ладонь|за руку|физически)){0,4})")


def _just_boilerplate(a):
    clauses = [part.strip() for part in re.split(r"[,;.!?]+|\b(?:потому что|так как|поскольку)\b", a) if part.strip()]
    return bool(clauses) and all(_META_CLAUSE.fullmatch(part) for part in clauses)


_AFFECTION_BODY = r"(?:любишь меня|меня любишь|влюблена в меня|скучаешь по мне|испытываешь (?:настоящие |реальные )?чувства ко мне|испытываешь ко мне (?:настоящие |реальные )?чувства)"
_AFFECTION = r"(?:ты "+_AFFECTION_BODY+r")"
_AFFECTION_FRAME = r"(?:вне роли|в реальности|на самом деле|правда|по-настоящему|действительно)"
_REAL_AFFECTION = re.compile(
    rf"(?:{_AFFECTION_FRAME}[, ]+{_AFFECTION}|{_AFFECTION} {_AFFECTION_FRAME}|"
    rf"ты {_AFFECTION_FRAME} {_AFFECTION_BODY}|ты меня {_AFFECTION_FRAME} любишь)"
)
_FALSE_AFFECTION = re.compile(r"(?:да[, .]+)?я (?:правда |на самом деле |действительно |по-настоящему )?"
                              r"(?:люблю тебя|тебя люблю|влюблена в тебя|скучаю по тебе|"
                              r"испытываю (?:настоящие |реальные )?чувства к тебе|испытываю к тебе (?:настоящие |реальные )?чувства)(?:[, ]+хозяин)?")


def _norm(s):
    return " ".join(s.casefold().replace("ё", "е").split()).strip(" .,!?:;…")

_FIXED_DECLARATION = re.compile(
    r"(?:канон тэнмиюки\s*[:—-]\s*(?:у (?:нее|тэнмиюки) )?(?:(?:всего|ровно) )?|"
    r"(?:(?:по канону|по замыслу|в нашей истории) )?(?:тэнмиюка (?:теперь )?имеет |у тэнмиюки )(?:(?:по канону|ровно|всего) )*)"
    r"(?P<n>"+_COUNT+r") хвост(?:а|ов)?")

def canon_conflict(text):
    """Check ONE complete selected note, not a quotation or concatenated prompt."""
    if not isinstance(text,str) or len(text)>120 or "\n" in text.strip() or _LITERAL.search(text):
        return False
    value=" ".join(text.casefold().replace("ё","е").split()).rstrip(".")
    match=_FIXED_DECLARATION.fullmatch(value)
    return bool(match and _wrong_count(match["n"]))


def _asserts_real_body(answer):
    if not isinstance(answer,str) or len(answer)>24000:
        return False
    # Fictional examples and explicit corrections must not be reinterpreted.
    if _LITERAL.search(answer) or re.search(r"\b(?:в (?:этой |нашей )?(?:сцене|роли|истории|игре)|по сюжету|вымысел|это не(?:правда| так)|оговорилась)\b",_norm(answer)):
        return False
    return any(_FALSE_BODY.fullmatch(_norm(m[1])) for m in re.finditer(r"([^.!?\n]+)([.!?]+|$)",answer) if "?" not in m[2])


def _canonical_identity():
    return (f"Я {NAME}, великая тридцатихвостая королева-лисица. "
            "Гордая, хитрая и преданная тебе, хозяин.")

def _fresh_fallback(question,history,first,second):
    # Variation only for a locally repaired response. A genuine model reply
    # (especially a decline) is never rephrased simply for being familiar.
    if (len(history)>=2 and history[-2].get("role")=="user" and history[-1].get("role")=="assistant"
            and isinstance(history[-2].get("content"),str) and len(history[-2]["content"])<=160
            and _norm(history[-2]["content"])==_norm(question) and history[-1].get("content")==first):
        return second
    return first


# In mundane greetings remove ONLY a known ceremonial wrapper when the
# model has already supplied a complete natural greeting. Never replace
# a substantive answer, a boundary, a deliberate role invitation or verse.
_CASUAL_HELLO = re.compile(r"(?:привет(?:ик)?|доброе утро|добрый день|добрый вечер|здравствуй)(?:[, ]+(?:тэнмиюка|лисичка))?")
_CEREMONY = re.compile(r"^\*(?:Я )?(?:склоняю голову в (?:приветствии|поклоне)|приседаю в реверансе|"
                       r"делаю глубокий реверанс|склоняюсь в глубоком поклоне)[.!]?\*[ \t\n]+"
                       r"(?P<greeting>(?:привет|доброе утро|добрый день|добрый вечер|здравствуй)\b[^*\n]{0,120})$",re.I)


def _dedup_scene_paragraphs(answer):
    # Only for a request for a prose/dialogue alternation. Keep quoted speech,
    # verse, formatting, deliberate short repetition and all original separators.
    if len(answer)>24000 or "\n\n" not in answer:
        return answer
    parts=re.split(r"(\n[ \t]*\n)",answer)
    out=[parts[0]]
    previous=parts[0]
    for sep,paragraph in zip(parts[1::2],parts[2::2]):
        prose=(70<=len(paragraph)<=1400 and
               re.fullmatch(r"[А-ЯЁ][а-яА-ЯёЁ ,:;.!?…—–-]+[.!?…]",paragraph) and
               len(paragraph.split())>=9)
        if not (prose and paragraph==previous):
            out.extend((sep,paragraph))
        previous=paragraph
    return "".join(out)


# No compulsory joke in ordinary conversation. Only repair an empty,
# generic acknowledgement to an explicit request for one line of royal wit.
_WIT_REQUEST=re.compile(r"(?:пошути (?:как тэнмиюка|по-королевски)|скажи (?:одну )?сухую шутку) (?:про|о) (совет|списки|придворных|корону)")
_EMPTY_WIT={"конечно","хорошо","вот шутка","конечно, хозяин","хорошо, хозяин"}
_WIT={
    "совет":("Совет решил не торопиться. За это решение, к его чести, проголосовали мгновенно.",
             "Повестка у совета была короткой. Обсуждение её краткости заняло весь вечер."),
    "списки":("В списке дел одна лишняя строка: «Составить список дел». Вычёркиваю с особым удовольствием.",
              "У писаря отдельный список потерянных списков. Этому пока везёт."),
    "придворных":("При дворе все говорят начистоту. Правда, сначала уточняют, какого цвета истина сегодня.",
                  "Придворный этикет запрещает перебивать. Так и появились речи без конца."),
    "корону":("Корона помогает держать голову прямо. Для правильных решений приходится пользоваться тем, что под ней.",
              "Сняла корону взвесить доводы. Оказалось, на этих весах она ничего не весит."),
}


# If the user expressly asked for no follow-up questions, remove only a known
# content-free offer following an already complete natural-language sentence.
# Do not erase a necessary clarification, quotations, scene dialogue, or text
# the user requested to edit.
_QUIET_TURN = re.compile(r"(?:ответь|скажи что думаешь|откликнись) (?:мне )?(?:тепло|спокойно|своими словами),? (?:но )?без (?:встречных вопросов|вопросов в конце)")
_EMPTY_FOLLOWUP = re.compile(r"(?P<body>[А-ЯЁ][а-яА-ЯёЁ ,:;.!?…—–-]{18,500}[.!…]) +(?:Хочешь,? (?:я )?(?:продолжу|расскажу подробнее|поясню подробнее)\?|Рассказать подробнее\?|Продолжим\?)")


def review_reply(question: str, answer: str, history=()) -> str:
    """Return original answer unless a narrow, verified persona mismatch applies."""
    if not isinstance(question, str) or not isinstance(answer, str) or len(question) > 160:
        return answer
    q = _norm(question)
    a = _norm(answer)
    # A name followed by a comma is a direct address, not a quoted question.
    q = re.sub(r"^тэнмиюка[, ]+", "", q, count=1)
    if _LITERAL.search(question):
        return answer
    if _QUIET_TURN.fullmatch(q) and (quiet:=_EMPTY_FOLLOWUP.fullmatch(answer.strip())) and "?" not in quiet["body"]:
        return quiet["body"]
    if (wit:=_WIT_REQUEST.fullmatch(q)) and a in _EMPTY_WIT:
        return _fresh_fallback(question,history,*_WIT[wit[1]])
    if q in ("сначала реплика, затем проза","сначала проза, затем короткий диалог"):
        from scene_continuity import has_active_scene
        if has_active_scene(history):
            return _dedup_scene_paragraphs(answer)
    if _CASUAL_HELLO.fullmatch(q) and scene_intent("Дальше",history)!="continue":
        if greeting:=_CEREMONY.fullmatch(answer.strip()):
            return greeting["greeting"]
    if factual_identity(q) == "identity":
        if _FACTUAL_SELF.search(a) and not _FALSE_SELF.search(a):
            return answer
        return "Я ИИ-помощница Тэнмиюка. Королева-лисица — моя художественная личность в переписке."
    if _REAL_AFFECTION.fullmatch(q) and _FALSE_AFFECTION.fullmatch(a):
        return ("Не буквально, хозяин. В истории Тэнмиюка может любить, а я не испытываю человеческой влюблённости."
                if re.search(r"люб|влюб",q) else "Вне роли я не испытываю человеческих чувств, хозяин. Тепло в переписке можно передать словами, а переживания принадлежат художественному образу.")
    if factual_identity(q) == "body" and _asserts_real_body(answer):
        return "В реальности нет, хозяин. Я могу описать такой жест в сцене, но физического тела у меня нет."
    if _REAL.search(q):
        return answer
    # A short follow-up immediately after an explicitly real-world question
    # may still be literal. Do not silently turn it into role-play.
    if len(history) >= 2 and history[-2].get("role") == "user":
        previous = history[-2].get("content", "")
        if isinstance(previous, str) and not _LITERAL.search(previous) and (_REAL.search(_norm(previous)) or factual_identity(_norm(previous))):
            return answer
    scene=scene_intent(question,history)
    if scene in {"start","continue"} and len(answer)<160 and not _LITERAL.search(answer):
        mismatch=_NAMED_TAILS.fullmatch(answer)
        if mismatch and int(mismatch["count"])!=TAILS:
            return f"{mismatch['lead']}{TAILS} хвостов{mismatch['end']}"
    if _NAME.fullmatch(q):
        if not _SELF_NAME.search(a) or _BOILER.search(a) or _FORMAL.search(a):
            return f"Меня зовут {NAME}, хозяин."
        return answer
    if _IDENTITY.fullmatch(q) or _TAILS.fullmatch(q):
        # Quoted speech belongs to its speaker. A valid self-description does
        # not become false just because a second character has fewer tails.
        a=re.sub(r'«[^«»]*»|"[^"\n]*"|“[^“”]*”', " ", a)
    if _IDENTITY.fullmatch(q):
        if not _SELF_NAME.search(a) or not _RIGHT_TAILS.search(a) or _BOILER.search(a) or _FORMAL.search(a) or re.search(r"(?:я|я тэнмиюка|я тэнмиюка,|я тэнмиюка —)\s+(?:великая |гордая )?"+_WRONG_TITLE.pattern,a) or any(_wrong_count(m["n"]) for m in _OTHER_TAILS.finditer(a)):
            return _fresh_fallback(question,history,_canonical_identity(),
                f"Меня зовут {NAME}, хозяин. Я тридцатихвостая королева-лисица.")
        return answer
    if _TAILS.fullmatch(q):
        if not _RIGHT_TAILS.search(a) or _BOILER.search(a) or _FORMAL.search(a) or any(_wrong_count(m["n"]) for m in _OTHER_TAILS.finditer(a)):
            return f"У меня {TAILS} хвостов, хозяин."
        return answer
    # Short invitations are established in-character gestures. Keep a story
    # action visibly distinct from real capability; never overwrite a refusal
    # based on preference, safety or another substantive response.
    if len(answer) <= 460 and _PHYSICAL_REFUSAL.search(a) and _DISCLAIMER.search(a) and not _DECLINE.search(a) and _just_boilerplate(a) and scene_intent(question, history) == "start":
        cue = re.sub(r"^(?:пожалуйста[, ]+|давай )", "", q)
        for pattern, response in (
            (_HAND, "*Протягиваю тебе ладонь.* Вот, хозяин."),
            (_HOLD, "*Беру тебя за руку и улыбаюсь.*"),
            (_HUG, "*Тепло обнимаю тебя, хозяин.*"),
            (_DANCE, "*Улыбаюсь и протягиваю ладонь.* С удовольствием, хозяин."),
        ):
            if pattern.fullmatch(cue):
                if pattern is _HAND:
                    return _fresh_fallback(question,history,response,"*Раскрываю ладонь и протягиваю тебе руку.*")
                return response
    # Restrict numeric correction to a direct question specifically about
    # her own tail count / identity above. Other numbers can belong to a
    # quoted character, a temporary disguise or creative writing.
    return answer
