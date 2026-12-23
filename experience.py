"""Conservative local suggestions from completed turns. No model or network dependency.

Recognises a small set of explicit Russian phrases, not the user's identity or
intent. Unknown, fictional or ambiguous statements are better left unclassified.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone
from uuid import uuid4

from cloudru import ChatError
from memory import _terms

EXPERIENCE_MIGRATION = (
    """CREATE TABLE experience_candidates (
        id TEXT PRIMARY KEY NOT NULL,
        cid TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
        message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
        prior_id INTEGER REFERENCES messages(id) ON DELETE CASCADE,
        kind TEXT NOT NULL CHECK(kind IN ('preference','event','promise','feedback')),
        text TEXT NOT NULL,
        quote TEXT NOT NULL,
        prior_quote TEXT,
        status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','accepted','dismissed')),
        memory_id TEXT REFERENCES memory_notes(id) ON DELETE SET NULL,
        dedup TEXT NOT NULL,
        UNIQUE (cid,kind,dedup),
        UNIQUE (message_id,kind)
    )""",
    "CREATE INDEX experience_recent ON experience_candidates(status,message_id DESC)",
    """CREATE TRIGGER experience_note_removed AFTER UPDATE OF memory_id ON experience_candidates
       WHEN OLD.memory_id IS NOT NULL AND NEW.memory_id IS NULL
       BEGIN UPDATE experience_candidates SET status='dismissed' WHERE id=NEW.id; END""",
)

_MAX_ROWS = 512
_PAGE = 40
_ID = re.compile(r"[0-9a-f]{32}")
_FIELDS = ("experienceId", "kind", "text", "quote", "sourceId", "messageId", "priorMessageId",
           "priorQuote", "status", "memoryId")
_SELECT = "SELECT id,kind,text,quote,cid,message_id,prior_id,prior_quote,status,memory_id FROM experience_candidates"
# A blacklist alone cannot recognise private topics in unrestricted prose. Thus
# factual candidates additionally require a full allowlisted phrase, below.
_GUARD = re.compile(
    r'''[«»“”"'„`<>@*]|https?://|\b(?:bearer|password|token|key|api|secret|iban|pin)\b|'''
    r'''[a-z0-9_=-]{14,}|(?:\d[ \-()]*){5,}|'''
    r'''\b(?:парол|секрет|токен|ключ|телефон|адрес|почт|паспорт|снилс|зарплат|сч[её]т\s+в\s+банк|'''
    r'''диагноз|болезн|беремен|инвалид|лечени|врач|психиатр|психолог|религи|вероисповед|'''
    r'''ориентаци|национальн|политик|голосовал|интим|секс|иммиграц)''', re.I)
_FICTION = re.compile(r"\b(?:сцен[ауеы]|сценари\w*|ролева\w*|отыгра\w*|персонаж\w*|героин\w*|"
                      r"геро[йяю]|королев\w*|магическ\w*|притвор\w*|представь\w*|цитат\w*)\b", re.I)


def _norm(s):
    return " ".join(unicodedata.normalize("NFKC", s).casefold().replace("ё", "е").split()).rstrip(".!")


def _unsafe(s, secret, *, check_fiction=True):
    return (not isinstance(s, str) or not s or len(s) > 12000 or (secret and secret in s)
            or _GUARD.search(s) or (check_fiction and _FICTION.search(s))
            or any(unicodedata.category(c) in {"Cf", "Cs"} or (ord(c) < 32 and c not in "\r\n\t") for c in s))


_PREFERENCE = re.compile(
    r"(?:(?:я )?(?:предпочитаю|люблю|не люблю)|мне (?:нравятся|нравится|не нравятся|не нравится|удобнее)|меня (?:раздражает|раздражают)) "
    r"(?:короткие ответы|краткие ответы|длинные ответы|подробные ответы|ответы по делу|когда отвечают по делу|шаблонные фразы|постоянные вопросы|лишние пояснения|формальные обращения|обращение на вы|списки|примеры|"
    r"ответы с примерами|темную тему|светлую тему|(?:читать|писать)(?: книги| вечером| утром)?|"
    r"кофе(?: без сахара)?|чай(?: без сахара)?|(?:коротко|кратко|подробно)|"
    r"(?:когда (?:ты )?отвечаешь (?:коротко|кратко|по делу|подробно)))")
_EVENT = re.compile(
    r"(?:(?:сегодня|вчера|наконец) )?(?:(?:я|мы) )?(?:(?:сегодня|вчера|наконец) )?"
    r"(?:(?:закончил[аи]?|завершил[аи]?|дописал[аи]?|написал[аи]?) "
    r"(?:(?:первую|вторую|новую|последнюю) )?(?:главу|сцену|книгу|отчет|проект|черновик)|"
    r"сдал[аи]? (?:экзамен(?: по вождению)?|отчет|проект)|"
    r"гулял[аи]? с собакой|сходил[аи]? на (?:автодром|прогулку)|"
    r"(?:обновил[аи]?|запустил[аи]?|проверил[аи]?) (?:проект|программу|приложение|тесты))")
_SCENE_EVENT = re.compile(
    r"в нашей сцене (?:мы (?:танцевали(?: на площади)?|гуляли в саду|пили чай)|"
    r"королева (?:открыла (?:портал|тоннель)|вернулась во дворец))")

_PROMISE = re.compile(
    r"(?:(?:да|хорошо|договорились|хозяин)[,.!]? )?(?:я )?(?:(?:завтра|позже|вечером|утром) )?"
    r"(?:(?:(?:проверю|подготовлю|сравню|соберу|напишу)|"
    r"обещаю (?:проверить|подготовить|сравнить|собрать|написать)) "
    r"(?:отчет|проект|список|примеры|результаты|главу|черновик|варианты)|"
    r"(?:напомню|обещаю напомнить)(?: (?:тебе|вам))? (?:проверить|закончить|открыть|отправить) "
    r"(?:отчет|проект|главу|список)|(?:в следующий раз )?буду отвечать (?:короче|кратко|по делу|подробнее))"
    r"(?: (?:завтра|позже|вечером|утром))?")
_FEEDBACK = re.compile(
    r"(?:нет[,!.]? )?(?:(?:это|так|совет|твой совет) )?(?:не (?:сработало|сработал|помогло|помог)|"
    r"неверно|неправильно|ошибка|ты ошиблась|ты ошибся)"
    r"(?:[,.:;! —-]+(?:нужно (?:короче|подробнее|наоборот)|я просил[а]? (?:короче|подробнее|пример)|"
    r"(?:у меня )?(?:не открывается|не запускается)|попробовал[а]?))?")

# Feedback copies a previous *assistant* utterance. Do not copy arbitrary
# prose (which might name third parties). Accept only short technical/editorial
# instructions made of familiar words, rather than trying to blacklist PII.
_SAFE_ADVICE_WORDS = set("""
я ты вы у в на к по с из о от до во под для затем сначала потом еще раз и или но если то нужно надо можно
лучше просто попробуй попробуйте проверь проверьте проверьте-ка открыть открой откройте закрыть закрой закройте
перезапусти перезапустите перезапустить запусти запустите запустить нажми нажмите выбрать выбери выберите
верни вернуть обнови обновите обновить выключи отключи включи подключи добавь добавьте сделай сделайте
измени изменить замени заменить сохрани сохранить передвинь перенеси перенести перечитай сократи разбей убери
удали удалить найди найдиcь посмотри проверь поставь вставь вставьте напиши напишите показать покажи
окно окна вкладку вкладке настройки настройках настройку меню список списке раздел разделе кнопку кнопки
проект проекта проекте файл файлa файла папку папки папке программу приложение сервер компьютер браузер
страницу страницы журнал журнале программу программы версию сборку код тесты тест теста ошибку ошибки
лог логи результатов результат результаты ответ ответы текст текста главу главы сцену абзац пример
слева справа рядом сверху снизу новый новую старую текущую другую другой первый второй третий
должно работать заработать откроется откроются заработает сработает настройками отчета отчет вручную
команду строку пути путь перезапуск после перед этого это так эту этот тот снова заново
включен выключен запущен готова готово пожалуйста
""".split())


def _plain_advice(text):
    words = re.findall(r"[а-я]+", _norm(text))
    return (3 <= len(words) <= 35 and set(words) <= _SAFE_ADVICE_WORDS
            and re.fullmatch(r"[а-я ,;.!?:\r\n\t—–-]+", _norm(text)) is not None)



def _quote(s):
    # A complete, literal source, not a reconstruction; skip long/mixed turns.
    return s.strip()


def record_turn(con, cid, user_id, assistant_id, text, answer, previous_assistant, *, secret=None):
    """Call inside append_turn transaction, after both messages are inserted.

    previous_assistant must be None or (message_id, content) from the same
    conversation immediately before this turn. No history is mined or backfilled.
    """
    if _unsafe(text, secret, check_fiction=False):
        return
    q = _quote(text)
    n = _norm(q)
    if not n or len(q) > 240:
        return
    # Carry an explicit fictional setup across the turn boundary, even when
    # the next, short line in character resembles a real preference.
    in_scene = _SCENE_EVENT.fullmatch(n) is not None
    if not in_scene and (_FICTION.search(text) or (previous_assistant and _FICTION.search(previous_assistant[1]))):
        return
    candidates = []
    if in_scene:
        candidates.append(("event", q, "Вымышленное событие (только внутри сцены): " + q, user_id, None, None))
    elif _PREFERENCE.fullmatch(n):
        candidates.append(("preference", q, "Пользователь о предпочтении: " + q, user_id, None, None))
    elif _EVENT.fullmatch(n):
        candidates.append(("event", q, "Пользователь сообщил о событии: " + q, user_id, None, None))
    elif _FEEDBACK.fullmatch(n) and previous_assistant:
        pid, prior = previous_assistant
        if not _unsafe(prior, secret) and len(prior) <= 300 and _plain_advice(prior):
            row = con.execute("""SELECT id,content FROM messages WHERE conversation_id=? AND role='assistant' AND id<?
                                 ORDER BY id DESC LIMIT 1""", (cid, user_id)).fetchone()
            if row == (pid, prior):
                candidates.append(("feedback", q, "Отзыв на конкретный ответ: " + q
                                   + "\nПредыдущий ответ: " + prior, user_id, pid, prior))
    if (not in_scene and not _unsafe(answer, secret) and len(answer) <= 240 and _PROMISE.fullmatch(_norm(answer))
            and not re.search(r"\b(?:если|пример|скажи|напиши фразу|повтори|от лица|играем)\b", n)):
        aq = _quote(answer)
        candidates.append(("promise", aq, "Тэнмиюка обещала в чате: " + aq
                           + " (Выполнение не подтверждено.)", assistant_id, None, None))
    for kind, quote, content, mid, pid, prior in candidates:
        key = _norm(quote)
        if kind in ("event", "promise"):
            stamp = con.execute("SELECT created_utc FROM messages WHERE id=? AND conversation_id=?", (mid, cid)).fetchone()
            if stamp and re.match(r"^\d{4}-\d{2}-\d{2}T", stamp[0]):
                day = stamp[0][:10]
                content += "\nДата сообщения (UTC): " + day
                key += "|" + day
        if kind == "feedback":
            key += "|" + str(pid)
        con.execute("""INSERT INTO experience_candidates(id,cid,message_id,prior_id,kind,text,quote,prior_quote,dedup)
                       VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING""",
                    (uuid4().hex, cid, mid, pid, kind, content, quote, prior, key))
    if candidates:
        con.execute("""DELETE FROM experience_candidates WHERE rowid IN
                       (SELECT rowid FROM experience_candidates ORDER BY rowid DESC LIMIT -1 OFFSET ?)""",
                    (_MAX_ROWS,))


class Experience:
    def __init__(self, database):
        self.db = database

    def handle(self, route, body, *, read_only=False, secret=None):
        if route == "experience-list":
            status = body.get("status", "pending")
            if status not in ("pending", "dismissed", "accepted"):
                raise ChatError("Неизвестный список наблюдений.")
            sql, params = _SELECT + " WHERE status=?", [status]
            if "conversationId" in body:
                cid = body["conversationId"]
                if not isinstance(cid, str) or not _ID.fullmatch(cid):
                    raise ChatError("Некорректный диалог.")
                sql += " AND cid=?"
                params.append(cid)
            offset = body.get("offset", 0)
            if type(offset) is not int or not 0 <= offset <= _MAX_ROWS:
                raise ChatError("Некорректная страница наблюдений.")
            with self.db._connect() as con:
                rows = con.execute(sql + " ORDER BY message_id DESC,id LIMIT ? OFFSET ?", (*params, _PAGE + 1, offset)).fetchall()
            return {"entries": [dict(zip(_FIELDS, r)) for r in rows[:_PAGE]], "more": len(rows) > _PAGE}
        if read_only:
            raise ChatError("В резервном режиме наблюдения доступны только для чтения.", 403)
        if route not in ("experience-accept", "experience-dismiss", "experience-restore"):
            raise ChatError("Неизвестная команда наблюдений.", 404)
        ident = body.get("experienceId")
        if not isinstance(ident, str) or not _ID.fullmatch(ident):
            raise ChatError("Некорректная запись.")
        with self.db._write() as con:
            row = con.execute(_SELECT + " WHERE id=?", (ident,)).fetchone()
            if not row:
                raise ChatError("Источник удалён или наблюдение больше не доступно.", 404)
            entry = dict(zip(_FIELDS, row))
            status = entry["status"]
            if route == "experience-accept":
                if status == "dismissed":
                    raise ChatError("Сначала восстановите наблюдение.", 409)
                if status == "pending":
                    value = entry["text"]
                    if secret and secret in value:
                        raise ChatError("Нельзя записывать ключ в память.")
                    note = uuid4().hex
                    kind = "lesson" if entry["kind"] == "feedback" else "fact"
                    now = datetime.now(timezone.utc).isoformat(timespec="microseconds")
                    con.execute("INSERT INTO memory_notes(id,version,kind,text,source_id,updated_utc) VALUES(?,1,?,?,?,?)",
                                (note, kind, value, entry["sourceId"], now))
                    con.executemany("INSERT INTO memory_words(word,note_id) VALUES(?,?)", ((w, note) for w in _terms(value)))
                    con.execute("UPDATE experience_candidates SET status='accepted',memory_id=? WHERE id=?", (note, ident))
            else:
                if status == "accepted":
                    raise ChatError("Подтверждённую запись можно удалить в памяти.", 409)
                con.execute("UPDATE experience_candidates SET status=? WHERE id=?",
                            ("pending" if route == "experience-restore" else "dismissed", ident))
            return {"entry": dict(zip(_FIELDS, con.execute(_SELECT + " WHERE id=?", (ident,)).fetchone()))}
