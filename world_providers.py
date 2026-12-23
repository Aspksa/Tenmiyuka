"""Public search only. Transport, excerpt sanitizer and URL policy come from WorldResearch.

References: docs.github.com/rest/search/search, api.crossref.org/swagger-ui/,
blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/, api.stackexchange.com/docs/advanced-search,
mediawiki.org/wiki/API:Search. No keys, page fetch, remote images, answer bodies or fallback.
"""
from datetime import date, datetime, timedelta, timezone
import re
import secrets
import threading
import time
from urllib.parse import quote

from cloudru import ChatError
from local_retrieval import _private

PROVIDERS = {
    'github': 'https://api.github.com/search/repositories',
    'crossref': 'https://api.crossref.org/works',
    'gdelt': 'https://api.gdeltproject.org/api/v2/doc/doc',
    'stackexchange': 'https://api.stackexchange.com/2.3/search/advanced',
    'commons': 'https://commons.wikimedia.org/w/api.php',
}
_STACK_LOCK = threading.Lock()
_stack_resume = 0


def build_params(provider, query, accessed, language=None, time_range=''):
    """The actual wire parameters; contains only user-approved public query and scope."""
    span = time_range
    if provider not in PROVIDERS or language not in (None, '', 'en', 'ru', 'zh-CN') or span not in ('', 'day', 'month', 'year'):
        raise ChatError('Неподдерживаемые параметры поиска.')
    when = None
    if span:
        when = datetime.fromisoformat(accessed.replace('Z', '+00:00')).astimezone(timezone.utc)
        when -= timedelta(days={'day': 1, 'month': 30, 'year': 365}[span])
    if provider == 'github':
        return dict(q=query + (f' pushed:>={when.date()}' if when else ''), per_page=5)
    if provider == 'crossref':
        p = {'query.bibliographic': query, 'rows': 5, 'select': 'DOI,title,abstract,publisher,container-title,type,published'}
        if when:
            p['filter'] = f'from-pub-date:{when.date()}'
        return p
    if provider == 'gdelt':
        if span == 'year':
            raise ChatError('Годовой диапазон не поддерживается этим адаптером GDELT.')
        langs = {'en': 'eng', 'ru': 'rus', 'zh-CN': 'chi'}
        p = dict(query=query + ((' sourcelang:' + langs[language]) if language else ''),
                 mode='ArtList', format='json', maxrecords=5)
        if span:
            p['timespan'] = {'month': '30d', 'day': '1d'}[span]
        return p
    if provider == 'stackexchange':
        if language == 'zh-CN':
            raise ChatError('Поддерживаются только Stack Overflow и Stack Overflow на русском.')
        p = dict(site='ru.stackoverflow' if language == 'ru' else 'stackoverflow',
                 q=query, sort='relevance', pagesize=5)
        if when:
            p['fromdate'] = int(when.timestamp())
        return p
    if span:
        raise ChatError('Поиск файлов Commons не ограничивается периодом.')
    return dict(action='query', list='search', srnamespace=6, srsearch=query,
                srprop='snippet|timestamp', srlimit=5, format='json', formatversion=2)


def _pubdate(raw):
    parts = raw.get('date-parts') if isinstance(raw, dict) else None
    if isinstance(parts, list) and parts and isinstance(parts[0], list):
        values = parts[0]
        if len(values) == 3 and all(type(x) is int for x in values):
            try:
                return date(*values).isoformat()
            except ValueError:
                pass
    return None  # year-only records do not mean January 1st


def _fields(provider, r, plain, lang, query):
    if provider == 'github':
        name = r.get('full_name')
        if (r.get('private') is not False or not isinstance(name, str) or
                not re.fullmatch(r'[A-Za-z0-9-]+/[A-Za-z0-9_.-]+', name) or
                r.get('html_url') != 'https://github.com/' + name):
            return
        return name, r['html_url'], plain(r.get('description')) or 'Карточка репозитория без описания.', r.get('pushed_at'), 'revision'
    if provider == 'crossref':
        doi = r.get('DOI')
        if not isinstance(doi, str) or not re.fullmatch(r'10\.[0-9]{4,9}/[^\s]+', doi, flags=re.ASCII):
            return
        title = r.get('title')
        if not isinstance(title, list) or not title:
            return
        desc = plain(r.get('abstract'))
        if not desc:
            journal = r.get('container-title')
            desc = '; '.join(x for x in (
                plain(journal[0]) if isinstance(journal, list) and journal else '',
                plain(r.get('publisher')), plain(r.get('type'))) if x)
            desc = ('Метаданные: ' + desc) if desc else 'Запись DOI без аннотации.'
        return title[0], 'https://doi.org/' + quote(doi, safe='/().-_'), desc, _pubdate(r.get('published')), 'reported-publication'
    if provider == 'gdelt':
        # DOC ArtList returns article URL/title, not full text. seendate is first seen.
        return r.get('title'), r.get('url'), 'Заголовок в индексе GDELT; текст статьи не получен.', None, 'unknown'
    if provider == 'stackexchange':
        url = r.get('link')
        host = 'ru.stackoverflow.com' if lang == 'ru' else 'stackoverflow.com'
        if not isinstance(url, str) or not re.match(r'^https://' + re.escape(host) + r'/questions/[1-9][0-9]*(?:/|$)', url):
            return
        ts = r.get('creation_date')
        stamp = datetime.fromtimestamp(ts, timezone.utc).isoformat() if type(ts) is int and 0 < ts < 4102444800 else None
        tags = r.get('tags')
        tags = [plain(t) for t in tags[:5]] if isinstance(tags, list) else []
        desc = 'Метки вопроса: ' + ', '.join(filter(None, tags)) if any(tags) else 'Вопрос Stack Overflow; ответы не получены.'
        return r.get('title'), url, desc, stamp, 'reported-publication'
    title = r.get('title')
    video = re.search(r'(?:^|\s)filetype:video(?:\s|$)', query, re.I) is not None
    extensions = r'(?:webm|ogv|mp4|mpeg|mpg|mov)' if video else r'(?:png|jpe?g|gif|webp|svg|tiff?|avif)'
    if r.get('ns') != 6 or not isinstance(title, str) or not re.fullmatch(
            r'File:[^\r\n/\\]+\.' + extensions, title, re.I):
        return
    return (title, 'https://commons.wikimedia.org/wiki/' + quote(title.replace(' ', '_'), safe=':()_-'),
            plain(r.get('snippet')) or 'Карточка файла; сам файл и условия лицензии не загружены.',
            r.get('timestamp'), 'revision')


def search(provider, query, accessed, secret, *, fetch, clean_text, safe_url, publisher, source_date,
           language='ru', time_range=''):
    """One exact GET, at most five local normalized records. Check a provider error even on HTTP 200."""
    global _stack_resume
    if (provider not in PROVIDERS or language not in (None, '', 'en', 'ru', 'zh-CN')
            or time_range not in ('', 'day', 'month', 'year') or not isinstance(query, str)
            or not 2 <= len(query.strip()) <= 200 or _private(query, secret)
            or re.search(r'[\r\n\t\\]|://|\b[A-Za-z]:|file:|(?:^|\s)(?:~/|/(?:home|Users|mnt|tmp|etc|var)/)', query, re.I)):
        raise ChatError('Нужен проверенный публичный запрос и поддерживаемые параметры поиска.')
    p = build_params(provider, query, accessed, language, time_range)
    if provider == 'stackexchange':
        with _STACK_LOCK:
            if _stack_resume > time.monotonic():
                raise ChatError('Stack Exchange попросил сделать паузу. Запрос не отправлен.', 429)
    data = fetch(PROVIDERS[provider], p)
    if not isinstance(data, dict):
        raise ChatError('Неподдерживаемая структура ответа поиска.', 502)
    if provider == 'stackexchange' and type(data.get('backoff')) is int and data['backoff'] > 0:
        with _STACK_LOCK:
            _stack_resume = max(_stack_resume, time.monotonic() + min(data['backoff'], 86400))
    if ('error' in data or 'error_id' in data or data.get('status') == 'failed' or
            (provider == 'github' and data.get('incomplete_results') is True)):
        raise ChatError('Источник не завершил поиск. Запрос не повторялся.', 502)
    if provider == 'crossref':
        section = data.get('message')
        rows = section.get('items') if isinstance(section, dict) and data.get('status') == 'ok' else None
    elif provider == 'commons':
        section = data.get('query')
        rows = section.get('search') if isinstance(section, dict) else None
    else:
        rows = data.get('articles' if provider == 'gdelt' else 'items')
    if not isinstance(rows, list):
        raise ChatError('Неподдерживаемая структура результатов поиска.', 502)
    found, seen = [], set()
    for r in rows[:20]:
        if not isinstance(r, dict):
            continue
        def plain(value):
            return clean_text(value, 650, secret)
        fields = _fields(provider, r, plain, language, query)
        if not fields:
            continue
        raw_title, raw_url, desc, raw_date, date_kind = fields
        title = clean_text(raw_title, 180, secret)
        url = safe_url(raw_url, secret)
        if not title or not url or url in seen:
            continue
        stamp = source_date(raw_date)
        found.append(dict(id=secrets.token_hex(8), title=title, url=url, publisher=publisher(url),
                          excerpt=desc[:650], kind='search-snippet', sourceDate=stamp,
                          dateKind=date_kind if stamp else 'unknown', accessedAt=accessed))
        seen.add(url)
        if len(found) == 5:
            break
    return found
