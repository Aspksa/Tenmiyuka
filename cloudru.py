"""Cloud.ru Foundation Models adapter and per-user Windows secret storage."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import http.client
import json
import os
import re
from pathlib import Path
import tempfile
import time
import urllib.error
import urllib.request


class ChatError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


# Only known definitive provider refusals are persisted, never provider text.
REFUSALS = {
    400: "Cloud.ru отклонил запрос. Уменьшите контекст или смените модель.",
    401: "Cloud.ru отклонил ключ. Проверьте Key Secret и срок действия.",
    402: "Проверьте баланс и бюджет Cloud.ru.",
    403: "Нет доступа к ресурсу Cloud.ru. Проверьте права ключа.",
    404: "Модель недоступна. Обновите список моделей.",
    422: "Cloud.ru отклонил параметры запроса.",
    429: "Достигнут лимит Cloud.ru. Повторите позже.",
}


class ProviderRejected(ChatError):
    def __init__(self, code):
        super().__init__(REFUSALS[code], 502)
        self.provider_status = code


MODEL_ID=re.compile(r"[A-Za-z0-9][A-Za-z0-9_./:+@-]{0,299}")

def valid_model_id(name):
    """Same opaque ID vocabulary for catalog, history and local retrieval."""
    return isinstance(name,str) and MODEL_ID.fullmatch(name) is not None


class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.c_void_p)]


def dpapi(data: bytes, decrypt=False) -> bytes:
    if os.name != "nt":
        raise ChatError("Хранение ключа доступно только в Windows.")
    buffer = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.addressof(buffer))
    output = Blob()
    crypto = ctypes.WinDLL("crypt32", use_last_error=True)
    function = crypto.CryptUnprotectData if decrypt else crypto.CryptProtectData
    if not function(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(output)):
        raise ChatError("Windows не смогла обработать ключ. Введите его заново.", 409)
    try:
        return ctypes.string_at(output.data, output.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(output.data))


class KeyStore:
    def __init__(self, root: Path):
        self.path = root / "data" / "cloudru.dpapi"
        self.session = None

    def mode(self):
        if self.session:
            return "session"
        return "windows" if self.path.is_file() else "none"

    def get(self):
        if self.session:
            return self.session
        if not self.path.is_file():
            raise ChatError("Укажите API-ключ Cloud.ru.", 409)
        return dpapi(self.path.read_bytes(), decrypt=True).decode("ascii")

    def save(self, key, remember):
        if remember:
            sealed = dpapi(key.encode("ascii"))
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False) as f:
                temp = Path(f.name)
                f.write(sealed)
            try:
                temp.replace(self.path)
            finally:
                temp.unlink(missing_ok=True)
            self.session = None
        else:
            self.path.unlink(missing_ok=True)
            self.session = key

    def forget(self):
        self.path.unlink(missing_ok=True)
        self.session = None


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


_API_BASE = "https://foundation-models.api.cloud.ru/v1/"
_MAX_WIRE = 8 * 1024 * 1024
_MAX_EVENT = 256 * 1024
_MAX_TEXT = 128000
_MAX_EVENTS = 64000
_STREAM_SECONDS = 120
_SOCKET_SECONDS = 30


class _Redactor:
    """Withhold only the suffix that might grow into the secret, even across SSE events."""
    def __init__(self, key):
        self.key = key
        self.marker = "⟦ключ скрыт⟧" if "[" in key or "]" in key else "[ключ скрыт]"
        self.matched = 0
        self.prefix = [0] * len(key)
        j = 0
        for i in range(1, len(key)):
            while j and key[i] != key[j]:
                j = self.prefix[j - 1]
            if key[i] == key[j]:
                j += 1
            self.prefix[i] = j

    def feed(self, text):
        output = []
        j = self.matched
        for ch in text:
            while j and ch != self.key[j]:
                k = self.prefix[j - 1]
                output.append(self.key[:j-k])
                j = k
            if ch == self.key[j]:
                j += 1
                if j == len(self.key):
                    output.append(self.marker)
                    j = 0
            else:
                output.append(ch)
        self.matched = j
        return "".join(output)


    def finish(self):
        # A long incomplete token at EOF is sensitive too. Don't erase an
        # ordinary final letter merely because it equals the first key byte.
        return self.marker if self.matched >= 6 else self.key[:self.matched]


class _VisibleText:
    """Drop explicit model reasoning blocks; literal prose outside them is preserved."""
    tags = tuple(f"<{slash}{name}>" for name in ("think", "analysis", "reasoning")
                 for slash in ("", "/"))

    def __init__(self):
        self.tail = ""
        self.stack = []

    def feed(self, piece):
        text = self.tail + piece
        self.tail = ""
        out = []
        i = 0
        while i < len(text):
            pos = text.find("<", i)
            end = len(text) if pos < 0 else pos
            if not self.stack:
                out.append(text[i:end])
            if pos < 0:
                break
            prefix = text[pos:pos+12].lower()
            tag = next((t for t in self.tags if prefix.startswith(t)), None)
            if tag:
                if tag[1] == "/":
                    if not self.stack or self.stack.pop() != tag[2:-1]:
                        raise ValueError()
                elif len(self.stack) >= 8:
                    raise ValueError()
                else:
                    self.stack.append(tag[1:-1])
                i = pos + len(tag)
            elif any(prefix.startswith(t[:-1]) and len(prefix) > len(t)-1
                     and prefix[len(t)-1] in " \t\n\r/" for t in self.tags):
                # Don't expose contents after an unsupported attribute or broken delimiter.
                raise ValueError()
            elif any(t.startswith(prefix) for t in self.tags):
                self.tail = text[pos:]
                break
            else:
                if not self.stack:
                    out.append("<")
                i = pos + 1
        return "".join(out)

    def finish(self):
        if self.stack or (len(self.tail) >= 3 and any(t.startswith(self.tail.lower()) for t in self.tags)):
            raise ValueError()
        return self.tail


def _wire_chunks(response, deadline):
    total = 0
    while True:
        if time.monotonic() >= deadline:
            raise TimeoutError()
        chunk = response.read1(8192)
        if time.monotonic() >= deadline:
            raise TimeoutError()
        if not chunk:
            return
        total += len(chunk)
        if total > _MAX_WIRE:
            raise ValueError()
        yield chunk


def _events(chunks):
    """SSE data fields; only dispatch a complete event at an empty line."""
    line = bytearray()
    fields = []
    size = events = 0
    skip_lf = False
    for chunk in chunks:
        for ch in chunk:
            if skip_lf:
                skip_lf = False
                if ch == 10:
                    continue
            if ch not in (10, 13):
                line.append(ch)
                if len(line) > _MAX_EVENT:
                    raise ValueError()
                continue
            skip_lf = ch == 13
            if not line:
                if fields:
                    events += 1
                    if events > _MAX_EVENTS:
                        raise ValueError()
                    yield b"\n".join(fields)
                fields, size = [], 0
            elif line == b"data" or line.startswith(b"data:"):
                value = bytes(line[5:]).removeprefix(b" ")
                size += len(value) + 1
                if size > _MAX_EVENT:
                    raise ValueError()
                fields.append(value)
            line.clear()
    if fields or line:
        raise ValueError()  # Cut in the middle of a frame.


def _stream_answer(key, response, emit, deadline):
    chunks = _wire_chunks(response, deadline)
    mime = response.headers.get_content_type()
    if mime == "application/json":  # Same response, never a second paid request.
        obj = json.loads(b"".join(chunks))
        if not isinstance(obj, dict) or "error" in obj:
            raise ValueError()
        choice = obj["choices"][0]
        if choice.get("finish_reason") != "stop":
            raise ValueError()
        text = choice["message"]["content"]
        if not isinstance(text, str) or not text.strip() or len(text) > _MAX_TEXT:
            raise ValueError()
        text.encode("utf-8")  # Reject unpaired surrogates before publishing/storing.
        redactor = _Redactor(key)
        visible = _VisibleText()
        text = (redactor.feed(visible.feed(text) + visible.finish()) + redactor.finish()).strip()
        if not text or len(text) > _MAX_TEXT:
            raise ValueError()
        return text
    if mime != "text/event-stream":
        raise ValueError()
    redactor = _Redactor(key)
    visible = _VisibleText()
    parts = []
    count = public_count = 0
    terminal = False
    for event in _events(chunks):
        if event.strip() == b"[DONE]":
            terminal = True
            break
        obj = json.loads(event.decode("utf-8"))
        if not isinstance(obj, dict) or "error" in obj or not isinstance(obj.get("choices"), list):
            raise ValueError()
        for choice in obj["choices"]:
            if not isinstance(choice, dict) or choice.get("index", 0) != 0:
                raise ValueError()
            delta = choice.get("delta", {})
            if not isinstance(delta, dict):
                raise ValueError()
            content = delta.get("content")
            if content is not None and not isinstance(content, str):
                raise ValueError()
            reason = choice.get("finish_reason")
            if reason not in (None, "stop") or (terminal and (content or reason)):
                raise ValueError()  # length/filter/tool/error are not a finished text.
            if content:
                content.encode("utf-8")
                count += len(content)
                if count > _MAX_TEXT:
                    raise ValueError()
                safe = redactor.feed(visible.feed(content))
                public_count += len(safe)
                if public_count > _MAX_TEXT:
                    raise ValueError()
                if safe:
                    parts.append(safe)
                    emit(safe)
            if reason == "stop":
                terminal = True
    if not terminal:
        raise ValueError()
    parts.append(redactor.feed(visible.finish()) + redactor.finish())
    text = "".join(parts).strip()
    if not text or len(text) > _MAX_TEXT:
        raise ValueError()
    return text


def request(key, payload=None, *, stream_emit=None):
    url = _API_BASE
    url += "models" if payload is None else "chat/completions"
    headers = {"Authorization": "Bearer " + key, "Accept": "application/json"}
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers)
    try:
        if stream_emit is not None:
            req.add_header("Accept", "text/event-stream, application/json")
            deadline = time.monotonic() + _STREAM_SECONDS
            with urllib.request.build_opener(NoRedirect()).open(req, timeout=_SOCKET_SECONDS) as r:
                return _stream_answer(key, r, stream_emit, deadline)
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=20 if data is None else 120) as r:
            raw = r.read(8 * 1024 * 1024 + 1)
        if len(raw) > 8 * 1024 * 1024:
            raise ChatError("Ответ Cloud.ru слишком большой.", 502)
        result = json.loads(raw)
        if not isinstance(result, dict):
            raise ValueError()
        return result
    except urllib.error.HTTPError as error:
        error.close()
        if error.code in REFUSALS:
            raise ProviderRejected(error.code) from None
        raise ChatError(f"Ошибка Cloud.ru (HTTP {error.code}).", 502) from None
    except (OSError, http.client.HTTPException, ValueError, IndexError, KeyError, TypeError, RecursionError, AttributeError):
        raise ChatError("Нет ответа Cloud.ru. Проверьте подключение. Автоповтора нет.", 502) from None


def list_models(key):
    rows = request(key).get("data")
    if not isinstance(rows, list):
        raise ChatError("Cloud.ru вернул неожиданный формат списка моделей.", 502)
    models = {}
    for item in rows:
        if not isinstance(item, dict):
            continue
        name = item.get("id")
        if not valid_model_id(name) or key in name:
            continue
        meta = item.get("metadata")
        meta = meta if isinstance(meta, dict) else {}
        endpoints = meta.get("endpoints")
        links = [str(x.get("path") or x.get("uri") or "").lower()
                 for x in endpoints if isinstance(x, dict)] if isinstance(endpoints, list) else []
        if any(links) and not any("chat/completions" in link for link in links):
            continue
        if not any(links) and any(t in (name + " " + str(meta.get("type"))).lower()
                                  for t in ("embedding", "rerank", "whisper", "text-to-image", "text-to-speech")):
            continue
        models[name] = {"id": name, "billable": meta.get("is_billable") if isinstance(meta.get("is_billable"), bool) else None}
    if not models:
        raise ChatError("В каталоге не найдено моделей для чата.", 502)
    return sorted(models.values(), key=lambda row: row["id"].lower())


def complete(key, model, messages):
    response = request(key, {"model": model, "messages": messages, "stream": False})
    try:
        choice = response["choices"][0]
        if not isinstance(choice, dict) or choice.get("finish_reason") != "stop":
            raise ChatError("Cloud.ru не подтвердил завершение текста. Неполный ответ не сохранён; автоповтора нет.",502)
        text = choice["message"]["content"]
    except (TypeError, IndexError, KeyError):
        text = None
    if not isinstance(text, str) or not text.strip() or len(text) > _MAX_TEXT:
        raise ChatError("Модель не вернула текст. Проверьте выбранную модель.", 502)
    return text.strip().replace(key, "[ключ скрыт]")


def complete_stream(key, model, messages, emit):
    """One explicit provider request. emit sees only safe visible deltas, never reasoning."""
    return request(key, {"model": model, "messages": messages, "stream": True}, stream_emit=emit)
