"""Explicit, bounded connectivity diagnostics. Never examines chat, files or Cloud.ru."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import socket
import ssl
from time import monotonic
from urllib.parse import urlsplit

import world_research as wr
import world_providers
import world_feeds
from cloudru import ChatError
from local_retrieval import _private

_PROBES = {
    "wiki-ru": ("Wikipedia RU", "Солнце", "ru"),
    "wiki-en": ("Wikipedia EN", "Sun", "en"),
    "wiki-zh": ("Wikipedia 中文", "太阳", "zh-CN"),
    "github": ("GitHub", "python", "en"),
    "crossref": ("Crossref", "solar energy", "en"),
    "gdelt": ("GDELT", "Vladivostok", "en"),
    "stackexchange": ("Stack Exchange", "python", "en"),
    "commons": ("Wikimedia Commons", "Sun", "en"),
}
_NOTICE = ("Разовая проверка с этого компьютера: только указанные общедоступные адреса и тестовые строки. "
           "Ни переписка, ни ключи, ни Cloud.ru не используются. SearXNG проверяется только на соединение: "
           "это не подтверждает работу его подключённых поисковиков и не запускает платные движки.")


def _steps(world, secret):
    out=[]
    for ident,(label,q,lang) in _PROBES.items():
        dest=wr._PROVIDERS.get(ident) or world_providers.PROVIDERS[ident]
        if ident.startswith("wiki-"):
            params=dict(action="query",format="json",formatversion=2,generator="search",gsrsearch=q,gsrlimit=5,gsrnamespace=0,
                        prop="extracts|revisions",exintro=1,explaintext=1,exchars=650,exlimit=5,rvprop="timestamp")
        else:
            params=world_providers.build_params(ident,q,wr._now(),lang,"")
        out.append(dict(id=ident,label=label,url=dest,query=q,parameters=params,language=lang,
                        detail="GET · "+json.dumps(params,ensure_ascii=False,separators=(",",":"))))
    for ident,dest in world_feeds.FEEDS.items():
        # Keep the diagnostic bounded even if user-configured RSS feeds are later supported.
        if len(out)>=12:break
        out.append(dict(id=ident,label="RSS · "+urlsplit(dest).hostname,url=dest,detail="GET без поисковых параметров",parameters={}))
    endpoint=world._config()["endpoint"]
    if endpoint:
        out.append(dict(id="searxng",label="SearXNG",url=endpoint,detail="Только TCP/TLS; без поискового запроса",parameters={}))
    if any(_private(s["url"],secret) or (secret and secret in json.dumps(s,ensure_ascii=False)) for s in out):
        raise ChatError("Проверьте публичные адреса диагностики.",403)
    return out


def _searx_connection(url):
    u=urlsplit(url)
    if wr._endpoint(url)!=url:raise ChatError("Адрес изменился.",409)
    port=u.port or 443
    ip="127.0.0.1" if u.scheme=="http" else wr._resolve(u.hostname,port,3)
    with socket.create_connection((ip,port),timeout=4) as conn:
        if u.scheme=="https":
            with ssl.create_default_context().wrap_socket(conn,server_hostname=u.hostname):pass


def _probe(step, secret):
    start=monotonic(); ident=step["id"]; dest=step["url"]
    status="ok"
    try:
        if ident=="searxng":
            _searx_connection(dest)
            detail="Соединение установлено; поисковая выдача не проверялась."
            status="connection-only"
        elif ident in world_feeds.FEEDS:
            raw=wr._fetch_rss(dest)
            # Exercise the real parser; even zero matching stories is a valid response.
            world_feeds.local_news(ident,raw,"новости",wr._now(),"day",clean_text=wr._plain,
                                   safe_url=wr._safe_url,publisher=wr._publisher,secret=secret)
            detail="RSS получена и разобрана."
        else:
            def exact_fetch(url, params):
                if url!=dest or params!=step["parameters"]:raise ChatError("Параметры изменились.",409)
                obj=wr._fetch_json(url,params)
                if ident.startswith("wiki-") and not isinstance(obj.get("query",{}).get("pages") if isinstance(obj.get("query"),dict) else None,list):
                    raise ChatError("Неизвестный ответ энциклопедии.",502)
                return obj
            if ident.startswith("wiki-"):
                rows=wr._search(ident,dest,step["query"],wr._now(),secret,language=step["language"],fetch=exact_fetch)
            else:
                rows=world_providers.search(ident,step["query"],wr._now(),secret,fetch=exact_fetch,clean_text=wr._plain,
                    safe_url=wr._safe_url,publisher=wr._publisher,source_date=wr._source_date,language=step["language"])
            detail="Корректный ответ; карточек: "+str(len(rows))+"."
    except (ChatError,OSError,ValueError,TypeError):
        status="failed"
        detail="Не удалось проверить источник с этого компьютера. Возможны сеть, ограничение сервиса или формат ответа."
    return dict(id=ident,label=step["label"],url=dest,status=status,detail=detail,elapsedMs=round((monotonic()-start)*1000))


def handle(world, route, body, *, offline=False, safe=False, secret=None):
    if offline or safe:raise ChatError("Диагностика сети недоступна в автономном или резервном режиме.",403)
    if route=="world-diagnostic-preview":
        steps=_steps(world,secret)
        with world.lock:
            key=world._put(world.previews,("diagnostic",steps,world.generation),12)
        return dict(diagnosticId=key,expiresAt=(datetime.now(timezone.utc)+timedelta(seconds=wr._WINDOW)).isoformat(),
                    steps=steps,notice=_NOTICE)
    wr._approved(body.get("confirmed"))
    record=world._get(world.previews,body.get("diagnosticId"),True)
    if not isinstance(record,tuple) or len(record)!=3 or record[0]!="diagnostic" or record[2]!=world.generation:
        raise ChatError(wr._EXPIRED,409)
    steps=record[1]
    if steps!=_steps(world,secret):raise ChatError(wr._EXPIRED,409)
    if not world._inflight.acquire(blocking=False):raise ChatError("Дождитесь предыдущего поиска.",429)
    try:
        def run(step):
            with world.lock:
                if record[2]!=world.generation:
                    return dict(id=step["id"],label=step["label"],url=step["url"],status="skipped",detail="Настройки изменились.")
            return _probe(step,secret)
        # Two bounded workers, no automatic retry, no local history record.
        with ThreadPoolExecutor(max_workers=2) as pool:
            checks=list(pool.map(run,steps))
    finally:world._inflight.release()
    return dict(checks=checks,checkedAt=wr._now(),notice=_NOTICE)
