"""Cloud.ru Foundation Models adapter and per-user Windows secret storage."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import http.client
import json
import os
from pathlib import Path
import tempfile
import urllib.error
import urllib.request


class ChatError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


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


def request(key, payload=None):
    url = "https://foundation-models.api.cloud.ru/v1/"
    url += "models" if payload is None else "chat/completions"
    headers = {"Authorization": "Bearer " + key, "Accept": "application/json"}
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers)
    try:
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
        reason = {
            401: "Cloud.ru отклонил ключ. Проверьте Key Secret и срок действия.",
            403: "Нет доступа к ресурсу Cloud.ru. Проверьте права ключа.",
            402: "Проверьте баланс и бюджет Cloud.ru.",
            429: "Достигнут лимит Cloud.ru. Повторите позже.",
            400: "Cloud.ru отклонил запрос. Уменьшите контекст или смените модель.",
            404: "Модель недоступна. Обновите список моделей.",
        }.get(error.code, f"Ошибка Cloud.ru (HTTP {error.code}).")
        raise ChatError(reason, 502) from None
    except (OSError, http.client.HTTPException, ValueError):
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
        if not isinstance(name, str) or not name.strip() or len(name) > 300 or key in name:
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
        text = response["choices"][0]["message"]["content"]
    except (TypeError, IndexError, KeyError):
        text = None
    if not isinstance(text, str) or not text.strip():
        raise ChatError("Модель не вернула текст. Проверьте выбранную модель.", 502)
    return text.strip().replace(key, "[ключ скрыт]")
