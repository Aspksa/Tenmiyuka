"""Portable, revision-checked local composer drafts. Not part of cloud context."""
from __future__ import annotations

import re
from uuid import UUID

from cloudru import ChatError
from datetime import datetime, timezone

DRAFT_MIGRATION = ("""CREATE TABLE chat_drafts (
    slot TEXT PRIMARY KEY NOT NULL,
    cid TEXT UNIQUE REFERENCES conversations(id) ON DELETE CASCADE,
    rev INTEGER NOT NULL CHECK(rev>0), text TEXT NOT NULL, request_id TEXT NOT NULL,
    sent_text TEXT NOT NULL, updated_utc TEXT NOT NULL,
    CHECK((slot='new' AND cid IS NULL) OR (cid IS NOT NULL AND slot=cid))
)""",)


def _value(cid, row):
    return {"id": cid, "rev": row[0] if row else 0, "text": row[1] if row else "",
            "requestId": row[2] if row else "", "sentText": row[3] if row else ""}


def draft_route(chat, route, body):
    cid = body.get("id", "")
    if not isinstance(cid, str) or (cid and not re.fullmatch(r"[a-f0-9]{32}", cid)):
        raise ChatError("Неверный диалог.")
    slot = cid or "new"
    if route == "draft-get":
        with chat.db._connect() as db:
            if "id" not in body:
                row = db.execute("""SELECT COALESCE(cid,''), rev,text,request_id,sent_text
                    FROM chat_drafts WHERE text!='' OR request_id!=''
                    ORDER BY updated_utc DESC, rowid DESC LIMIT 1""").fetchone()
                return {"draft": _value(row[0], row[1:]) if row else None}
            row = db.execute("SELECT rev,text,request_id,sent_text FROM chat_drafts WHERE slot=?", (slot,)).fetchone()
            return {"draft": _value(cid, row)}
    if route != "draft-save":
        raise ChatError("Неизвестная команда.", 404)
    if chat.safe:
        raise ChatError("Резервный режим доступен только для чтения.", 403)
    rev, text = body.get("rev"), body.get("text")
    rid, sent = body.get("requestId", ""), body.get("sentText", "")
    if type(rev) is not int or not 0 <= rev <= 2**53-1 or not isinstance(text, str) or len(text) > 12000:
        raise ChatError("Неверная версия или размер черновика.")
    if not isinstance(sent, str) or len(sent) > 12000 or not isinstance(rid, str) or bool(rid) != bool(sent):
        raise ChatError("Неверные данные отправки.")
    if rid:
        try:
            if str(UUID(rid)) != rid:
                raise ValueError()
        except ValueError:
            raise ChatError("Неверный идентификатор отправки.") from None
    if (text or sent) and chat.keys.mode() != "none":
        try:
            key = chat.keys.get()
        except (ChatError, OSError):
            key = None
        if key and (key in text or key in sent):
            raise ChatError("Уберите API-ключ из текста: черновик не сохранён.")
    with chat.db._write() as db:
        if cid and not db.execute("SELECT 1 FROM conversations WHERE id=?", (cid,)).fetchone():
            raise ChatError("Диалог удалён.", 404)
        row = db.execute("SELECT rev,text,request_id,sent_text FROM chat_drafts WHERE slot=?", (slot,)).fetchone()
        # A local response can also be lost. Identical replay never invents a new revision.
        if row and row[1:] == (text, rid, sent) and row[0] in (rev,rev+1):
            return {"draft": _value(cid, row)}
        actual = row[0] if row else 0
        if actual != rev:
            raise ChatError("Черновик изменён в другой вкладке. Ваш текст оставлен на экране.", 409)
        db.execute("""INSERT INTO chat_drafts(slot,cid,rev,text,request_id,sent_text,updated_utc)
                  VALUES(?,?,?,?,?,?,?) ON CONFLICT(slot) DO UPDATE SET rev=excluded.rev,
                  text=excluded.text,request_id=excluded.request_id,sent_text=excluded.sent_text,
                  updated_utc=excluded.updated_utc""", (slot,cid or None,rev+1,text,rid,sent,datetime.now(timezone.utc).isoformat(timespec='microseconds')))
    return {"draft": _value(cid, (rev+1,text,rid,sent))}
