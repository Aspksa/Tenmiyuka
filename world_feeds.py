"""Published local RSS feeds, fetched once with consent. Search terms never leave the PC."""
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
import re
import secrets
import xml.etree.ElementTree as ET
from urllib.parse import urlsplit, urljoin
from html.parser import HTMLParser
from cloudru import ChatError

FEEDS={'vlnews':'https://www.newsvl.ru/rss/','deita':'https://deita.ru/export/rss.xml','cneos':'https://cneos.jpl.nasa.gov/feed/news.xml'}


class _Candidates(HTMLParser):
    def __init__(self,url,safe_url,secret):
        super().__init__(convert_charrefs=True)
        self.url=url;self.safe_url=safe_url;self.secret=secret;self.urls=[]
    def handle_starttag(self,tag,attrs):
        if tag!='link' or len(self.urls)>=3:return
        a=dict(attrs)
        if 'alternate' not in (a.get('rel') or '').lower().split() or (a.get('type') or '').lower().split(';')[0].strip()!='application/rss+xml':return
        href=a.get('href')
        if not isinstance(href,str) or not href or len(href)>1200:return
        try:url=self.safe_url(urljoin(self.url,href),self.secret)
        except ValueError:return
        if url and urlsplit(url).hostname==urlsplit(self.url).hostname and url not in self.urls:self.urls.append(url)


def candidates(html,url,safe_url,secret=None):
    """Only inspect already approved page bytes. No requests, script execution or <base>."""
    parser=_Candidates(url,safe_url,secret)
    try:parser.feed(html);parser.close()
    except (ValueError,AssertionError):return []
    return parser.urls


def local_news(provider,xml,query,accessed,span,*,clean_text,safe_url,publisher,secret=None,selected_url=None):
    dest=FEEDS.get(provider)
    if provider=='selected-rss' and isinstance(selected_url,str) and safe_url(selected_url,secret)==selected_url:dest=selected_url
    if not dest or not isinstance(xml,bytes) or len(xml)>768*1024:raise ChatError('Неподдерживаемая RSS-лента.',502)
    # Only ASCII-compatible XML encodings, no DTD or entity declarations.
    if b'\x00' in xml or re.search(br'<!\s*(?:DOCTYPE|ENTITY)',xml,re.I):raise ChatError('Необрабатываемая RSS-лента.',502)
    try:root=ET.fromstring(xml)
    except (ET.ParseError,LookupError,ValueError):raise ChatError('Некорректная RSS-лента.',502) from None
    if root.tag!='rss' or root.find('channel') is None:raise ChatError('Неподдерживаемая RSS-лента.',502)
    now=datetime.fromisoformat(accessed.replace('Z','+00:00'))
    cutoff=now-timedelta(days=30 if span=='month' else 1)
    words=re.findall(r'[^\W\d_]{3,}',query.casefold())
    # City-wide request: use precisely the city publication's recent headlines.
    # DEITA regional feed additionally filters for literal location mentions.
    location_words={'владивосток','владивостока','владивостоке','приморье','приморья','приморском','крае','край'}
    filtered=[w for w in words if w not in location_words]
    if provider=='cneos':
        # The feed is English and already topical. Translate only this finite,
        # explicit local topic vocabulary; never promise search of full articles.
        filtered=[{'астероиды':'asteroid','астероид':'asteroid','астероидов':'asteroid'}.get(w,w) for w in filtered if w not in ('cneos','наса','nasa')]
    seen=set();rows=[]
    for i,node in enumerate(root.findall('./channel/item')[:100]):
        title=clean_text(node.findtext('title'),180,secret);desc=clean_text(node.findtext('description'),280,secret)
        link=safe_url((node.findtext('link') or '').strip(),secret)
        if not title or not link or link in seen:continue
        host=urlsplit(link).hostname
        expected=urlsplit(dest).hostname
        if host!=expected:continue
        raw=(node.findtext('pubDate') or '').strip()
        try:
            try:t=datetime.fromisoformat(raw.replace('Z','+00:00'))
            except ValueError:t=parsedate_to_datetime(raw)
            if t.tzinfo is None:continue
            t=t.astimezone(timezone.utc)
        except (ValueError,TypeError,OverflowError):continue
        if not cutoff<=t<=now+timedelta(minutes=5):continue
        hay=(title+' '+desc).casefold()
        if filtered and not all(w in hay for w in filtered):continue
        if provider=='deita' and any(w.startswith('владивосток') for w in words) and 'владивосток' not in hay:continue
        if desc: excerpt=desc
        else:excerpt='Заголовок из опубликованной RSS-ленты; статья не читалась.'
        rows.append(dict(id=secrets.token_hex(8),title=title,url=link,publisher=publisher(link),excerpt=excerpt,kind='search-snippet',dateKind='reported-publication',sourceDate=t.isoformat(timespec='seconds'),accessedAt=accessed));seen.add(link)
        if len(rows)>=5:break
    return rows
