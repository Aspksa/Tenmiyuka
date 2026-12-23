"""Read-only local recall of confirmed notes and explicitly requested past turns.

Neither drafts nor unconfirmed experience are searched. A past turn is a pair
of historical quotations, not a fact about the user or a new instruction.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import re
import unicodedata

from cloudru import ChatError
from memory import _ID, _SELECT as NOTES, _entry, _terms


def _now():
    return datetime.now(timezone.utc)


def _private(text, secret):
    # This is intentionally a coarse exclusion, not a general PII detector.
    # Known secrets/obvious credential or sensitive material are never suggested.
    return (not isinstance(text, str) or (secret and secret in text) or
            any(unicodedata.category(c) in {"Cf","Cs"} or (ord(c) < 32 and c not in "\r\n\t") for c in text) or
            _PRIVATE.search(unicodedata.normalize("NFKC", text)))


_PRIVATE = re.compile(
    r'''\b(?:api[\s_-]*key|key[\s_-]*secret|bearer|password|token|secret|iban|cvv|authorization)\b|'''
    r'''\b(?:парол|ключ(?:и|а|ей)?\s+(?:api|доступа)|токен|пин[ -]?код|паспорт|снилс|'''
    r'''диагноз|болезн|беремен|инвалид|психиатр|медкарт|онколог|сексуальн|интим|зарплат|'''
    r'''вероисповед|политическ|номер\s+карт|банковск\w*\s+карт|адрес\s+(?:дома|проживания))|'''
    r'''(?:\+?\d[ ()\-]*){10,}|[\w.%+\-]+@[\w.\-]+\.[a-z]{2,}|https?://\S*[?@]|'''
    r'''\b(?:sk[-_]|gh[pousr]_)[a-zA-Z0-9_\-]{8,}|\b[a-zA-Z0-9_\-]{28,}\b''', re.I)

_GENERIC = set(_terms("""
я ты мы меня мое моя мои мне тебя твой твоя свои наш наши какая какой какие какой-то чем что
это сам сама его него выше тут здесь было быть есть буду будем давай может можно нужно хочу
привет здравствуй спасибо пожалуйста напомни подскажи расскажи посмотри вспомни помнишь
найди знаешь покажи скажи объясни записано известно обсудим обсудили говорили говорим
пользователь пользователю пользователя сообщил событии предпочтении отзыв конкретный ответ
память памяти факт урок помню вчера сегодня сейчас раньше разговор диалог говорили остановились
про про это там только просто предпочитаю предпочитаешь нравится нравятся люблю очень ли
"""))
_YESTERDAY = (
    r"(?:о чем|про что|что) (?:мы )?(?:вчера (?:с тобой )?(?:говорили|обсуждали|обсудили)|"
    r"(?:говорили|обсуждали|обсудили) вчера)|"
    r"(?:на чем|где) (?:мы )?(?:вчера остановились|остановились вчера)|"
    r"(?:продолжим|продолжи|вспомним|вспомни) вчерашний (?:разговор|диалог)|"
    r"вернемся к вчерашнему (?:разговору|диалогу)")
_LAST = (r"(?:на чем|где) (?:мы )?остановились(?: в (?:прошлом|предыдущем) (?:разговоре|диалоге|чате))?|"
         r"(?:продолжим|продолжи|вспомним|вспомни) (?:наш )?(?:прошлый|предыдущий) (?:разговор|диалог)|"
         r"(?:о чем|про что|что) (?:мы )?(?:говорили|обсуждали) в (?:прошлый раз|предыдущем диалоге)")


_OPEN = r"(?:что (?:мы )?не закончили|что (?:у нас )?осталось обсудить|какие (?:у нас )?открытые темы|что ты обещала|какие обещания (?:у нас )?остались|что осталось незавершенным)"

def _cue(text):
    s = " ".join(unicodedata.normalize("NFKC", text).casefold().replace("ё","е").split()).rstrip(".?!")
    s = re.sub(r"^(?:(?:пожалуйста|давай|напомни|скажи|помнишь)[, ]+){0,2}", "", s)
    if re.fullmatch(r"(?:вспомни )?(?:(?:какие (?:у нас )?)?(?:наши |общие )|какие у нас )шутки(?: и (?:наши |особые |общие )?выражения)?", s):
        return "shared" if "выражения" in s else "jokes"
    if re.fullmatch(r"(?:вспомни )?(?:какие (?:у нас )?)?(?:наши (?:особые |общие )?|особые |общие )выражения", s):
        return "expressions"
    if re.fullmatch(_OPEN, s):
        return "open"
    if re.fullmatch(_YESTERDAY, s):
        return "yesterday"
    if re.fullmatch(r"(?:на чем|где) (?:мы )?остановились|продолжим(?: наш (?:разговор|диалог))?", s):
        return "bare"
    return "last" if re.fullmatch(_LAST, s) else None


# Same conversation plus immediately preceding message, not two convenient
# quotations matched by content. One render implementation for preview and send.
_PAIR = """SELECT a.conversation_id,u.id,a.id,c.title,u.content,a.content,u.created_utc,a.created_utc
           FROM messages a JOIN conversations c ON c.id=a.conversation_id JOIN messages u ON u.id=(
             SELECT max(p.id) FROM messages p WHERE p.conversation_id=a.conversation_id AND p.id<a.id)
           WHERE a.role='assistant' AND u.role='user'"""
_REPAIR = "Отрывок изменился или больше недоступен. Проверьте подбор заново."


def _time(stamp):
    try:
        dt = datetime.fromisoformat(stamp)
        return dt.astimezone(timezone.utc) if dt.tzinfo else None
    except (ValueError,TypeError,OverflowError):
        return None


def _render(row, cid, secret):
    if not row:
        return None
    scid, uid, aid, title, user, answer, us, ans = row
    if not title or not user or not answer or len(title)>128 or len(user)>1100 or len(answer)>1500:
        return None  # Do not silently crop an undisclosed remainder.
    if any(_private(s,secret) for s in (title,user,answer)) or not _time(us) or not _time(ans):
        return None
    time_label = _time(ans).strftime("%Y-%m-%d %H:%M UTC")
    text = (f"Фрагмент прошлого диалога «{title}» · {time_label}\n"
            f"Пользователь: {user}\nТэнмиюка: {answer}")
    # Bind source, destination, timestamps, both raw contents and their exact display.
    wire = json.dumps([*row,cid,text],ensure_ascii=True,separators=(",",":"))
    return {"conversationId":scid, "userId":uid, "assistantId":aid,
            "digest":hashlib.sha256(wire.encode("ascii")).hexdigest(), "text":text}


# Small explicit morphology groups for advice outcomes. This expands
# known query terms only; repeated variants count as a SINGLE match, so an
# unrelated restart of a different application is not mistaken for a lesson.
_ACTION_GROUPS = tuple(set(_terms(forms)) for forms in (
    "перезапуск перезапуска перезапустить перезапусти перезапустил перезапустила перезапустили",
    "открытие открывать открыть открой открыл открыла открыли",
    "проверка проверить проверь проверил проверила проверили",
    "обновление обновить обнови обновил обновила обновили",
    "сокращение сократить сократи сократил сократила сократили",
))
_ACTION_BY_TERM = {word:index for index,group in enumerate(_ACTION_GROUPS) for word in group}


def _notes(con, text, secret):
    terms = [w for w in _terms(text) if w not in _GENERIC and len(w)>=3][:16]
    groups = {}
    for term in terms:
        action = _ACTION_BY_TERM.get(term)
        key = ("action",action) if action is not None else ("word",term)
        groups[key] = _ACTION_GROUPS[action] if action is not None else {term}
    if not groups or (len(groups)==1 and next(iter(groups))[0]=="action"):
        return []
    wanted = [(word,ordinal) for ordinal,words in enumerate(groups.values()) for word in sorted(words)]
    slots = ",".join("(?,?)" for _ in wanted)
    threshold = 1 if len(groups) == 1 else max(2, (len(groups)+1)//2)
    rows = con.execute(f"WITH wanted(word,term_no) AS (VALUES {slots}) "+NOTES + """ JOIN memory_words w ON w.note_id=n.id
        JOIN wanted k ON k.word=w.word WHERE NOT EXISTS (
          SELECT 1 FROM experience_candidates e WHERE e.memory_id=n.id
          AND (e.closed=1 OR e.superseded=1) AND e.note_version=n.version
        ) GROUP BY n.id HAVING count(DISTINCT k.term_no)>=?
        ORDER BY count(DISTINCT k.term_no) DESC,n.updated_utc DESC,n.id LIMIT 24""",
        (*[item for pair in wanted for item in pair],threshold))
    found = []
    for row in rows:
        item = _entry(row)
        if not _private(item["text"],secret) and not _private(item["sourceTitle"] or "",secret):
            found.append(item)
            if len(found)==3:
                break
    return found



def _reviewed_notes(con, cue, secret):
    # These category buttons/cues are not a broad lexical search. Only the
    # currently confirmed, still unedited note with a matching observation
    # qualifies. A similarly titled manual note is not a shared joke.
    filters = {"open": "(e.kind='promise' OR e.detail='topic')",
               "jokes": "e.detail='joke'", "expressions": "e.detail='expression'",
               "shared": "e.detail IN ('expression','joke')"}
    selected = filters[cue]
    rows = con.execute(NOTES + f""" WHERE EXISTS (
        SELECT 1 FROM experience_candidates e WHERE e.memory_id=n.id
          AND e.status='accepted' AND {selected}
          AND e.closed=0 AND e.superseded=0 AND e.note_version=n.version AND e.cid=n.source_id AND e.text=n.text
        ) ORDER BY n.updated_utc DESC,n.id LIMIT 24""")
    found = []
    for row in rows:
        item = _entry(row)
        if not _private(item["text"],secret) and not _private(item["sourceTitle"] or "",secret):
            found.append(item)
            if len(found)==3:
                break
    return found


def _cid(cid):
    if not isinstance(cid,str) or (cid and not _ID.fullmatch(cid)):
        raise ChatError("Некорректный текущий диалог.")


class Recall:
    def __init__(self, database):
        self.db = database

    def preview(self, text, cid="", offsetMinutes=0, secret=None):
        _cid(cid)
        if (not isinstance(text,str) or len(text)>12000 or type(offsetMinutes) is not int
                or not -840 <= offsetMinutes <= 840):
            raise ChatError("Проверьте текст или часовой пояс.")
        result = {"memories":[], "turns":[]}
        if not text.strip() or len(text)>1000 or _private(text,secret):
            return result
        cue = _cue(text)
        # A bare continuation naturally points to the active chat. Its ordinary
        # history is available there; do not guess a different conversation.
        if cid and cue=="bare":
            return result
        zone = timezone(timedelta(minutes=offsetMinutes))
        with self.db._connect() as con:
            con.execute("BEGIN")
            if cue in ("open","shared","jokes","expressions"):
                result["memories"] = _reviewed_notes(con,cue,secret)
                return result
            if not cue:
                result["memories"] = _notes(con,text,secret)
                return result
            args = [cid]
            sql = _PAIR + " AND a.conversation_id<>?"
            if cue == "yesterday":
                end = _now().astimezone(zone).replace(hour=0,minute=0,second=0,microsecond=0)
                start = end-timedelta(days=1)
                # Compare instants, not date prefixes: stored dates are UTC;
                # a midnight in Vladivostok is still yesterday afternoon in UTC.
                sql += """ AND julianday(u.created_utc)>=julianday(?) AND julianday(u.created_utc)<julianday(?)
                           AND julianday(a.created_utc)>=julianday(?) AND julianday(a.created_utc)<julianday(?)"""
                args.extend([start.isoformat(),end.isoformat()]*2)
            else:
                sql += " AND julianday(a.created_utc)<=julianday(?)"
                args.append(_now().isoformat())
            row = con.execute(sql + " ORDER BY julianday(a.created_utc) DESC, a.id DESC LIMIT 1",args).fetchone()
            match = _render(row,cid,secret)
            if match:
                match["localDate"] = _time(row[-1]).astimezone(zone).date().isoformat()
                result["turns"].append(match)
        return result

    def context(self, refs, cid="", confirmed=False, secret=None):
        _cid(cid)
        if not isinstance(refs,list) or len(refs)>1:
            raise ChatError("Можно выбрать один фрагмент прошлого диалога.")
        if not refs:
            return ""
        if confirmed is not True:
            raise ChatError("Подтвердите выбранный отрывок перед отправкой в Cloud.ru.",403)
        ref = refs[0]
        if not isinstance(ref,dict):
            raise ChatError("Некорректный отрывок.")
        scid, uid, aid, digest = (ref.get(k) for k in ("conversationId","userId","assistantId","digest"))
        if (not isinstance(scid,str) or not _ID.fullmatch(scid) or scid==cid
                or not all(type(i) is int and 0<i<=2**53-1 for i in (uid,aid))
                or not isinstance(digest,str) or not re.fullmatch("[0-9a-f]{64}",digest)):
            raise ChatError("Некорректная ссылка на отрывок.")
        with self.db._connect() as con:
            row = con.execute(_PAIR+" AND a.conversation_id=? AND u.id=? AND a.id=?", (scid,uid,aid)).fetchone()
        current = _render(row,cid,secret)
        if not current or not hmac.compare_digest(current["digest"],digest):
            raise ChatError(_REPAIR,409)
        return current["text"]
