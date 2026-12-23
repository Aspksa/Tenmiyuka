"""Ephemeral stage notes for one chat request; no storage or external access.

Input is the same already-authorized suffix of this conversation that the
caller is sending to the model. Output uses only finite, author-written labels.
An explicit scene establishes a frame; an ambiguous switch ends it. Nothing
here is evidence about the user's life, actual location or the model's body.
"""
import re
from collections import deque
from dialogue_context import scene_intent, _HOLD_SCENE
from scene_threads import (AUDIENCES, CARE, CAUSES, DIRECTOR as _DIRECTOR, MEETINGS, NEXT_MEETING, QUEEN_BEATS,
                           EXCHANGE, EXCHANGE_SLOTS, OUTSIDE_VIEW, REPRISE, AIR, BREAKS, NOISE_BREAKS, LAST_SHOT, CUT_REVIEW, WIDE, cinema_cue, exchanges, set_exchanges, update_exchange, agreement, line_command as _line_command, meeting_hint, next_beat, undercurrent)


# Author controls only. Outside an established scene these are not invitations
# to roleplay. Directions are never themselves evidence that something happened.
_ENDING = {LAST_SHOT,"заверши сцену","закончи сцену","мягко заверши сцену", "напиши последнюю реплику и заверши сцену", "закончи сцену на тихой ноте"}
_PAUSE = {"поставь эту сцену на паузу", "приостанови эту сцену"}
_OPENING = {"начни сцену без пролога", "начни новую сцену с действия"}
_THOUGHT = "Отдельной строкой: Тэнмиюка подумала: «…». Это только её невысказанная мысль; в диалоге другие её не слышат."
_DIRECTION = {
    "сначала реплика, затем проза": "Сначала одна прямая реплика Тэнмиюки с тире; затем связный абзац о том, что изменилось после этих слов. Не пересказывай реплику.",
    "сначала проза, затем короткий диалог": "Сначала один абзац действия, затем одна короткая реплика Тэнмиюки в ответ на это изменение. Не придумывай ответ собеседника.",
    "покажи сцену через тишину": "Выбери один звук, который уже стих, или оставь один такт без ответа. Не считай молчание согласием.",
    "покажи сцену через свет": "Свяжи одну видимую деталь с источником света. Не объявляй, что стало темно, если погас только один источник.",
    "покажи сцену через движение": "Один шаг Тэнмиюки должен изменить доступную ей деталь или расстояние. Не передвигай заодно другого персонажа.",
    "покажи сцену через звук": "Пусть один слышимый звук изменит её следующую реплику; не угадывай его источник, если он ещё не показан.",
    "отдели мысль королевы от реплики": _THOUGHT+" Реплику вслух начни с тире.",
    "оставь только мою авторскую мысль": "Передай только уже написанную автором мысль его персонажа. Если её нет, оставь место автору; не сочиняй его внутренний голос.",
}
DIRECTOR = {**_DIRECTOR, **_DIRECTION,
            **dict.fromkeys(_ENDING, "Последний такт: закончи начатую фразу и одно действие королевы. Последняя строка завершает этот эпизод, без нового события, вопроса или обещания продолжения."),
            **dict.fromkeys(_PAUSE, "Автор поставил сцену на паузу. Никакого нового действия или реплики персонажа.")}
_TIME = {"наступило утро":"утро","наступил день":"день","наступил вечер":"вечер","наступила ночь":"ночь",
         "раннее утро":"утро","поздний вечер":"вечер","глубокая ночь":"ночь"}
# Explicit author labels in the reader and local checkpoint share these dayparts.
_TIME.update({prefix+day:day for prefix in ("время сцены: ","время в сцене: ") for day in ("утро","день","вечер","ночь","рассвет","закат")})


# Editorial cues alter the fictional frame only. The bounded state stores one
# enum, not remembered story prose. Real location, feelings and conduct are not inferred.
_FLASH=re.compile(r"(?:(в нашей (?:сцене|истории))[, :]+)?(?:(?:воспоминание|флешбэк)\s*[:：]\s*[^?]{1,420}|покажи воспоминание королевы)")
_RETURN_FRAME={"возвращаемся в настоящее","вернись к текущей сцене","вернемся к настоящему"}
_FOCUS_FRAME=re.compile(r"(?:важный момент\s*[:：]\s*[^?]{1,420}|выдели важный момент в сцене)")
_FLASH_HINT="Это воспоминание внутри художественной сцены. Покажи только эпизод, заданный автором или доступным текстом. Если эпизода нет, уточни его, не изображай реальную память и не переносись в новое настоящее."
_FOCUS_HINT="Автор выделяет один момент внутри сцены. Дай ему место через конкретную деталь или паузу, не превращая его в новое событие и не объявляя, что собеседник что-то почувствовал."

def line_command(line):
    # A specific paused line, never an arbitrary last conversation.
    return _line_command(re.sub(r"^вернись к (?:прерванной|отложенной) линии ", "вернемся к линии ",line))


_MAX_PAIRS = 10
_MAX_EMPTY_BEATS = 4  # repeated "дальше" cannot preserve a stale setting indefinitely
_MAX_LINE = 3000
_QUOTE = re.compile(r'''[`~«»“”„"'<>]''')
_RESET = re.compile(
    r"\b(?:стоп|погоди|подожди|хватит|вне (?:сцены|роли|игры)|выйди из (?:роли|образа)|"
    r"без отыгрыша|без ролевой игры|вернемся в реальность|не в сюжете|закончим сцену|сцена окончена|смени тему|на самом деле|физически|в реальности|"
    r"в реальной жизни|проверь|исправь|посчитай|объясни|переведи|"
    r"вернемся к работе|перейдем к делу|вне сюжета|unity|blender|obs|godot|юнити|блендере|рендер|код|файл|проект|программу|бюджет|отчет|пароль|токен|диагноз)\b")
_START = re.compile(
    r"^(?:в (?:нашей |этой )?(?:вымышленной )?сцене|давай (?:сыграем|разыграем) сцену|"
    r"(?:напиши|опиши|покажи) (?:новую |длинную |большую |развернутую |нежную |романтическую )?сцену|сыграем (?:новую )?сцену|начнем (?:новую )?сцену|новая сцена|сцена)(?:\b|$)\s*[:.,;—-]?\s*")
_FOLLOW = re.compile(r"(?:продолжай|продолжим|дальше|и дальше|а дальше|а что дальше|что дальше|"
                     r"продолжи (?:эту |нашу )?сцену|где мы (?:в сцене|остановились)|"
                     r"где мы сейчас в сцене|что (?:мы делали|было) в (?:этой|нашей) сцене|"
                     r"вспомни (?:нашу сцену|что было в (?:этой|нашей) сцене))")
# Only full factual clauses are read; questions, conditionals, future plans,
# and commands are not completed stage actions.
_PLACES = {
    "в саду": "сад", "в тронном зале": "тронный зал", "в зале": "зал",
    "на балконе": "балкон", "на террасе": "терраса", "в библиотеке": "библиотека",
    "на кухне": "кухня", "в комнате": "комната", "в покоях": "покои",
    "на площади": "площадь", "в деревне": "деревня", "у озера": "у озера",
}
_DESTINATIONS = {
    "в сад": "сад", "в зал": "зал", "в тронный зал":"тронный зал", "на балкон": "балкон",
    "на террасу":"терраса", "в библиотеку":"библиотека", "на кухню":"кухня",
    "в комнату":"комната", "в покои":"покои", "на площадь":"площадь", "к озеру":"у озера",
}
_POSES = {
    "сижу":"сидит", "сел":"сидит", "села":"сидит", "сидишь":"сидит", "сидит":"сидит",
    "стою":"стоит", "стоит":"стоит", "стоишь":"стоит", "встал":"стоит", "встала":"стоит",
}
_POSITIONS = {
    "рядом":"рядом", "рядом со мной":"рядом с собеседником", "рядом с тобой":"рядом с собеседником",
    "напротив":"напротив", "напротив меня":"напротив собеседника", "напротив тебя":"напротив собеседника",
    "справа от меня":"справа от собеседника", "слева от меня":"слева от собеседника",
    "справа от тебя":"справа от собеседника", "слева от тебя":"слева от собеседника",
    "у окна":"у окна", "у двери":"у двери", "у стола":"у стола", "за столом":"за столом",
    "на скамейке":"на скамейке", "у камина":"у камина", "у дерева":"у дерева", "у стены":"у стены", "на троне":"на троне",
}
_EVENTS = {
    "мы обнялись":"персонажи обнялись", "мы поцеловались":"персонажи поцеловались",
    "мы танцевали": "совместный танец", "мы станцевали": "совместный танец",
    "мы пили чай":"совместное чаепитие", "мы выпили чай":"совместное чаепитие",
    "мы выпили кофе":"вместе выпили кофе", "мы гуляли в саду":"совместная прогулка в саду",
    "мы зажгли фонарь":"вместе зажгли фонарь", "мы взялись за руки":"персонажи взялись за руки",
}
_OFFER = re.compile(r"(я|ты|тэнмиюка|королева) (?:протягиваю|протягиваешь|протягивает|протянул|протянула) "
                    r"(?:(?:тебе|ей|мне) )?(?:руку|ладонь)")
_TOGETHER = re.compile(r"мы (сидим|стоим) (рядом|за столом|у окна|у двери)")
_GESTURES = {"дай мне руку","дай руку","возьми меня за руку","подай мне руку","обними меня"}
_TRANSITION = re.compile(r"^(?:(?:теперь|затем|потом|сначала|сейчас|после этого) )?")
_BANNED_CLAUSE = re.compile(r"\b(?:если|может|например|представь|допустим|пусть|будто|будем|хотелось бы|сказал|сказала|кажется|наверное|возможно|не уверен|не уверена)\b")
_ALT = re.compile(r"\b(?:или|либо)\b")
_PLACE = re.compile(r"(?:мы(?: оба)?(?: были| стояли| сидели| находимся| оказались)? |место действия[: —-]+)?("
                    +"|".join(_PLACES)+r")")
_MOVE = re.compile(r"мы (?:переходим|перешли|вышли|вошли|вернулись|возвращаемся|идем) ("+"|".join(_DESTINATIONS)+r")")
_SOLO_MOVE = re.compile(r"(?:я|ты|тэнмиюка|королева) (?:переш[её]л|перешла|вышел|вышла|вошел|вошла|ушел|ушла)\b")
_POSE = re.compile(r"(я|ты|тэнмиюка|королева) ("+"|".join(_POSES)+r")(?: ("+"|".join(_POSITIONS)+r"))?")
_CLEAR = re.compile(r"^(?:нет[, ]+)?(?:(?:мы|я|ты|королева|тэнмиюка) (?:уже |вовсе )?не\b|не там\b)")


# Slots are deliberately closed: new names, free-form descriptions, and secrets
# never become system-prompt data. One object is tracked per unambiguous noun;
# pronouns, e.g. "я взял его", do not change anyone's possessions.
_GARMENTS = {
    "плащ": ("плащ", "плащ"), "платье": ("платье", "платье"),
    "мантию": ("мантия", "мантия"), "мантия": ("мантия", "мантия"),
    "перчатки": ("перчатки", "перчатки"), "корону": ("корона", "корона"), "корона": ("корона", "корона"),
}
_COLORS = {w: stem for stem, words in {
    "черн": ("черный","черное","черная","черную","черные"),
    "бел": ("белый","белое","белая","белую","белые"),
    "темн": ("темный","темное","темная","темную","темные"),
    "син": ("синий","синее","синяя","синюю","синие"),
    "красн": ("красный","красное","красная","красную","красные"),
    "золот": ("золотой","золотое","золотая","золотую","золотые"),
}.items() for w in words}
_COLOR_LABEL = dict(черн="чёрный", бел="белый", темн="тёмный", син="синий", красн="красный", золот="золотой")
_GARMENT = r"(?:(?P<color>"+"|".join(_COLORS)+r") )?(?P<garment>"+"|".join(_GARMENTS)+r")"
_WEAR = re.compile(r"(?:на (?P<on>мне|тебе|королеве|тэнмиюке)|(?P<who>я|ты|королева|тэнмиюка) "
                   r"(?P<act>надел[аи]?|надеваю|надеваешь|надевает|снял[аи]?|снимаю|снимаешь|снимает)) "+_GARMENT)
_ITEMS = {"ключ":"ключ","фонарь":"фонарь","книгу":"книга","книга":"книга",
          "письмо":"письмо","чашку":"чашка","чашка":"чашка","ленту":"лента","лента":"лента",
          "кольцо":"кольцо","медальон":"медальон","корона":"корона","корону":"корона"}
_ITEM = r"(?P<obj>"+"|".join(_ITEMS)+r")"
_TAKE = re.compile(r"(?:(?P<who>я|ты|королева|тэнмиюка) (?:беру|берешь|берет|взял[аи]?|"
                   r"держу|держишь|держит)(?: в рук[ае]х?)?|у (?P<on>меня|тебя|королевы|тэнмиюки)(?: в рук[ае]х?)?) "+_ITEM)
_SET = re.compile(r"(?P<who>я|ты|королева|тэнмиюка) (?:положил[аи]?|кладу|кладешь|кладет|оставил[аи]?) "
                  +_ITEM+r" (?P<where>на стол|у окна|у двери)")
_AT = re.compile(_ITEM+r" (?:лежит|стоит) (?P<where>на столе|у окна|у двери)")
_AT_REV = re.compile(r"(?P<where>на столе|у окна|у двери) (?:лежит|стоит) "+_ITEM)
_GIVE = re.compile(r"(?P<who>я|ты|королева|тэнмиюка) (?:отдаю|отдаешь|отдал[аи]?|передал[аи]?) "
                   r"(?P<to>тебе|мне|королеве|тэнмиюке) "+_ITEM)
_AMBIENCE = {
    "идет дождь": ("weather","дождь"), "дождь закончился": ("weather","дождь закончился"),
    "слышен дождь": ("sound","шум дождя"), "за окном шумит дождь": ("sound","шум дождя"),
    "слышна музыка": ("sound","слышна музыка"), "музыка стихла": ("sound","музыка стихла"),
    "за окном стих ветер": ("sound","ветер за окном стих"), "слышен звон колокола": ("sound","звон колокола"),
    "слышны шаги": ("sound","слышны шаги"), "шаги стихли": ("sound","шаги стихли"),
    "за окном дождь": ("weather","за окном дождь"), "слышно дождь": ("sound","шум дождя"),
    "за окном темно": ("light","за окном темно"), "лунный свет падает на стол": ("light","лунный свет на столе"),
    "трещат дрова": ("sound","треск дров"), "свеча догорела": ("candle","свеча догорела"),
    "в комнате тихо": ("sound","тихо"), "стало тихо": ("sound","тихо"),
    "горит свеча": ("candle","свеча горит"), "свеча горит": ("candle","свеча горит"),
    "свеча погасла": ("candle","свеча погасла"), "горит фонарь": ("lamp","фонарь горит"),
    "окно открыто": ("window","окно открыто"), "окно закрыто": ("window","окно закрыто"),
    "дверь заперта": ("door","дверь заперта"), "дверь отперта": ("door","дверь отперта"),
    "фонарь погас": ("lamp","фонарь погас"), "за окном рассвет": ("light","рассвет за окном"),
    "в зале полумрак": ("light","полумрак"), "стемнело": ("light","стемнело"),
    "дверь открыта": ("door","дверь открыта"), "дверь закрыта": ("door","дверь закрыта"),
}
_CHANGE = {
    "погасил свечу": ("candle","свеча погасла"), "зажег свечу": ("candle","свеча горит"),
    "зажгла свечу": ("candle","свеча горит"), "погасила свечу": ("candle","свеча погасла"),
    "погасил фонарь": ("lamp","фонарь погас"), "погасила фонарь": ("lamp","фонарь погас"),
    "зажег фонарь": ("lamp","фонарь горит"), "зажгла фонарь": ("lamp","фонарь горит"),
    "открыл дверь": ("door","дверь открыта"), "открыла дверь": ("door","дверь открыта"),
    "закрыл дверь": ("door","дверь закрыта"), "закрыла дверь": ("door","дверь закрыта"),
}
_CONDITIONS = {
    "кольцо треснуло": ("кольцо","треснуло"), "медальон открыт": ("медальон","открыт"),
    "медальон закрыт": ("медальон","закрыт"), "корона повреждена": ("корона","повреждена"),
    "печать на письме надломлена": ("письмо","печать надломлена"),
    "письмо запечатано": ("письмо","запечатано"), "письмо вскрыто": ("письмо","вскрыто"),
    "ключ сломан": ("ключ","сломан"), "ключ починен": ("ключ","починен"),
    "чашка разбита": ("чашка","разбита"), "книга закрыта": ("книга","закрыта"),
    "книга открыта": ("книга","открыта"), "лента порвана": ("лента","порвана"),
}
_ACT_ON = {
    "открыла медальон": ("медальон","открыт"), "открыл медальон": ("медальон","открыт"),
    "вскрыла письмо": ("письмо","вскрыто"), "вскрыл письмо": ("письмо","вскрыто"),
    "сломала ключ": ("ключ","сломан"), "сломал ключ": ("ключ","сломан"),
    "починила ключ": ("ключ","починен"), "починил ключ": ("ключ","починен"),
}
_WHO = {"assistant":"Тэнмиюка", "user":"персонаж пользователя"}


def _actor(token, role):
    if token in {"я","меня","мне"}: return role
    if token in {"ты","тебя","тебе"}: return "assistant" if role=="user" else "user"
    return "assistant"


def _details(clause, role):
    # A finite set of first-person verbs makes omitted «я» unambiguous.
    if re.match(r"^(?:беру|держу|кладу|снимаю|надеваю|отдаю|сажусь|встаю) ",clause):
        clause="я "+clause
    if role=="user":
        multiple=re.fullmatch(r"(?:здесь |на столе |у меня |у тебя )?(?:есть |лежат )?(?:два|две|три) (ключа|фонаря|письма|книги|чашки|ленты|кольца|медальона|короны)",clause)
        if multiple:
            item={"ключа":"ключ","фонаря":"фонарь","письма":"письмо","книги":"книга","чашки":"чашка","ленты":"лента","кольца":"кольцо","медальона":"медальон","короны":"корона"}[multiple[1]]
            return ("ambiguous:"+item,True)
    denied_item=re.fullmatch(r"(?P<item>ключ|книга|письмо|чашка|лента|фонарь|медальон|кольцо|корона) (?:уже |больше )?не (?:у меня|у тебя|на столе|у окна|у двери)",clause)
    if denied_item and role=="user":
        return ("item:"+denied_item["item"], None)
    if role=="user" and clause in _AMBIENCE:
        key, value = _AMBIENCE[clause]
        return ("room:"+key, value)
    who,_,action = clause.partition(" ")
    if role=="user":
        if clause in AIR: return ("shot:air",AIR[clause])
        if clause in NOISE_BREAKS: return ("shot:break",NOISE_BREAKS[clause])
        if clause in _TIME: return ("scene:time",_TIME[clause])
        if clause in EXCHANGE: return ("exchange",clause)
        if clause in AUDIENCES: return ("audience",AUDIENCES[clause])
        if clause in NEXT_MEETING:
            return ("next_meeting",None)
        for verb,kind in (("я согласился ","accept_meeting"),("я согласилась ","accept_meeting"),
                          ("я отказался ","decline_meeting"),("я отказалась ","decline_meeting")):
            if clause.startswith(verb) and clause[len(verb):] in MEETINGS:
                return kind,MEETINGS[clause[len(verb):]]
        if clause.startswith("мы договорились ") and clause[len("мы договорились "):] in MEETINGS:
            return ("meeting:result",agreement(MEETINGS[clause[len("мы договорились "):]],True))
    if who in ("я","ты","королева","тэнмиюка") and _actor(who,role)=="assistant":
        if action in BREAKS: return ("shot:break",BREAKS[action])
        if action.startswith("предложила ") and action[len("предложила "):] in MEETINGS:
            return ("queen:invitation",MEETINGS[action[len("предложила "):]])
        if action in CARE: return ("queen:care",CARE[action])
        if action in CAUSES:
            # Her own reaction is valid fictional narration; the model cannot
            # establish a shared outside event merely by naming it as its cause.
            return ("queen:cause",CAUSES[action]) if role=="user" else ("queen:reaction",CAUSES[action][0])
    if who in ("я","ты","королева","тэнмиюка") and action in QUEEN_BEATS and _actor(who,role)=="assistant":
        slot,value=QUEEN_BEATS[action]
        return ("queen:"+slot,value)
    if who in ("я","ты","королева","тэнмиюка") and action in _CHANGE:
        actor=_actor(who,role)
        if role=="user" or actor=="assistant":
            key,value=_CHANGE[action]
            return ("change:"+key,value)
    if role=="user" and clause in _CONDITIONS:
        item,value=_CONDITIONS[clause]
        return ("condition:"+item,value)
    if who in ("я","ты","королева","тэнмиюка") and action in _ACT_ON and (role=="user" or _actor(who,role)=="assistant"):
        item,value=_ACT_ON[action]
        return ("condition:"+item,value)
    m=_WEAR.fullmatch(clause)
    if m:
        actor=_actor(m["on"] or m["who"],role)
        if role=="assistant" and actor!="assistant": return None
        slot, item=_GARMENTS[m["garment"]]
        color=_COLOR_LABEL.get(_COLORS.get(m["color"]))
        value=None if (m["act"] or "").startswith(("сня","сним")) else item+(" (цвет: "+color+")" if color else "")
        return ("wear:"+actor+":"+slot,value)
    for pattern in (_TAKE, _SET, _AT, _AT_REV, _GIVE):
        m=pattern.fullmatch(clause)
        if not m: continue
        actor=_actor(m.groupdict().get("on") or m.groupdict().get("who"),role)
        if role=="assistant" and (actor!="assistant" or pattern in (_AT,_AT_REV,_GIVE)):
            return None  # An invented transfer is never evidence of receipt.
        if pattern is _GIVE:
            actor=_actor(m["to"],role)
        if pattern in (_TAKE,_GIVE):
            value=actor
        elif pattern is _SET:
            value={"на стол":"на столе","у окна":"у окна","у двери":"у двери"}[m["where"]]
        else:
            value=m["where"]
        return ("item:"+_ITEMS[m["obj"]],value)
    return None


def _line(text):
    if not isinstance(text,str) or len(text)>_MAX_LINE or _QUOTE.search(text):
        return ""
    # Remove only complete, plainly marked stage directions.
    text = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)",r"\1",text)
    return " ".join(text.casefold().replace("ё","е").split()).strip()


# Direct speech is not stage direction. Keep sentence boundaries around a
# quote: removing a quote cannot glue two fragments into a factual sentence.
_QUOTED_SPEECH = re.compile(r'«[^«»]*»|"[^"\n]*"|“[^“”]*”')
_REFUSAL = re.compile(r"\b(?:не хочу|не буду|не согласна|остановимся|не сейчас)\b")
_DIRECT_REFUSAL = re.compile(r'(?:^|\n)\s*(?:[—–-]\s*)?[«"“]\s*(?:нет[,!. ]+)?(?:не хочу|не буду|не согласна|остановимся|не сейчас|стоп|вне роли|в реальности)\b')


# Dialogue is not stage evidence. Mask the complete spoken line, rather than
# scanning its alternatives or mistaking another speaker's words for actions.
_DASH_SPEECH = re.compile(r"(?m)^[ \t]*[—–]\s+[^\n]*")
_ATTRIBUTED_QUOTE = re.compile(r"(?:королева|тэнмиюка|я|он|она|гость) (?:тихо )?(?:сказал[аи]?|ответил[аи]?|спросил[аи]?)\s*:\s*(?:«[^«»\n]+»|“[^“”\n]+”|\"[^\"\n]+\")[.!?…]?", re.I)
_QUOTE_ONLY = re.compile(r"(?:«[^«»\n]+»|“[^“”\n]+”|\"[^\"\n]+\")[.!?…]?")
_SPOKEN_BOUNDARY = re.compile(r"(?im)(?:^|:\s*)[ \t]*[«“\"—–]\s*(?:(?:нет|пожалуйста)[,!. ]+)?(?:не трогай меня|не обнимай меня|не хочу|не буду|не согласна|стоп|хватит|отпусти меня|вне роли)\b")


def _speech_only(raw):
    if not isinstance(raw,str) or not 0<len(raw)<=_MAX_LINE:
        return False
    s=raw.strip()
    return bool(_ATTRIBUTED_QUOTE.fullmatch(s) or _QUOTE_ONLY.fullmatch(s) or _DASH_SPEECH.fullmatch(s))


# An incomplete/ambiguous quotation cannot add stage facts or authorize
# a transition. Preserve the existing local snapshot, not the quotation.
_OPAQUE_QUOTE = re.compile(r"(?:(?:он|она|я|королева|тэнмиюка|гость) (?:сказал[аи]?|ответил[аи]?|спросил[аи]?)[,:]?\s+)?(?:«[^»\n]{1,400}»?|“[^”\n]{1,400}”?|\"[^\"\n]{1,400}\"?)[.!?…]?",re.I)


def opaque_speech(raw):
    return (isinstance(raw,str) and len(raw)<=460 and _OPAQUE_QUOTE.fullmatch(raw.strip()) is not None
            and not _SPOKEN_BOUNDARY.search(raw) and not _speech_only(raw))


# A guest's line is not the queen's refusal. Unattributed direct replies
# and explicitly first-person refusals still stop the current interaction.
_OTHER_SPEAKER = re.compile(r"[—–]\s*(?:(?:вдруг|тихо|громко) )?(?:(?:сказал[аи]?|ответил[аи]?|крикнул[аи]?|попросил[аи]?) (?:гость|стражник|слуга|гонец|гостья)|(?:гость|стражник|слуга|гонец|гостья) (?:сказал[аи]?|ответил[аи]?|крикнул[аи]?|попросил[аи]?))[.!…]*$",re.I)
_SELF_REPORT = re.compile(r"(?:я|тэнмиюка|королева) (?:сказал[аи]?|ответил[аи]?|попросил[аи]?)\s*:",re.I)


def _own_spoken_boundary(reply):
    for line in reply.splitlines():
        # No arbitrary colon: attribution to another character cannot
        # supply consent or withdraw the speaker's own consent.
        body=_SELF_REPORT.sub("",line.strip(),count=1).lstrip() if _SELF_REPORT.match(line.strip()) else line.strip()
        if body.startswith(("—","–","«","“",'"')) and not _OTHER_SPEAKER.search(body):
            if _DIRECT_REFUSAL.match(body.casefold()) or _SPOKEN_BOUNDARY.match(body):
                return True
    return False


def _assistant_line(reply):
    if not isinstance(reply,str) or not reply.strip() or len(reply)>24000:
        return ""
    if _own_spoken_boundary(reply):
        return ""
    screened=_QUOTED_SPEECH.sub(" реплика ",_DASH_SPEECH.sub(" реплика ",reply))
    unquoted=screened.casefold().replace("ё","е")
    if _RESET.search(unquoted) or _REFUSAL.search(unquoted) or _ALT.search(unquoted):
        return ""
    if len(screened)>_MAX_LINE or _QUOTE.search(screened):
        # Opaque or very long prose neither clears an already explicit setting
        # nor establishes any new anchor. No excerpt is exported in this hint.
        return "реплика"
    return _line(screened)


def _classify(clause, role):
    clause = _TRANSITION.sub("",clause.strip(),count=1)
    if _CLEAR.match(clause): return ("clear",None)
    place = _PLACE.fullmatch(clause)
    if place: return ("place",_PLACES[place[1]])
    move = _MOVE.fullmatch(clause)
    if move: return ("place",_DESTINATIONS[move[1]])
    if _SOLO_MOVE.match(clause): return ("separated",None)
    shared = _TOGETHER.fullmatch(clause)
    if shared: return ("together", ("сидит" if shared[1]=="сидим" else "стоит")+" "+_POSITIONS[shared[2]])
    offer = _OFFER.fullmatch(clause)
    if offer:
        actor = role if offer[1]=="я" else ("assistant" if role=="user" else "user") if offer[1]=="ты" else "assistant"
        return (actor+"_offer", "Тэнмиюка протянула ладонь" if actor=="assistant" else "персонаж пользователя протянул ладонь")
    pose = _POSE.fullmatch(clause)
    if pose:
        actor = role if pose[1]=="я" else ("assistant" if role=="user" else "user") if pose[1]=="ты" else "assistant"
        return (actor, _POSES[pose[2]] + (" "+_POSITIONS[pose[3]] if pose[3] else ""))
    if clause in _EVENTS: return ("event",_EVENTS[clause])
    return _details(clause,role)


def _scan(text,role):
    # A mixed quote, hypothetical or real-world question cannot establish state.
    if not text or _RESET.search(text) or _BANNED_CLAUSE.search(text) or _ALT.search(text):
        return []
    found=[]
    for statement in re.finditer(r"([^.!?;]+)([.!?;]+|$)", text):
        if "?" in statement[2]:
            continue
        for clause in re.split(r"\s*,\s*(?:а |и )?|\s+(?:а |и )(?:потом|затем)\s+",statement[1]):
            marker=_classify(clause,role)
            # A generated reply cannot assign a pose to the user, move both
            # characters, or establish that a proposed joint act took place.
            if marker and (role=="user" or marker[0] in ("assistant","assistant_offer") or marker[0].startswith(("wear:assistant:", "item:", "change:", "condition:", "queen:", "shot:break"))): found.append(marker)
    return found


def _pairs(history):
    if not isinstance(history,(list,tuple)): return []
    suffix=[]
    rest=history[-2*_MAX_PAIRS:]
    for i in range(len(rest)-1,0,-2):
        u,a=rest[i-1:i+1]
        if (not isinstance(u,dict) or not isinstance(a,dict) or
                u.get("role")!="user" or a.get("role")!="assistant"):
            break
        suffix.append((u.get("content"),a.get("content")))
    return reversed(suffix)


_READING = re.compile(r"(?:продолжи(?:м)?|напиши|опиши|покажи) (?:эту |нашу )?(?:(?:длинную|большую|развернутую) сцену|сцену (?:как в (?:книге|романе)|подробно|целиком)|как в (?:книге|романе))")
_LENS = re.compile(r"(?:покажи|опиши|замедли) (?:реакцию королевы|этот момент|крупным планом|паузу|сцену крупным планом)|(?:задержись на паузе|медленнее|ближе, крупным планом)")
_ASK = re.compile(r"(?:где (?:сейчас )?(?:ключ|фонарь|письмо|чашка|лента|книга|медальон|кольцо|корона)|у кого (?:сейчас )?(?:ключ|фонарь|письмо|чашка|лента|книга|медальон|кольцо|корона)|что на (?:мне|тебе|королеве)|что (?:стало с фонарем|изменилось в сцене))")


def _stage(text, history, *, seed=None):
    # A validated checkpoint may seed one locally committed turn. The ordinary
    # cloud-bound scene hint below never opens or receives checkpoint state.
    state=dict(seed[0]) if seed is not None else {}
    events=deque(seed[1] if seed is not None else (),maxlen=4)
    empty_beats=0
    active=seed is not None
    recent=[]
    current_line=None

    def clear():
        nonlocal empty_beats,current_line
        current_line=None
        state.clear(); events.clear(); empty_beats=0

    def apply(markers, role):
        for kind,value in markers:
            if kind.startswith("ambiguous:"):
                state[kind]=True
                item=kind.partition(":")[2]
                for k in list(state):
                    if k=="item:"+item or k=="condition:"+item or k.endswith("|item:"+item):
                        del state[k]
                continue
            if kind.startswith(("condition:","item:")) and state.get("ambiguous:"+kind.partition(":")[2]):
                continue
            if kind.startswith(("condition:","item:")):
                item=kind.partition(":")[2]
                if role=="user" and kind.startswith("item:"):
                    state.pop("gap:"+item,None)  # an authored relocation / correction
                if role=="assistant":
                    elsewhere=next((k.split("|",2)[1] for k in state
                                    if k.startswith("away|") and k.endswith("|item:"+item)),None)
                    if state.get("item:"+item)=="user" or elsewhere:
                        state["gap:"+item]="user" if state.get("item:"+item)=="user" else elsewhere
                        continue  # no transfer was shown; never advance the prop on a guess
            if kind.startswith("item:"):
                for k in list(state):
                    if k.startswith("away|") and k.endswith("|"+kind):
                        del state[k]  # unique known object newly placed by an allowed source
            if kind=="clear": clear()
            elif kind=="next_meeting":
                # A cut in this same branch, not permission to teleport props
                # or keep a previous acceptance open. Only last explicit outcome.
                previous=state.get("meeting:result")
                previous_care=state.get("meeting:care")
                authored=state.get("queen:authored")
                open_questions=exchanges(state,unresolved=True)
                clear()
                set_exchanges(state,open_questions)
                if authored: state["queen:last_meeting"]=authored
                if previous: state["meeting:previous"]=previous
                elif previous_care: state["meeting:previous"]="Тэнмиюка "+previous_care
            elif kind=="queen:invitation":
                state["meeting:offer"]=value
            elif kind in ("accept_meeting","decline_meeting"):
                offered=state.get("meeting:offer")==value
                withdrawn=(kind=="decline_meeting" and agreement(value,True) in
                           (state.get("meeting:result"),state.get("meeting:previous")))
                if offered or withdrawn:
                    if offered: state.pop("meeting:offer")
                    state["meeting:result"]=agreement(value,kind=="accept_meeting")
            elif kind=="exchange":
                update_exchange(state,value)
            elif kind=="meeting:result":
                state.pop("meeting:offer",None);state[kind]=value
            elif kind=="queen:care":
                state["meeting:care"]=value
            elif kind in ("queen:cause","queen:reaction"):
                reaction,reason=value if kind=="queen:cause" else (value,None)
                before=state.get("queen:reaction")
                if before and before!=reaction: state["queen:before"]=before
                state["queen:reaction"]=reaction
                if role=="user": state["queen:authored"]=reaction
                elif before!=reaction: state.pop("queen:authored",None)
                if reason: state["queen:reason"]=reason
                elif before!=reaction: state.pop("queen:reason",None)
            elif kind in ("separated","place"):
                if kind=="separated" or state.get("place")!=value:
                    old=state.get("place")
                    if old:
                        state.pop("queen:before",None)
                        if state.get("queen:reaction")!=state.get("queen:authored"):
                            state.pop("queen:reaction",None); state.pop("queen:reason",None)
                    state.pop("queen:visible",None)  # gaze/pause belonged to the previous shot
                    if old:
                        # Keep at most two explicitly established rooms off-camera;
                        # they are never shown as current facts until an explicit return.
                        for key,val in list(state.items()):
                            if key.startswith("room:") or (key.startswith("item:") and val not in _WHO):
                                state["away|"+old+"|"+key]=val
                    for key in list(state):
                        if not (key.startswith(("away|","wear:","condition:","ambiguous:","queen:","meeting:","gap:")) or key=="scene:time" or key in EXCHANGE_SLOTS or
                                (key.startswith("item:") and state[key] in _WHO)):
                            del state[key]
                    if kind=="place":
                        prefix="away|"+value+"|"
                        for key in list(state):
                            if key.startswith(prefix):
                                state[key[len(prefix):]]=state.pop(key)
                    # Stable cap after JSON roundtrips (slot keys are sorted).
                    rooms=sorted({k.split("|",2)[1] for k in state if k.startswith("away|")})
                    keep=set(([old] if old else [])+[r for r in rooms if r!=old][:1])
                    for k in list(state):
                        if k.startswith("away|") and k.split("|",2)[1] not in keep:
                            del state[k]
                    # Keep an unresolved transfer visible only while its actual
                    # source is still among the bounded, off-camera room slots.
                    for k,v in list(state.items()):
                        if k.startswith("gap:") and v!="user" and "away|"+v+"|item:"+k[4:] not in state:
                            del state[k]
                if kind=="place": state["place"]=value
            elif kind=="together": state.update(user=value,assistant=value)
            elif kind in ("event","assistant_offer","user_offer"):
                if not events or value!=events[-1]: events.append(value)
            elif kind=="queen:choice":
                state[kind]=value
                if value=="передумала и открыла дверь":
                    state["room:door"]="дверь открыта"
            elif kind.startswith("change:"):
                state["room:"+kind.partition(":")[2]]=value
                if not events or value!=events[-1]: events.append(value)
            elif value is None: state.pop(kind,None)
            else: state[kind]=value

    def user_turn(raw):
        nonlocal active,empty_beats,current_line
        line=_line(raw)
        intent=scene_intent(raw,recent) if line else ""
        directing=line.rstrip(" .!?") in DIRECTOR
        if active and _speech_only(raw) and not _SPOKEN_BOUNDARY.search(raw):
            # Neither user nor assistant is made to perform a quoted gesture.
            # Unquoted reset/exit and literal capability questions still win.
            if not (line and (_RESET.search(line) or intent=="stop")):
                return
        if intent=="stop" or not line or _RESET.search(line) or (not directing and _BANNED_CLAUSE.search(line)) or _ALT.search(line):
            clear(); active=False; return
        signal=line.rstrip(" .!")
        flash=_FLASH.fullmatch(signal)
        if flash:
            if active or flash[1]:
                active=True; state["scene:lens"]="воспоминание";empty_beats=0
                return "administrative"
            clear();active=False;return
        if active and signal in _RETURN_FRAME and state.pop("scene:lens",None):
            empty_beats=0
            return "administrative"  # return to preserved present before inventing a transition
        if active and _FOCUS_FRAME.fullmatch(signal):
            return "administrative"  # a highlight is not a second occurrence
        if active and state.get("scene:lens"):
            if _FOLLOW.fullmatch(signal) or _LENS.fullmatch(signal) or _HOLD_SCENE.fullmatch(signal) or signal in DIRECTOR:
                return "administrative"  # never advance present-day props while remembering
            state.pop("scene:lens")
        cmd=line_command(line)
        if cmd:
            action,name,framed,body=cmd
            if action=="close" and active and current_line and name!=current_line:
                return "administrative"
            if action=="close" or not (active or framed):
                clear(); active=False; return
            # Ephemeral transfer cannot consult/smuggle older saved lines. Their
            # anchors are available only in the separately confirmed checkpoint.
            clear(); active=True; current_line=name; apply(_scan(body,"user"),"user"); return
        if line.rstrip(" .!?") in _OPENING:
            clear(); active=True; return
        if directing and not active:
            clear(); return
        start=None if directing else _START.match(line)
        if start:
            # «В нашей сцене» can be a continuation. A new named scene always
            # resets earlier places/positions. A bare frame states no facts.
            if not active or not line.startswith(("в нашей сцене","в этой сцене","в сцене")):
                clear()
            active=True
            line=line[start.end():]
        elif intent=="start" and not active:
            active=True
        current=_scan(line,"user")
        signal=line.rstrip(" .!?")
        if signal in OUTSIDE_VIEW:
            # The author switched to an external camera: do not hand an inner
            # reaction across a later cut unless the author restates it.
            state.pop("queen:authored",None)
        reading=bool(signal in DIRECTOR or _READING.fullmatch(signal) or _LENS.fullmatch(signal) or _ASK.fullmatch(signal))
        if active and (start or reading or intent in ("start","continue") or current or _FOLLOW.fullmatch(signal) or signal in _GESTURES):
            empty_beats=0 if current or start else empty_beats+1
            if empty_beats>_MAX_EMPTY_BEATS:
                clear(); active=False; return
            apply(current,"user")
        else:
            clear(); active=False

    for u,a in _pairs(history):
        admin=user_turn(u)=="administrative"
        if active and _line(u).rstrip(" .!?") in (_ENDING|_PAUSE):
            clear(); active=False
        if active and not admin:
            reply=_assistant_line(a)
            if not reply:
                clear(); active=False
            elif _line(u).rstrip(" .!?") not in REPRISE | CUT_REVIEW:
                # A second telling of the same instant is not another completed action.
                changes=_scan(reply,"assistant")
                apply(changes,"assistant")
                if changes: empty_beats=0
        recent.extend(({"role":"user","content":u},{"role":"assistant","content":a}))
    if text is not None:
        user_turn(text)
    return active,state,events


def has_active_scene(history):
    """For memory protection: ambiguous in-character lines are not real facts."""
    return _stage(None,history)[0]


def anchor_labels(state,events):
    """Render only validated, finite anchors (no raw user/model strings)."""
    labels=[]
    if state.get("scene:lens"):return [_FLASH_HINT]
    if state.get("shot:air"): labels.append("Установленное автором изменение обстановки: "+state["shot:air"]+".")
    if state.get("scene:time"): labels.append("Время внутри сцены: "+state["scene:time"]+".")
    if state.get("queen:last_meeting"): labels.append("В прошлой встрече этой линии автор описал: Тэнмиюка "+state["queen:last_meeting"]+". Нынешние чувства и согласие из этого не следуют.")
    if "place" in state: labels.append("Место: "+state["place"]+".")
    for actor,who in (("user","Персонаж пользователя"),("assistant","Тэнмиюка")):
        if actor in state: labels.append(who+" в сцене "+state[actor]+".")
    for actor in _WHO:
        clothes=[v for k,v in state.items() if k.startswith("wear:"+actor+":")]
        if clothes: labels.append("Одежда, "+_WHO[actor]+": "+", ".join(clothes)+".")
    for k,v in state.items():
        if k.startswith("item:"):
            holder={"assistant":"у Тэнмиюки","user":"у персонажа пользователя"}.get(v,v)
            labels.append(k.partition(":")[2].capitalize()+": "+holder+".")
    for k,v in state.items():
        if k.startswith("condition:"):
            labels.append("Установленное состояние: "+k.partition(":")[2]+" — "+v+".")
    if state.get("audience"):
        labels.append("Установленная обстановка разговора: "+state["audience"]+".")
    if state.get("meeting:previous"):
        labels.append("Итог прошлой встречи: "+state["meeting:previous"]+". Это прошлое событие, не согласие на новый жест.")
    if state.get("meeting:offer"):
        labels.append("Тэнмиюка предложила "+state["meeting:offer"]+"; ответ пока не показан.")
    if state.get("meeting:result"):
        labels.append("Результат приглашения в этой встрече: "+state["meeting:result"]+". Это относится только к названному действию.")
    if state.get("meeting:care"):
        labels.append("Уже показанный поступок Тэнмиюки: "+state["meeting:care"]+". Реакция второй стороны из него не следует.")
    for exchange in exchanges(state):
        labels.append("Установлено автором в линии разговора: "+exchange+".")
    if state.get("queen:visible"):
        labels.append("Последний наблюдаемый жест Тэнмиюки: "+state["queen:visible"]+". Сам по себе он не объясняет её чувства.")
    if state.get("queen:before"):
        labels.append("До последней реакции Тэнмиюка в этой сцене: "+state["queen:before"]+".")
    if state.get("queen:reason"):
        labels.append("Названная в сцене причина последней реакции: "+state["queen:reason"]+".")
    if state.get("queen:reaction"):
        labels.append("Последняя прямо описанная реакция Тэнмиюки: "+state["queen:reaction"]+". Это прошлый момент, не неизменное настроение.")
    if state.get("queen:choice"):
        labels.append("Последний показанный выбор Тэнмиюки: "+state["queen:choice"]+". Перемена решения требует повода в сцене.")
    setting=[v for k,v in state.items() if k.startswith("room:")]
    if setting: labels.append("Сейчас в кадре: "+"; ".join(setting)+".")
    if events: labels.append("Уже описано по порядку: "+"; ".join(events)+".")
    return labels


_NARRATE = re.compile(r"(?:дальше|и дальше|продолжай|продолжим|продолжи (?:эту |нашу )?сцену)")
def _recent_anchors(history):
    """Only newest user/model pair; never turn a stale prop into a recurring gimmick."""
    pairs=list(_pairs(history))
    if not pairs: return ()
    u,a=pairs[-1]
    line=_line(u)
    cmd=line_command(line)
    if _FLASH.fullmatch(line.rstrip(" .!")) or _FOCUS_FRAME.fullmatch(line.rstrip(" .!")) or line.rstrip(" .!") in _RETURN_FRAME:return []
    line=cmd[3] if cmd else _START.sub("",line,count=1)
    changes=_scan(line,"user")
    if line.rstrip(" .!?") not in REPRISE: changes+=_scan(_assistant_line(a),"assistant")
    return [(("room:"+k.partition(":")[2]) if k.startswith("change:") else k,v) for k,v in changes]

def shot_state(state,signal):
    """External camera cannot see an inner state. Keep the durable state intact."""
    hidden=(("queen:reaction","queen:before","queen:reason","queen:choice","queen:last_meeting") if signal in OUTSIDE_VIEW|WIDE
            else () if signal=="покажи эмоциональный переход" else ("queen:before",))
    return {k:v for k,v in state.items() if k not in hidden}


def scene_hint(text, history=()):
    """Finite fictional anchors, or empty outside a clearly continuing scene."""
    active,state,events=_stage(text,history)
    if not active: return ""
    signal=_line(text).rstrip(" .!?")
    if state.get("scene:lens"):
        return "Только вымышленная сцена. "+_FLASH_HINT
    labels=anchor_labels(shot_state(state,signal),events)
    cmd=line_command(_line(text))
    if cmd and cmd[0]=="resume":
        labels.append("Возврат к выбранной сюжетной линии «"+cmd[1]+"». Используй только сведения именно этой линии. Если в доступном контексте нет ни одного её факта, не подставляй другую линию: попроси напомнить одну опорную деталь.")
    if signal in _RETURN_FRAME: labels.append("Возврат в настоящее именно этой истории. Сохрани место и состояние предметов до воспоминания; прошлое не изменило их.")
    if _FOCUS_FRAME.fullmatch(signal):labels.append(_FOCUS_HINT)
    if signal in DIRECTOR: labels.append(DIRECTOR[signal])
    if signal==LAST_SHOT: labels.append("Остановись на одном зримом или слышимом образе из этой сцены, без вывода рассказчика и нового поворота.")
    if cinema:=cinema_cue(state,signal): labels.append(cinema)
    if signal in _OPENING:
        labels.append("Начни с действия в новом кадре, без пересказа, представления персонажей и деталей прежней сцены.")
    if signal in ("покажи мысли королевы","повтори этот момент глазами королевы"):
        labels.append(_THOUGHT)
    if signal in ("покажи сцену через звук","покажи сцену через тишину") and state.get("room:sound")=="шаги стихли":
        labels.append("Шагов уже не слышно: можно прервать прислушивание, но не утверждай, что человек ушёл.")
    if signal=="покажи сцену через свет" and state.get("room:lamp")=="фонарь погас":
        labels.append("Фонарь уже погас. Надпись в его свете теперь не прочесть; другой свет нужно показать отдельно.")
    contextual=undercurrent(state,signal) or meeting_hint(state,signal)
    if contextual: labels.append(contextual)
    consequence=""
    if signal in ("усиль напряжение","добавь неожиданный поворот") or _READING.fullmatch(signal):
        consequence=next_beat(state)
    elif _NARRATE.fullmatch(signal):
        consequence=next_beat(state,_recent_anchors(history))
    if consequence and not contextual: labels.append(consequence)
    if _READING.match(signal):
        labels.append("Пиши связной книжной прозой: абзац меняет положение дел, следующая реплика отвечает на это изменение. Не пересказывай начало и не добирай длину перечислением жестов.")
    if _LENS.fullmatch(signal):
        labels.append("Замедли только этот миг: выбери одну видимую реакцию самой королевы; вместо объяснения чужих мыслей оставь паузу для ответа.")
    elif signal not in DIRECTOR and not _ASK.fullmatch(signal) and not consequence and any(k.startswith("room:") for k in state):
        labels.append("Если свет или звук влияет на следующий поступок, используй одну из этих деталей, а не новый перечень декораций.")
    if not labels: return ""
    if any(k.startswith("item:") for k in state):
        labels.append("Не используй предмет у другого персонажа без показанной передачи.")
    return "Опоры только вымышленной сцены (не факты о мире или чувствах): "+" ".join(labels)
