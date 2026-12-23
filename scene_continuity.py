"""Ephemeral stage notes for one chat request; no storage or external access.

Input is the same already-authorized suffix of this conversation that the
caller is sending to the model. Output uses only finite, author-written labels.
An explicit scene establishes a frame; an ambiguous switch ends it. Nothing
here is evidence about the user's life, actual location or the model's body.
"""
import re
from collections import deque
from dialogue_context import scene_intent


_MAX_PAIRS = 5
_MAX_LINE = 3000
_QUOTE = re.compile(r'''[`~«»“”„"'<>]''')
_RESET = re.compile(
    r"\b(?:стоп|погоди|подожди|хватит|вне (?:сцены|роли|игры)|выйди из (?:роли|образа)|"
    r"закончим сцену|сцена окончена|смени тему|на самом деле|физически|в реальности|"
    r"в реальной жизни|проверь|исправь|посчитай|объясни|переведи|"
    r"код|файл|проект|программу|бюджет|отчет|пароль|токен|диагноз)\b")
_START = re.compile(
    r"^(?:в (?:нашей |этой )?(?:вымышленной )?сцене|давай (?:сыграем|разыграем) сцену|"
    r"сыграем (?:новую )?сцену|начнем (?:новую )?сцену|новая сцена|сцена)(?:\b|$)\s*[:.,;—-]?\s*")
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
    "на скамейке":"на скамейке", "у камина":"у камина", "на троне":"на троне",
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
_TRANSITION = re.compile(r"^(?:(?:теперь|затем|потом|сейчас|после этого) )?")
_BANNED_CLAUSE = re.compile(r"\b(?:если|может|например|представь|допустим|пусть|будто|будем|хотелось бы|сказал|сказала|кажется|наверное|возможно|не уверен|не уверена)\b")
_ALT = re.compile(r"\b(?:или|либо)\b")
_PLACE = re.compile(r"(?:мы(?: оба)?(?: были| стояли| сидели| находимся| оказались)? |место действия[: —-]+)?("
                    +"|".join(_PLACES)+r")")
_MOVE = re.compile(r"мы (?:переходим|перешли|вышли|вошли|идем) ("+"|".join(_DESTINATIONS)+r")")
_SOLO_MOVE = re.compile(r"(?:я|ты|тэнмиюка|королева) (?:переш[её]л|перешла|вышел|вышла|вошел|вошла|ушел|ушла)\b")
_POSE = re.compile(r"(я|ты|тэнмиюка|королева) ("+"|".join(_POSES)+r")(?: ("+"|".join(_POSITIONS)+r"))?")
_CLEAR = re.compile(r"^(?:нет[, ]+)?(?:(?:мы|я|ты|королева|тэнмиюка) (?:уже |вовсе )?не\b|не там\b)")


def _line(text):
    if not isinstance(text,str) or len(text)>_MAX_LINE or _QUOTE.search(text):
        return ""
    # Remove only complete, plainly marked stage directions.
    text = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)",r"\1",text)
    return " ".join(text.casefold().replace("ё","е").split()).strip()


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
    return None


def _scan(text,role):
    # A mixed quote, hypothetical or real-world question cannot establish state.
    if not text or _RESET.search(text) or _BANNED_CLAUSE.search(text) or _ALT.search(text):
        return []
    found=[]
    for statement in re.finditer(r"([^.!?;]+)([.!?;]+|$)", text):
        if "?" in statement[2]:
            continue
        for clause in re.split(r"\s*,\s*(?:а |и )?",statement[1]):
            marker=_classify(clause,role)
            # A generated reply cannot assign a pose to the user, move both
            # characters, or establish that a proposed joint act took place.
            if marker and (role=="user" or marker[0] in ("assistant","assistant_offer")): found.append(marker)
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


def _stage(text, history):
    state={}
    events=deque(maxlen=2)
    active=False
    recent=[]

    def clear():
        state.clear(); events.clear()

    def apply(markers):
        for kind,value in markers:
            if kind=="clear": clear()
            elif kind in ("separated","place"):
                if kind=="separated" or state.get("place")!=value:
                    state.clear()
                if kind=="place": state["place"]=value
            elif kind=="together": state.update(user=value,assistant=value)
            elif kind in ("event","assistant_offer","user_offer"):
                if value not in events: events.append(value)
            else: state[kind]=value

    def user_turn(raw):
        nonlocal active
        line=_line(raw)
        intent=scene_intent(raw,recent) if line else ""
        if intent=="stop" or not line or _RESET.search(line) or _BANNED_CLAUSE.search(line) or _ALT.search(line):
            clear(); active=False; return
        start=_START.match(line)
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
        if active and (start or intent in ("start","continue") or current or _FOLLOW.fullmatch(signal) or signal in _GESTURES):
            apply(current)
        else:
            clear(); active=False

    for u,a in _pairs(history):
        user_turn(u)
        if active:
            reply=_line(a)
            refused = re.search(r"\b(?:не хочу|не буду|не согласна|остановимся|не сейчас)\b",reply)
            if not reply or _RESET.search(reply) or _ALT.search(reply) or refused:
                clear(); active=False
            else:
                apply(_scan(reply,"assistant"))
        recent.extend(({"role":"user","content":u},{"role":"assistant","content":a}))
    if text is not None:
        user_turn(text)
    return active,state,events


def has_active_scene(history):
    """For memory protection: ambiguous in-character lines are not real facts."""
    return _stage(None,history)[0]


def scene_hint(text, history=()):
    """Finite fictional anchors, or empty outside a clearly continuing scene."""
    active,state,events=_stage(text,history)
    if not active or not (state or events): return ""
    labels=[]
    if "place" in state: labels.append("Место: "+state["place"]+".")
    for actor,who in (("user","Персонаж пользователя"),("assistant","Тэнмиюка")):
        if actor in state: labels.append(who+" в сцене "+state[actor]+".")
    if events: labels.append("Уже описано: "+"; ".join(events)+".")
    return "Опоры только вымышленной сцены (не факты о мире или чувствах): "+" ".join(labels)
