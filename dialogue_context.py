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
    "warm": "Собеседник попросил тепла. Ответь бережно, без незапрошенных ласковых имён и догадок о его переживаниях.",
    "continue": "Это может быть продолжением последней темы. Опрись на предшествующую реплику, не начинай знакомство заново.",
    "no_repeat": "Человек указал на повтор. Не меняй одни слова на другие: пропусти известное и добавь один новый шаг или пример. Если нового нет, так и скажи.",
    "reconsider": "Просят пересмотреть прежнее мнение. Сопоставь исходную причину с новым доводом, только если они действительно доступны. Без основания не заявляй, что передумала.",
    "question": "Просят содержательный вопрос. Возьми одну открытую деталь из разговора, которая изменит понимание; не подменяй вопрос психологическим выводом.",
    "brief": "Для этой реплики попросили краткость: дай суть без вступления.",
    "detail": "Для этой реплики попросили подробности: приведи обоснование или пример.",
    "light": "Короткую разговорную реплику можно поддержать одной-двумя фразами, если смысл не требует большего.",
    "variety": "Недавние ответы начинались одинаково. Начни сразу с относящейся к делу детали, не повторяй заход.",
    "pause": "Похоже на просьбу остановиться: не продолжай предыдущую сцену или совет по инерции.",
    "unclear": "Ссылка на предыдущую реплику неоднозначна. Если выбор важен, уточни коротко, не выбирай за человека.",
}
_FOLLOW = re.compile(r"(?:да(?:вай)?|еще|дальше|продолж(?:ай|и)|продалжай|а дальше|а потом|что дальше|далше|а почему|и как|а потом что|а если наоборот|и что в итоге|что дальше делать|что было потом|а дальше что|так,? что дальше|что еще|а что еще|а дальше как)")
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
    if re.fullmatch(r"(?:а |так,? )?(?:почему (?:же )?ты (?:передумала|изменила (?:свое )?мнение)|"
                    r"что (?:заставило тебя|помогло тебе) (?:передумать|изменить мнение))", t):
        return "reconsider"
    if re.fullmatch(r"(?:а )?(?:задай(?: мне)? (?:один |еще один )?(?:глубокий вопрос|вопрос поглубже)|"
                    r"спроси (?:меня )?о чем-нибудь важном)", t):
        return "question"
    if _WORK.search(t):
        return "work"
    if re.search(r"\b(?:вне (?:роли|игры)|не в (?:роли|игре)|без отыгрыша)\b", t):
        return "reality"
    if re.search(r"\b(?:без шуток|не шути|давай серьезно|поговорим серьезно|говорю серьезно)\b", t):
        return "serious"
    # Mixed / negated directions aren't a reliable cue for the enumerated modes.
    if re.search(r"\b(?:не надо|не нужно|не просил|не просила|не хочу)\b", t):
        return ""
    if re.search(r"\b(?:скажи (?:мне )?что-нибудь теплое|поговори со мной (?:тепло|нежно)|поддержи меня|просто побудь рядом)\b", t):
        return "warm"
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


# Only an actual format request, not the adjective in «подробный рассказ» or a
# quoted instruction. Preferences expire on a change of subject.
_BRIEF = re.compile(r"(?:^|[,;.!?]\s*|\b(?:ответь|расскажи|напиши|объясни|давай|можно)\s+)(?:очень |пожалуйста,? )?(?:коротко|кратко|покороче|покороче бы|в двух словах)\b")
_DETAIL = re.compile(r"(?:^|[,;.!?]\s*|\b(?:ответь|расскажи|напиши|объясни|давай|можно)\s+)(?:пожалуйста,? )?(?:подробн(?:ее|о)|поподробнее|развернуто)\b")
_EXPLICIT_LISTEN = re.compile(r"\b(?:просто выслушай|просто послушай|без советов|не давай советов|хочу выговориться)\b")


# Direct addresses only: «она повторяется», requests to repeat, and quotations
# should never be mistaken for feedback about this assistant.
_REPEAT_CUE = re.compile(
    r"(?:^|[.!?;]\s*)(?:ну[, ]+)?(?:(?:это ты уже говорила|ты (?:опять повторяешься|повторяешься|(?:это |так )?уже говорила))|"
    r"не повторяй(?:ся| одно и то же| предыдущий ответ)|(?:давай )?без повторов(?=$|[,!.?;:]))(?=$|[,!.?;: ])"
)


def _length(t):
    brief, detail = bool(_BRIEF.search(t)), bool(_DETAIL.search(t))
    return ("brief" if brief else "detail") if brief != detail else ""


def _recent_pairs(history):
    """Last three contiguous complete user/assistant pairs. Never look beyond them."""
    recent = history[-6:]
    for i in range(len(recent) - 1, 0, -2):
        user, reply = recent[i - 1:i + 1]
        if user.get("role") != "user" or reply.get("role") != "assistant":
            break
        yield user.get("content"), reply.get("content")


def _opener(text):
    # Compare locally only. Do not copy previous output into a system message.
    if not isinstance(text, str):
        return ()
    start = text[:180].lstrip()
    if not start or start[0] in '`~>«"“„':
        return ()
    first = re.split(r"[.!?;:\n]", start, maxsplit=1)[0].casefold().replace("ё", "е")
    # «Конечно, хозяин, …» and «Конечно, хозяин. …» have the same opener.
    lead = re.match(r"(?:конечно|понимаю|слушаю|хорошо|ладно|привет|да|нет),?\s+хозяин\b|"
                    r"(?:хозяин|конечно|понимаю|разумеется)\s*(?=,|$)", first)
    if lead:
        return tuple(re.findall(r"[^\W\d_]+", lead[0]))
    words = re.findall(r"[^\W\d_]+", first)[:3]
    return tuple(words) if len(words) >= 2 else ()



def _follow_context(pairs):
    """Only explicit continuations bridge turns; a stop or a new subject ends the chain."""
    for user, reply in pairs:
        answer, prior = _plain(reply), _plain(user)
        if not prior:
            return "", ""
        if not answer or re.search(r"\b(?:или|либо)\b", answer):
            return "unclear", ""
        if _FOLLOW.fullmatch(prior):
            continue
        mode = _mode(prior)
        if mode == "pause":
            return "", ""
        if mode == "listen" and not _EXPLICIT_LISTEN.search(prior):
            mode = "continue"  # Don't carry over an inferred emotion.
        return mode or "continue", _length(prior)
    return "", ""


def context_hint(text, history=()):
    """Fixed optional delivery hints for this reply, never memories or user-supplied text."""
    t = _plain(text)
    if not t or t in {"ну", "м", "мм", "угу", "хм", "эм"}:
        return ""
    pairs = list(_recent_pairs(history))
    mode, length = _mode(t), _length(t)
    follow = bool(_FOLLOW.fullmatch(t))
    if not mode and follow:
        mode, previous_length = _follow_context(pairs)
        length = length or previous_length
    hints = [value for value in (mode, length) if value]
    if mode != "pause" and _REPEAT_CUE.search(t):
        hints.append("no_repeat")
    # Short input alone is not a permanent preference or evidence of mood. A
    # greeting can be brief; a two-word calculation or direct question needs its answer.
    if not length and mode == "talk" and len(t.split()) <= 3:
        hints.append("light")
    if mode not in {"pause", "unclear"} and len(pairs) >= 2:
        first = _opener(pairs[0][1])
        if first and first == _opener(pairs[1][1]):
            hints.append("variety")
    return _PREFIX + " ".join(_HINTS[name] for name in hints) if hints else ""
