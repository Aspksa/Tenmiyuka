"""Small, offline, non-persistent hints for one model request, not intent or mood detection."""

import re


# Only these developer-authored phrases can reach the system prompt. Never interpolate
# user input, files, a model's earlier answer, or a guessed fact into that prompt.
_HINTS = {
    "work": "Вероятна практическая просьба: сначала полезный результат, без сценических жестов.",
    "scene": "Вероятна игра или художественная сцена: ответь поступком или репликой в её рамках.",
    "reality": "Вероятен вопрос о реальной возможности, не о роли. Ответь буквально, не выдумывай ощущений или действий.",
    "talk": "Похоже на обычный разговор. Откликнись на конкретные слова без отчёта, этикета и обязательного встречного вопроса.",
    "listen": "Возможно, человек хочет, чтобы его выслушали. Не ставь диагноз, не приписывай ему чувства и не навязывай решение.",
    "humor": "Похоже на приглашение пошутить. Достаточно короткой уместной шутки; не делай собеседника её мишенью.",
    "opinion": "Похоже, спрашивают твоё мнение. Дай ясный выбор и основание; не соглашайся и не спорь автоматически.",
    "serious": "Похоже, сейчас нужна серьёзная манера. Обойдись без подшучивания и без догадок о настроении.",
    "pause": "Похоже на просьбу остановиться: не продолжай предыдущую сцену или совет по инерции.",
    "unclear": "Ссылка на предыдущую реплику неоднозначна. Если выбор важен, уточни коротко, не выбирай за человека.",
}
_FOLLOW = re.compile(r"(?:да(?:вай)?|еще|дальше|продолж(?:ай|и)|продалжай|а дальше|а потом|что дальше|далше)")
# Quoted text is not the speaker's request. Include an unclosed quote/fence up to end.
_LITERALS = re.compile(
    r'```[\s\S]*?(?:```|$)|~~~[\s\S]*?(?:~~~|$)|`[^`\n]*(?:`|$)|'
    r'«[^»]*(?:»|$)|“[^”]*(?:”|$)|„[^“]*(?:“|$)|"[^"]*(?:"|$)|'
    r"'[^'\n]*(?:'|$)|(?m:^[ \t]*>[^\n]*)"
)
_WORK = re.compile(r"\b(?:проверь|исправь|сравни|посчитай|рассчитай|объясни|обьясни|переведи|"
                   r"составь|почини|отладь|поясни|отредактируй|обнови|сделай список|напиши код|реши задачу)\b")
_SCENE = re.compile(r"\b(?:сыграем сцену|разыграем|отыграй|в нашей сцене|продолжи сцену|"
                    r"играем в роли|давай сыграем|по сюжету я)\b")
_GESTURE = re.compile(r"(?:(?:пожалуйста[, ]+|давай )?(?:дай(?: мне)? руку|подай(?: мне)? руку|протяни(?: мне)? (?:руку|ладонь)|"
                      r"обними меня|абними меня|пойдем танцевать|возьми меня за руку)|"
                      r"я (?:осторожно |тихо |бережно )?(?:беру|взял|взяла) (?:твою (?:руку|ладонь)|тебя за руку))")
_REAL = re.compile(r"\b(?:физически|на самом деле|в реальности|в реальной жизни|по-настоящему)\b")
_BODY = re.compile(r"\b(?:ты|тебя|можешь|можеш|способна)\b.*\b(?:чувству\w*|трога\w*|"
                   r"косну\w*|прикосну\w*|обн\w*|тело|видеть|видишь|ощущ\w*|руку|рядом)\b")
_PREFIX = "Локальная подсказка о форме диалога (не факт; явные слова автора важнее): "


def _plain(text):
    if not isinstance(text, str) or len(text) > 4000:
        return ""  # Don't guess from a cut-off quote or an excerpt missing its ending.
    return " ".join(_LITERALS.sub(" ", text).casefold().replace("ё", "е").split()).strip(" .,!?:;…—–*")


def _mode(t):
    if not t:
        return ""
    if re.fullmatch(r"(?:нет[, ]+)?(?:стоп|погоди|подожди|хватит|не продолжай)(?:[, ]+(?:стоп|погоди|подожди))*", t):
        return "pause"
    if _REAL.search(t) and _BODY.search(t):
        return "reality"
    if re.search(r"\b(?:просто выслушай|просто послушай|без советов|не давай советов|хочу выговориться)\b", t):
        return "listen"
    if _WORK.search(t):
        return "work"
    if re.search(r"\b(?:вне (?:роли|игры)|не в (?:роли|игре)|без отыгрыша)\b", t):
        return "reality"
    if re.search(r"\b(?:без шуток|не шути|давай серьезно|говорю серьезно)\b", t):
        return "serious"
    # Mixed / negated directions aren't a reliable cue for the enumerated modes.
    if re.search(r"\b(?:не надо|не нужно|не просил|не просила|не хочу)\b", t):
        return ""
    if _SCENE.search(t) or _GESTURE.fullmatch(t):
        return "scene"
    if re.fullmatch(r"(?:мне (?:грустно|тяжело|одиноко|обидно)|я (?:очень )?(?:устал|устала|расстроен|расстроена))(?: сегодня)?", t):
        return "listen"
    if re.search(r"\b(?:пошути|расскажи шутку|давай пошутим|рассмеши меня)\b", t):
        return "humor"
    if re.search(r"\b(?:твое мнение|ты как думаешь|как ты думаешь|ты согласна|что бы ты выбрала)\b", t):
        return "opinion"
    if re.fullmatch(r"(?:привет|приветик|превет|привее?т|доброе утро|добрый вечер|как (?:у тебя )?дела|спасибо)(?:[, ]+(?:тэнмиюка|как дела))?", t):
        return "talk"
    return ""


def context_hint(text, history=()):
    """Return only a fixed optional style hint. Pass raw user text and already authorized history.

    Follow-ups can borrow *one* immediately preceding user turn's mode, not its facts.
    The preceding assistant turn can veto inheritance (a question offering alternatives).
    """
    t = _plain(text)
    mode = _mode(t)
    if not mode and _FOLLOW.fullmatch(t) and len(history) >= 2:
        prev, reply = history[-2:]
        if prev.get("role") == "user" and reply.get("role") == "assistant":
            answer = _plain(reply.get("content"))
            if not answer or re.search(r"\b(?:или|либо)\b", answer):
                mode = "unclear"
            else:
                prior_mode = _mode(_plain(prev.get("content")))
                if prior_mode in {"work", "scene", "humor"}:
                    mode = prior_mode
    return _PREFIX + _HINTS[mode] if mode else ""
