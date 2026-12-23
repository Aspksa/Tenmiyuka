"""Local SQLite archive index and small, explicit Russian vocabulary.

Not embeddings, not an LLM. Hashes avoid a second copy of raw words, not
encryption. Existing messages and confirmed notes remain in the local database.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import re
import unicodedata

from memory import _terms

RETRIEVAL_MIGRATION = (
    """CREATE TABLE history_pair_index(
        answer_id INTEGER PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
        user_id INTEGER NOT NULL UNIQUE REFERENCES messages(id) ON DELETE CASCADE,
        cid TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
        fiction INTEGER NOT NULL CHECK(fiction IN (0,1)),
        previewable INTEGER NOT NULL CHECK(previewable IN (0,1))
    )""",
    """CREATE TABLE history_term_index(
        term BLOB NOT NULL,
        answer_id INTEGER NOT NULL REFERENCES history_pair_index(answer_id) ON DELETE CASCADE,
        PRIMARY KEY(term,answer_id)
    ) WITHOUT ROWID""",
    """CREATE TABLE history_index_repairs(
        answer_id INTEGER PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
        user_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE
    )""",
    "CREATE INDEX history_terms_pair ON history_term_index(answer_id)",
    "CREATE INDEX history_clock ON messages(role,created_utc,id)",
    """CREATE TRIGGER history_changed AFTER UPDATE OF content,role,conversation_id ON messages BEGIN
        DELETE FROM history_pair_index WHERE answer_id=NEW.id OR user_id=NEW.id;
    END""",
)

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
_ACTION_GROUPS = tuple(set(_terms(forms)) for forms in (
    "перезапуск перезапуска перезапустить перезапусти перезапустил перезапустила перезапустили",
    "открытие открывать открыть открой открыл открыла открыли",
    "проверка проверить проверь проверил проверила проверили",
    "обновление обновить обнови обновил обновила обновили",
    "сокращение сократить сократи сократил сократила сократили",
))
# Close synonyms are approximations, never evidence of new facts. Each group
# counts as one concept; a weak match is named as such in the archive UI.
_SYNONYMS = tuple(set(_terms(s)) for s in (
    "машина автомобиль автомобили авто автомобиле автомобилях",
    "горючее топливо топливе ГСМ",
    "починка ремонт починке ремонте",
    "аудиосообщение голосовушка",
    "беседа разговор беседе разговоре диалог",
    "приложение программа приложение приложении программах",
    "неполадка поломка неисправность неисправности",
    "автор писатель писательница ",
    "рукопись рукописи манускрипт",
    "шутка шутки юмор прикол",
    "дедлайн дедлайна",
    "снимок фотография фотографии фото",
    "ошибка сбой сбои сбоя",
))
_GENERIC.update(_terms("обсуждали обсудили история истории переписка переписке помнят тема теме тематике что-нибудь реплика поясни"))
_GROUPS = _ACTION_GROUPS + _SYNONYMS
_BY_WORD = {word:index for index,group in enumerate(_GROUPS) for word in group}
_SAFE_LIMIT = 48
_FICTION = re.compile(r"\b(?:в (?:нашей |этой )?(?:вымышленной )?сцене|сыграем сцену|сцена\s*:|"
                      r"вымышленное событие|внутри сцены|по сюжету|в роли|мы в тронном зале)\b",re.I)


# This migration changes derived scope flags only, inside storage's backed-up
# upgrade transaction. Its SQL entry is distinct from other migration tuples.
SCOPE_REPAIR_MIGRATION=("SELECT 'tenmiyuka_history_scope_v2'",)
_EXIT_FRAME=re.compile(r"^(?:(?:пожалуйста|давай)[, ]+)?(?:вне (?:сцены|роли|игры)|в реальной жизни|в реальности|без отыгрыша)\b",re.I)
_AUTHOR_FRAME=re.compile(r"^(?:(?:по (?:авторскому )?замыслу|в (?:нашей истории|биографии героини))[:,]? "
                         r"(?:(?:в детстве|в юности|перед коронацией|после коронации) )?(?:тэнмиюка|королева)\b|"
                         r"(?:тэнмиюка|королева) (?:в нашей истории|по замыслу)\b|пусть (?:тэнмиюка|королева)\b)",re.I)
_QUOTES=re.compile(r'«[^»]*(?:»|$)|“[^”]*(?:”|$)|„[^“”]*(?:[“”]|$)|"[^"]*(?:"|$)|`[^`]*(?:`|$)',re.S)

def fiction_text(s):
    if not isinstance(s,str): return False
    from queen_letters import letter_request
    if letter_request(s): return True
    s=" ".join(_QUOTES.sub(" ",s).split())
    if _EXIT_FRAME.match(s):return False
    if _AUTHOR_FRAME.match(s) or _FICTION.search(s):return True
    # The explicitly authored arc/tradition forms are fictional, even when
    # they contain no old 'scene' keyword. A quoted example is removed above.
    from soul_development import authored_stage, authored_tradition
    n=unicodedata.normalize("NFKC",s).casefold().replace("ё","е").rstrip(".!")
    return bool(authored_stage(n) or authored_tradition(n))

def texts_fictional(text,answer):
    # The user's explicit real-world exit takes precedence even when the answer
    # discusses the scene. The model cannot undo that boundary with a quotation.
    return not _EXIT_FRAME.match(text.lstrip()) and (fiction_text(text) or fiction_text(answer))

def repair_fiction_scope(con):
    """Streaming one-time upgrade; only update flags changed by corrected framing.
    Original history stays local; the vector invalidation trigger drops stale scopes.
    Keep old valid inherited scene flags instead of recomputing from lost checkpoints.
    """
    for cid,uid,aid,flag,user,answer in con.execute("""SELECT h.cid,h.user_id,h.answer_id,h.fiction,u.content,a.content
        FROM history_pair_index h JOIN messages u ON u.id=h.user_id JOIN messages a ON a.id=h.answer_id
        ORDER BY h.answer_id"""):
        if _EXIT_FRAME.match(user.lstrip()): corrected=0
        elif texts_fictional(user,answer): corrected=1
        elif flag and (_FICTION.search(user) or _FICTION.search(answer)):
            # An old match only in quotes is not evidence the exchange was
            # fictional. Retain its status if the same local scene was active.
            corrected=int(_inherited_fiction(con,cid,uid,aid,user,answer))
        else:continue
        if corrected!=flag:con.execute("UPDATE history_pair_index SET fiction=? WHERE answer_id=?",(corrected,aid))


def words_for(text):
    """Query variants (word, concept index, lexical/morphological exact hit)."""
    groups={}
    for word in (w for w in _terms(text) if w not in _GENERIC and len(w)>=3):
        group=_BY_WORD.get(word)
        key=word if group is None else group
        if key not in groups and len(groups)>=12: continue
        groups.setdefault(key,set()).add(word)
    if not groups or (len(groups)==1 and next(iter(groups)) in range(len(_ACTION_GROUPS))):
        return [],0
    words=[]
    for ix,(key,literals) in enumerate(groups.items()):
        variants=_GROUPS[key] if isinstance(key,int) else literals
        words.extend((w,ix,int(w in literals)) for w in sorted(variants))
    return words, (1 if len(groups)==1 else max(2,(len(groups)+1)//2))


def term_key(word):
    return hashlib.sha256(word.encode("utf-8")).digest()[:16]


def aggregate():
    # Place direct matches before equally complete approximations. Repeated
    # inflections of a single query concept never count twice.
    return ("COUNT(DISTINCT k.ord) AS hits, "
            "COUNT(DISTINCT CASE WHEN k.literal=1 THEN k.ord END) AS direct")


def _inherited_fiction(con,cid,uid,aid,text,answer):
    from scene_continuity import has_active_scene
    from scene_checkpoints import locally_fictional
    from dialogue_context import scene_intent
    h=con.execute("""SELECT role,content FROM messages WHERE conversation_id=? AND id<?
                     ORDER BY id DESC LIMIT 10""",(cid,uid)).fetchall()
    history=[{"role":r,"content":c} for r,c in reversed(h)]
    current=history+[{"role":"user","content":text},{"role":"assistant","content":answer}]
    return (locally_fictional(con,cid,uid,aid,text) or has_active_scene(current) or has_active_scene(history)) and scene_intent(text,history)!="stop" and not re.search(
        r"^(?:вне (?:сцены|роли)|в реальной жизни|в реальности|без отыгрыша)\b",text,re.I)


def index_pair(con,cid,uid,aid,text,answer,*,secret=None):
    if (not text or not answer or len(text)>12000 or len(answer)>24000
            or _private(text,secret) or _private(answer,secret)):
        return
    fictional=texts_fictional(text,answer) or (not _EXIT_FRAME.match(text.lstrip()) and
                _inherited_fiction(con,cid,uid,aid,text,answer))
    terms=set(_terms(text)) | set(_terms(answer))
    keys={term_key(w) for w in terms if len(w)>=3 and w not in _GENERIC}
    if not keys: return
    con.execute("INSERT OR IGNORE INTO history_pair_index(answer_id,user_id,cid,fiction,previewable) VALUES(?,?,?,?,?)",
                (aid,uid,cid,int(fictional),int(len(text)<=1100 and len(answer)<=1500)))
    con.executemany("INSERT OR IGNORE INTO history_term_index(term,answer_id) VALUES(?,?)",((k,aid) for k in keys))


def index_existing(con):
    """Migration only. No raw phrases are persisted in the index. Stream rather than loading the full archive."""
    rows=con.execute("""SELECT a.conversation_id,u.id,a.id,u.content,a.content FROM messages a
              JOIN messages u ON u.id=(SELECT max(p.id) FROM messages p
                WHERE p.conversation_id=a.conversation_id AND p.id<a.id)
              WHERE a.role='assistant' AND u.role='user' AND length(u.content)<=12000 AND length(a.content)<=24000
              ORDER BY a.id""")
    for row in rows:
        index_pair(con,*row)


_ARCHIVE = re.compile(r"^(?:(?:найди|поищи|посмотри|вспомни) (?:в (?:старых |прошлых )?(?:чатах|диалогах)|в (?:нашей )?(?:переписке|истории))"
                      r"(?: (?:про|о|об|где))?|(?:вспомни[, ]+)?что (?:мы )?(?:раньше )?(?:говорили|обсуждали) "
                      r"(?:про|о|об)|(?:вспомни|найди) (?:наш )?(?:разговор|диалог) (?:про|о|об))[:, ]+(.+)$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def parse_archive(text):
    s=" ".join(text.strip().casefold().replace("ё","е").split()).rstrip(".?!")
    match=_ARCHIVE.fullmatch(s)
    return match[1] if match else None


_THREAD_ARCHIVE = re.compile(
    r"(?:вспомни|найди|поищи|посмотри) в (?:этом|текущем) (?:диалоге|чате)"
    r"(?:[, :]+(?:про|о|об|где))?[, :]+(.+)")


def parse_thread_archive(text):
    """Only explicit current-thread archive requests, never quoted or generic continuations."""
    if not isinstance(text,str) or len(text)>1000 or re.search(r'[«»“”"`\n\r]',text):
        return None
    s=" ".join(text.strip().casefold().replace("ё","е").split()).rstrip(".?!")
    match=_THREAD_ARCHIVE.fullmatch(s)
    return match[1] if match else None


def date_filter(query):
    """Optional exact calendar day in the local search field (UTC if no offset)."""
    first,_,rest=query.strip().partition(" ")
    if not _DATE.fullmatch(first): return None,query
    try: day=datetime.strptime(first,"%Y-%m-%d").date()
    except ValueError: return False,""
    return day,rest.strip()


def archive_window(query,today):
    """Inclusive user-local calendar dates. Malformed ranges must not become a broad search."""
    s=" ".join(query.casefold().split())
    oldest=s.startswith("сначала ранние: ")
    if oldest:s=s.removeprefix("сначала ранние: ")
    range_match=re.fullmatch(r"с (\d{4}-\d{2}-\d{2}) по (\d{4}-\d{2}-\d{2})(?: (.*))?",s)
    try:
        if range_match:
            first,last=(datetime.strptime(v,"%Y-%m-%d").date() for v in range_match.groups()[:2])
            if first>last:return False,"",oldest
            return (first,last),(range_match[3] or ""),oldest
        if re.match(r"^с \d{4}-",s):return False,"",oldest
        m=re.fullmatch(r"(сегодня|вчера|за прошлую неделю|за прошлый месяц)(?: (.*))?",s)
        if m:
            marker=m[1]
            if marker in {"вчера","сегодня"}:first=last=today-timedelta(days=int(marker=="вчера"))
            elif marker=="за прошлую неделю":
                last=today-timedelta(days=today.weekday()+1);first=last-timedelta(days=6)
            else:
                last=today.replace(day=1)-timedelta(days=1);first=last.replace(day=1)
            return (first,last),(m[2] or ""),oldest
        day,subject=date_filter(s)
        return ((day,day) if day else day),subject,oldest
    except (ValueError,OverflowError):return False,"",oldest


def mark_index_pending(con,uid,aid):
    """Call only for a transient indexing failure, not a deliberately excluded source."""
    con.execute("INSERT OR IGNORE INTO history_index_repairs(answer_id,user_id) VALUES(?,?)",(aid,uid))


def repair_pending(con):
    """A bounded maintenance pass; do not read unrelated conversations."""
    jobs=con.execute("""SELECT a.conversation_id,u.id,a.id,u.content,a.content FROM history_index_repairs j
             JOIN messages a ON a.id=j.answer_id JOIN messages u ON u.id=j.user_id
             WHERE a.role='assistant' AND u.role='user' AND u.conversation_id=a.conversation_id
             ORDER BY j.answer_id LIMIT 16""").fetchall()
    for row in jobs:
        index_pair(con,*row)
        con.execute("DELETE FROM history_index_repairs WHERE answer_id=?", (row[2],))

# A provider model ID, not a local persona. Identical IDs can resume only a
# contiguous run, not old turns from before an intervening model or bad pair.
def model_history(rows, model):
    from cloudru import valid_model_id
    if not valid_model_id(model):
        return []
    if not isinstance(rows,(list,tuple)):
        return []
    i=len(rows)
    while i>=2:
        u,a=rows[i-2:i]
        if (not all(isinstance(m,dict) and m.get("model")==model and
                    isinstance(m.get("content"),str) and m["content"].strip() for m in (u,a))
                or u.get("role")!="user" or a.get("role")!="assistant"):
            break
        i-=2
    return list(rows[i:])


# Conservative *prospective trial* matching, not general semantic similarity.
# Compare the actual past task, not the wording of the lesson or old answer.
# Preserve project names/numbers; ambiguous comparisons, negations, hypotheticals
# and multi-condition requests abstain. A bare greeting is never a situation.
_CASE_TERMS=(
    (r"\b(?:не (?:уда[её]тся|получается) запустить|не запуска(?:ется|ются)|не стартует)\b","launch_failure"),
    (r"\b(?:проек(?:т|та|том|те|ты)|приложени(?:е|я|ем|и)|программ(?:а|у|е|ой|ы))\b","program"),
    (r"\b(?:журнал(?:а|ом|е)?|лог(?:а|ом|е)?)\b","log"),
    (r"\b(?:ошибк(?:а|у|и|ой|е)|сбо[йяеи])\b","error"),
    (r"\b(?:сверить|сверка|сверить заново|сверять)\b","reconcile"),
    (r"\b(?:топлив[оае]|горючее|гсм)\b","fuel"),
    (r"\b(?:расход(?:а|ом|е)?|расхождени(?:е|я|и))\b","consumption"),
)
_CASE_SKIP=set("как что мне нам почему снова опять сейчас пожалуйста помоги подскажи проверить делать сделать при в на для по с из о об у и я мой моя мою мои моей".split())


def situation_key(text):
    """Small exact signature for a current and a trial prompt, ephemeral only."""
    if not isinstance(text,str) or not 4<=len(text)<=300 or _private(text,None) or fiction_text(text):
        return None
    s=" ".join(unicodedata.normalize("NFKC",text).casefold().replace("ё","е").split()).rstrip(".?!")
    if not re.fullmatch(r"[a-zа-я0-9 .?_-]+",s) or re.search(
            r"(?:[!?;]|\.\s|\b(?:если|например|пример|цитата|вместо|или|кроме|героиня|королева|сцена|сцене|представь)\b)",s):
        return None
    for pattern,label in _CASE_TERMS:
        s=re.sub(pattern,label,s)
    if re.search(r"\b(?:не|нет|без|бы)\b",s):
        return None
    tokens=tuple(t for t in re.findall(r"[a-zа-я0-9_]+(?:[.-][a-zа-я0-9_]+)*",s) if t not in _CASE_SKIP)
    labels={label for _,label in _CASE_TERMS}
    if not (2<=len(tokens)<=12 and len(set(tokens))>=2 and any(t in labels for t in tokens)):
        return None
    # A launch failure has just one subject. For other tasks preserve order:
    # copying project A into B is not copying B into A.
    if len(tokens)<=3 and {"launch_failure","program"}<=set(tokens):
        return ("launch_failure","program",*(t for t in tokens if t not in {"launch_failure","program"}))
    return tokens
