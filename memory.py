"""User-confirmed local notes. No provider, network or background extraction."""
from __future__ import annotations

from datetime import datetime, timezone
import re
import unicodedata
from uuid import uuid4

from cloudru import ChatError

MEMORY_MIGRATION = (
    """CREATE TABLE memory_notes (
           id TEXT PRIMARY KEY NOT NULL,
           version INTEGER NOT NULL CHECK(version>0),
           kind TEXT NOT NULL CHECK(kind IN ('fact','lesson')),
           text TEXT NOT NULL CHECK(length(text) BETWEEN 1 AND 1200),
           source_id TEXT REFERENCES conversations(id) ON DELETE SET NULL,
           updated_utc TEXT NOT NULL
       )""",
    """CREATE TABLE memory_words (
           word TEXT NOT NULL, note_id TEXT NOT NULL REFERENCES memory_notes(id) ON DELETE CASCADE,
           PRIMARY KEY(word,note_id)
       ) WITHOUT ROWID""",
    "CREATE INDEX memory_words_note ON memory_words(note_id)",
    "CREATE INDEX memory_recent ON memory_notes(updated_utc DESC,id)",
)

_MAX_RESULTS = 25
_MAX_CONTEXT = 3
_ID = re.compile(r"[0-9a-f]{32}")
_WORD = re.compile(r"[^\W_]+", re.UNICODE)
_SECRET = re.compile(r"(?:\bbearer\s+[^\s]{6,}|\b(?:api[_ -]?key|key[_ -]?secret|access[_ -]?token)\s*[:=]\s*['\"]?[^\s'\"]{6,})", re.I)
_STOP = set("а без был была были бы в во где да для до его ее еще за и из или их к как ли мне на наc не но о об от по под при про с со то у что чтобы это я".split())
_ENDINGS = tuple(sorted(("иями", "ями", "ами", "иях", "ах", "ях", "ого", "ему", "ому", "ой", "ей",
                         "ые", "ие", "ый", "ий", "ым", "им", "ом", "ем", "ов", "ев", "ам", "ям",
                         "ою", "ую", "юю", "ая", "яя", "ий", "ы", "а", "я", "у", "ю", "и", "е", "о"),
                        key=len, reverse=True))
_SELECT = """SELECT n.id,n.version,n.kind,n.text,n.source_id,c.title,n.updated_utc
             FROM memory_notes n LEFT JOIN conversations c ON c.id=n.source_id"""


def _terms(text):
    words = set()
    for word in _WORD.findall(unicodedata.normalize("NFKC", text).casefold().replace("ё", "е")):
        if word in _STOP or len(word) > 80:
            continue
        if re.fullmatch("[а-я]+", word):
            for suffix in _ENDINGS:
                if word.endswith(suffix) and len(word) - len(suffix) >= 3:
                    word = word[:-len(suffix)]
                    break
        words.add(word)
    return sorted(words)


def _entry(row):
    return dict(zip(("memoryId", "version", "kind", "text", "sourceId", "sourceTitle", "updated"), row))


def _reference(obj):
    if not isinstance(obj, dict):
        raise ChatError("Некорректная ссылка на запись памяти.")
    ident, version = obj.get("memoryId"), obj.get("version")
    if not isinstance(ident, str) or not _ID.fullmatch(ident) or type(version) is not int or not 1 <= version <= 2**53-1:
        raise ChatError("Проверьте номер и версию записи памяти.")
    return ident, version


def _text(value, maximum):
    if not isinstance(value, str) or len(value) > maximum or any(
            unicodedata.category(char) in {"Cc", "Cs"} and char not in "\r\n\t" for char in value):
        raise ChatError("Проверьте длину и формат текста памяти.")
    return value.strip()


def current_statement_slot(text):
    """An explicit current first-person datum, not a quoted/imagined preference.
    Limited to slots whose mutually exclusive alternatives are defined by the
    existing experience parser. Does not revise or persist a note.
    """
    from experience import _slot
    if not isinstance(text,str) or len(text)>300 or re.search(r'[«»“”"`?;\n\r]',text):
        return None
    body=re.sub(r"^(?:(?:поправка|исправление)[:, ]+|сейчас |на этот раз )","",text.strip(),count=1,flags=re.I)
    slot=_slot(body)
    return slot if slot and not slot[0].startswith("fictional-") else None


def current_character_slot(text):
    """Only explicit recognized author statements, never a scene or a real preference."""
    from experience import _slot
    if not isinstance(text,str) or len(text)>240 or re.search(r'[«»“”"`?;\n\r]',text):
        return None
    slot=_slot(text)
    return slot if slot and slot[0].startswith("fictional-") else None


def character_slot_conflict(con, slot, ident, version):
    """Check exact accepted note provenance; do not infer a trait from loose text."""
    if not slot:return False
    from experience import _slot
    row=con.execute("""SELECT e.quote,e.prior_quote FROM experience_candidates e
        JOIN memory_notes n ON n.id=e.memory_id AND n.version=e.note_version AND n.text=e.text AND n.source_id=e.cid
        WHERE n.id=? AND n.version=? AND e.detail='character' AND e.status='accepted' AND e.superseded=0 AND e.closed=0""",(ident,version)).fetchone()
    old=_slot(*row) if row else None
    return bool(old and old[0]==slot[0] and old[1]!=slot[1])


def contradicts_slot(slot,text):
    if not slot:return False
    # Strip only machine-created, explicit labels; arbitrary matching words in
    # an old diary, free-form advice, a character's line etc. are not a conflict.
    for prefix in ("Пользователь о предпочтении: ","Сведения о названном проекте со слов пользователя: ",
                   "Пользователь о теме для разговора: "):
        if text.startswith(prefix):
            text=text[len(prefix):];break
    old=current_statement_slot(text)
    return bool(old and old[0]==slot[0] and old[1]!=slot[1])


class Memory:
    def __init__(self, database):
        self.db = database

    def search(self, query="", *, offset=0, secret=None):
        query = _text(query, 400)
        if type(offset) is not int or not 0 <= offset <= 2**31-1:
            raise ChatError("Некорректная страница памяти.")
        with self.db._connect() as con:
            con.execute("BEGIN")
            page=(_MAX_RESULTS+1,offset)
            if not query:
                rows=con.execute(_SELECT+" ORDER BY n.updated_utc DESC,n.id LIMIT ? OFFSET ?",page).fetchall()
                entries=[_entry(row) for row in rows]
            else:
                from local_retrieval import words_for
                wanted,_ = words_for(query)
                included={w for w,_,_ in wanted}
                ordinal=max((i for _,i,_ in wanted),default=-1)+1
                wanted += [(w,ordinal+i,1) for i,w in enumerate(_terms(query)[:32]) if w not in included]
                if not wanted:
                    return {"entries":[],"more":False,"nextOffset":None}
                vals=[v for item in wanted for v in item]
                cte="WITH wanted(word,ord,literal) AS (VALUES "+",".join("(?,?,?)" for _ in wanted)+") "
                matches=" JOIN memory_words w ON w.note_id=n.id JOIN wanted k ON k.word=w.word "
                rows=con.execute(cte+_SELECT+matches+"""GROUP BY n.id ORDER BY count(DISTINCT k.ord) DESC,
                           count(DISTINCT CASE WHEN k.literal=1 THEN k.ord END) DESC,
                           n.updated_utc DESC,n.id LIMIT ? OFFSET ?""",(*vals,*page)).fetchall()
                entries=[_entry(row) for row in rows]
                if len(entries)<=_MAX_RESULTS:
                    from conversation_recall import _semantic_notes,_semantic_allowed
                    root=self.db.path.parent.parent
                    if _semantic_allowed(root,query,secret):
                        # Lexical results come first across ALL pages. A bounded
                        # vector hit already seen on an earlier page must not repeat.
                        lexical=offset+len(entries) if entries else con.execute(cte+
                            "SELECT count(DISTINCT n.id) FROM memory_notes n"+matches,vals).fetchone()[0]
                        extra=_semantic_notes(con,query,secret,root,set(),72)
                        inflections={w for w,_,_ in wanted}
                        extra=[e for e in extra if not inflections.intersection(_terms(e["text"]))]
                        start=max(0,offset-lexical)
                        entries.extend(extra[start:start+_MAX_RESULTS+1-len(entries)])
            more=len(entries)>_MAX_RESULTS
            return {"entries":entries[:_MAX_RESULTS],"more":more,"nextOffset":offset+_MAX_RESULTS if more else None}

    def save(self, body, *, secret=None):
        value = _text(body.get("text"), 1200)
        kind = body.get("kind")
        if not value or kind not in ("fact", "lesson"):
            raise ChatError("Введите текст и выберите тип записи.")
        if (secret and secret in value) or _SECRET.search(value):
            raise ChatError("Не сохраняйте API-ключи и токены в памяти.")
        with self.db._write() as con:
            now = datetime.now(timezone.utc).isoformat(timespec="microseconds")
            existing = None
            if "memoryId" in body or "version" in body:
                ident, version = _reference(body)
                existing = con.execute("SELECT source_id FROM memory_notes WHERE id=? AND version=?",
                                       (ident, version)).fetchone()
                if existing is None:
                    raise ChatError("Запись изменилась или удалена. Обновите список.", 409)
            else:
                ident, version = uuid4().hex, 0
            source = body.get("sourceId", existing[0] if existing else None)
            if source is not None and (not isinstance(source, str) or not _ID.fullmatch(source)
                    or not con.execute("SELECT 1 FROM conversations WHERE id=?", (source,)).fetchone()):
                raise ChatError("Диалог-источник недоступен.", 409)
            if existing is None:
                con.execute("INSERT INTO memory_notes(id,version,kind,text,source_id,updated_utc) VALUES(?,1,?,?,?,?)",
                            (ident, kind, value, source, now))
            else:
                con.execute("UPDATE memory_notes SET version=version+1,kind=?,text=?,source_id=?,updated_utc=? WHERE id=?",
                            (kind, value, source, now, ident))
                con.execute("DELETE FROM memory_words WHERE note_id=?", (ident,))
            con.executemany("INSERT INTO memory_words(word,note_id) VALUES(?,?)", ((w, ident) for w in _terms(value)))
            return {"entry": _entry(con.execute(_SELECT + " WHERE n.id=?", (ident,)).fetchone())}

    def revoke(self, body):
        ident, version = _reference(body)
        with self.db._write() as con:
            if not con.execute("DELETE FROM memory_notes WHERE id=? AND version=?", (ident, version)).rowcount:
                raise ChatError("Запись изменилась или уже удалена.", 409)
        return {"removed": True}

    def context(self, refs, *, confirmed=False, current_text=None):
        if not isinstance(refs, list) or len(refs) > _MAX_CONTEXT:
            raise ChatError("Выберите не больше трёх записей памяти.")
        if not refs:
            return ""
        if confirmed is not True:
            raise ChatError("Подтвердите выбранные записи перед отправкой в Cloud.ru.", 403)
        from persistent_vectors import SENDABLE_NOTE
        from experience import _CLOSED
        from persona_reply import canon_conflict
        slot=current_statement_slot(current_text)
        character_slot=current_character_slot(current_text)
        lines, seen = [], set()
        with self.db._connect() as con:
            con.execute("BEGIN")
            for ref in refs:
                ident, version = _reference(ref)
                if ident in seen:
                    raise ChatError("Запись выбрана дважды.")
                seen.add(ident)
                row = con.execute("SELECT n.kind,n.text FROM memory_notes n WHERE n.id=? AND n.version=? AND "+
                                  SENDABLE_NOTE,(ident,version,_CLOSED)).fetchone()
                if row is None:
                    raise ChatError("Запись или её источник изменились. Проверьте и подтвердите актуальный текст заново.", 409)
                if character_slot_conflict(con,character_slot,ident,version):
                    raise ChatError("Запись характера расходится с текущим авторским указанием. Снимите её выбор; канон и память не изменены.",409)
                if contradicts_slot(slot,row[1]):
                    raise ChatError("Запись расходится с текущим указанием. Снимите её выбор; память не изменена.",409)
                if canon_conflict(row[1]):
                    raise ChatError("Запись противоречит постоянному канону Тэнмиюки. Уточните её перед отправкой.",409)
                lines.append(("Факт: " if row[0] == "fact" else "Урок: ") + row[1])
        return "Выбранная локальная память (данные пользователя):\n" + "\n\n".join(lines)

    def handle(self, route, body, *, read_only=False, secret=None):
        if route == "memory-search":
            return self.search(body.get("query", ""),offset=body.get("offset",0),secret=secret)
        if read_only:
            raise ChatError("Память в резервном режиме доступна только для чтения.", 403)
        if route == "memory-save":
            return self.save(body, secret=secret)
        if route == "memory-revoke":
            return self.revoke(body)
        raise ChatError("Неизвестная команда памяти.", 404)
