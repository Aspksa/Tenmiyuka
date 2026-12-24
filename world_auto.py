"""One visible, bounded public research plan. Never chooses a paid API or sends chat history."""
from __future__ import annotations
import re
from urllib.parse import urlsplit

import world_providers
import world_feeds
from cloudru import ChatError

CATEGORIES=('auto','general','news','social','forum','code','science','products','images','video')
LANGUAGES=('ru','en','zh-CN')
_RULES=(('news',r'\b(?:новост\w*|новсот\w*|новст\w*|новос[тд]\w*|свеж\w+ событи\w*|news|headlines)\b|新闻'),
        ('social',r'\b(?:вк|вконтакте|телеграм\w*|telegram|vk|соцсет\w*)\b'),
        ('forum',r'\b(?:форум\w*|отзыв\w*|обсужден\w*|reddit|forum|stackoverflow)\b'),
        ('code',r'\b(?:github|gitlab|гитхаб\w*|репозитор\w*|документаци\w*|исходник\w*|source code)\b'),
        ('science',r'\b(?:научн\w*|исследован\w*|публикаци\w+ учен\w*|paper|research|doi)\b'),
        ('products',r'\b(?:купить|цен[ауы]|стоимост\w*|товар\w*|магазин\w*|price|shopping)\b'),
        ('images',r'\b(?:картинк\w*|фото\w*|изображени\w*|image|photo)\b'),
        ('video',r'\b(?:видео\w*|ролик\w*|video|youtube)\b'))
_CITY={'владивосток':'Vladivostok','владивостока':'Vladivostok','владивостоке':'Vladivostok','владивостоку':'Vladivostok','артём':'Artyom','артем':'Artyom','уссурийск':'Ussuriysk','хабаровск':'Khabarovsk','москва':'Moscow','москвы':'Moscow','москве':'Moscow','россия':'Russia','россии':'Russia','китай':'China','китая':'China'}


def make_plan(body, raw, *, endpoint, query_check, now):
    query=query_check(body.get('query',raw)); lang=body.get('language','ru'); cat=body.get('category','auto')
    from world_research import _host, _safe_url
    site=body.get('site',''); city=body.get('city',''); feed=body.get('feedUrl','')
    if not all(isinstance(v,str) for v in (site,city,feed)):raise ChatError('Проверьте область поиска.')
    site=site.strip().lower();city=city.strip()
    # Do not silently drop malformed user restrictions or broaden to another domain.
    scope=re.search(r'(?:^|\s)(?:site:|на сайте\s+)([^\s]+)',query,re.I)
    if scope:
        supplied=scope[1].rstrip('?!,').lower()
        if site and site!=supplied:raise ChatError('Выберите один сайт.')
        site=supplied
    if site:
        if not _host(site):raise ChatError('Нужен один открытый домен, без пути или порта.')
        query_check(site)
    if city:
        if not re.fullmatch(r"[^\W\d_]+(?:[ -][^\W\d_]+){0,4}",city) or not 2<=len(city)<=60:raise ChatError('Укажите только название города.')
        query_check(city)
    if feed and (_safe_url(feed)!=feed or urlsplit(feed).query):raise ChatError('RSS: нужна точная открытая HTTPS-ссылка без параметров.')
    if lang not in LANGUAGES or cat not in CATEGORIES:raise ChatError('Проверьте тему и язык поиска.')
    if cat=='auto':cat=next((key for key,pattern in _RULES if re.search(pattern,query,re.I)),'general')
    # Only remove question scaffolding (not named entities). No silent correction of proper names.
    seed=re.sub(r'^(?:пожалуйста[, ]+)?(?:найди|наиди|поищи|поиши|посмотри|проверь|погугли)(?:\s+в (?:интернете|сети))?\s*','',query,flags=re.I).strip(' ?!.,') or query
    if scope:seed=re.sub(r'(?:^|\s)(?:site:|на сайте\s+)[^\s]+',' ',seed,flags=re.I).strip()
    if city and city.casefold() not in seed.casefold():seed=(seed+' '+city).strip()
    span='day' if re.search(r'\b(?:сегодня|за сутки|today)\b',seed,re.I) else 'month' if re.search(r'\b(?:за месяц|this month)\b',seed,re.I) else ''
    if cat=='news':
        seed=re.sub(r'^\s*(?:(?:каки[ея]|какая|какие|что за|свежие|последние|сегодня|сейчас|сегодняшние)\s+)*(?:новос[тд](?:и|ей|ь|ии)|новсоти|новсти|news)\s*(?:в\s+|по\s+)?','',seed,flags=re.I)
        seed=re.sub(r'\s*(?:за сегодня|на сегодня|сегодня|за сутки|за месяц|today)\s*$','',seed,flags=re.I).strip(' ?!.,') or query
    seed=query_check(seed if len(seed)>=2 else query)
    steps=[];warnings=[]
    wiki={'ru':'wiki-ru','en':'wiki-en','zh-CN':'wiki-zh'}[lang]
    def add(provider,q,*,category='',domain='',language=lang,time_range='',conditional=False,note=''):
        q=query_check(q)
        dest=endpoint if provider=='searxng' else world_providers.PROVIDERS.get(provider) or world_feeds.FEEDS.get(provider) or 'https://'+provider[5:]+'.wikipedia.org/w/api.php'
        if provider=='selected-rss':dest=feed
        if not dest:return
        if len(steps)>=6:return
        item=dict(provider=provider,destination=dest,query=q,language=language,category=category,timeRange=time_range,domain=domain,conditional=conditional,note=note)
        if provider in world_feeds.FEEDS or provider=='selected-rss':item['parameters']={}
        elif provider in world_providers.PROVIDERS:
            item['parameters']=world_providers.build_params(provider,q,now,language,time_range)
        elif provider=='searxng':
            item['parameters']=dict(q=q,format='json',safesearch=1,language=language,**({'categories':category} if category else {}),**({'time_range':time_range} if time_range else {}))
        else:item['parameters']=dict(action='query',format='json',formatversion=2,generator='search',gsrsearch=q,gsrlimit=5,gsrnamespace=0,prop='extracts|revisions',exintro=1,explaintext=1,exchars=650,exlimit=5,rvprop='timestamp')
        if item not in steps:steps.append(item)
    def sx(q,category='',domain='',time_range='',conditional=False,note=''):
        add('searxng',q,category=category,domain=domain,time_range=time_range,conditional=conditional,note=note)
    def domain_search(host):
        q='site:'+host+' '+seed
        if len(q)<=200:sx(q,domain=host,note='Только открытые страницы, попавшие в поисковый индекс.')
    if endpoint:
        warnings.append('SearXNG передаёт запрос включённым у владельца поисковым системам; их состав, тарифы и полнота не контролируются Тэнмиюкой.')
    else:
        warnings.append('Для общего веб-поиска, ВК, Telegram, магазинов и YouTube укажи свой SearXNG с JSON. Без него доступны только открытые специализированные каталоги.')
    # A same-host advertised RSS URL may be offered after reading a selected page.
    # Choosing it creates a fresh exact preview, never a background subscription.
    if not site and not feed and endpoint and cat in ('code','news','general','science') and re.search(r'\b(?:документац\w*|релиз\w*|первоисточник\w*|официальн\w*|release|official|documentation)\b',seed,re.I):
        from world_research import _PROJECT_DOCS
        origin=next((domains[0] for pattern,domains in _PROJECT_DOCS if re.search(pattern,seed,re.I)),None)
        if origin:domain_search(origin)
    if feed:
        host=urlsplit(feed).hostname
        if site and host!=site and not host.endswith('.'+site):raise ChatError('Лента не принадлежит выбранному сайту.')
        add('selected-rss',seed,domain=host,time_range=span or 'day',note='Выбранная RSS-лента; запрос фильтруется на ПК и в ленту не отправляется.')
    if feed:
        pass  # The explicitly chosen feed is the whole scope.
    elif site:
        domain_search(site)
        # Without a general web engine the directly supported subset is explicit.
        for key,dest in world_feeds.FEEDS.items():
            h=urlsplit(dest).hostname
            if (h==site or h.endswith('.'+site)) and dest!=feed:
                add(key,seed,domain=site,time_range=span or 'day',note='Прямая публичная RSS-лента на выбранном сайте.')
        if site=='github.com':
            add('github',seed,domain=site,time_range=span,note='Только открытые карточки репозиториев.')
        if site in ('ru.wikipedia.org','en.wikipedia.org','zh.wikipedia.org'):
            add('wiki-'+site.split('.')[0],seed,domain=site,note='Поиск на указанном языковом сайте Wikipedia.')
        if not steps:warnings.append('Без SearXNG этот сайт недоступен. Поиск не расширен на другие сайты.')
    elif cat=='news':
        sx(seed,'news',time_range=span or 'day')
        if re.search(r'\b(?:владивосток\w*|приморь\w*|приморск\w+ край)\b',seed,re.I):
            add('vlnews',seed,time_range=span or 'day',note='Новости VL.ru: открытая лента города, фильтрация на ПК. Поисковый текст не передаётся.')
            add('deita',seed,time_range=span or 'day',note='DEITA.RU: открытая лента, на ПК отбираются упоминания Владивостока. Текст запроса не передаётся.')
        if re.search(r'\b(?:asteroids?|астероид\w*|cneos)\b',seed,re.I):
            add('cneos',seed,time_range=span or 'day',note='Официальная лента CNEOS/JPL NASA об астероидах, на английском. Поисковый текст не отправляется.')
        translated=' '.join(_CITY.get(w.casefold(),w) for w in seed.split())
        add('gdelt',translated,time_range=span or 'day',note='Индекс мировых СМИ, не вся местная пресса; GDELT ищет английские переводы, даты публикации могут отсутствовать.')
        sx(seed,'',time_range=span or 'day',conditional=True,note='Резервная выдача только если первых источников мало.')
    elif cat=='social':
        for host in ('vk.ru','vk.com','t.me'):domain_search(host)
        warnings.append('Личные переписки, закрытые группы, непросканированные публикации и прямой API соцсетей недоступны.')
    elif cat=='forum':
        sx(seed);domain_search('reddit.com')
        if lang!='zh-CN':add('stackexchange',seed,note='Только публичные вопросы Stack Overflow, не подтверждённые ответы.')
    elif cat=='code':
        sx(seed);add('github',seed,time_range=span,note='Поиск публичных репозиториев и метаданных, не содержимого файлов.')
        if lang!='zh-CN':add('stackexchange',seed,conditional=True,note='Резерв: публичные вопросы, не ответы.')
    elif cat=='science':
        sx(seed,'science',time_range=span);add('crossref',seed,time_range=span,note='DOI и библиографические метаданные; полный текст может быть недоступен.')
        sx(seed,'',conditional=True)
    elif cat=='products':
        sx(seed,'general');sx(seed+' цена' if lang=='ru' and len(seed)<=195 else seed,'',conditional=True)
        warnings.append('Цены только из видимых публичных выдержек; наличие, регион и продавец требуют проверки. Покупки не выполняются.')
    elif cat in ('images','video'):
        sx(seed,'images' if cat=='images' else 'videos')
        # Commons query syntax supports filetype only if in the published adapter.
        if cat=='images':add('commons',seed,note='Метаданные открытых изображений; медиафайлы не загружаются.')
        elif len(seed)<=184:add('commons','filetype:video '+seed,note='Открытые видео Commons: только карточки файлов, не воспроизведение.')
        warnings.append('Ссылки на медиа; автоматического скачивания и скрытого открытия страниц нет.')
    else:
        sx(seed,'general');add(wiki,seed,note='Энциклопедия не заменяет свежие новости.')
        sx(seed+' источники' if lang=='ru' and len(seed)<=188 else seed,'',conditional=True)
    if not steps:warnings.append('Для этого направления нужен адрес SearXNG. Сейчас отправлять запрос некуда.')
    if city:
        for step in steps:step['city']=city
    return dict(query=query,seed=seed,scope=dict(site=site,city=city,feedUrl=feed),category=cat,language=lang,steps=steps,warnings=warnings,asOf=now)


def matching(row,step):
    host=urlsplit(row['url']).hostname or ''
    domain=step['domain']
    if domain and host!=domain and not host.endswith('.'+domain):return False
    city=step.get('city','').casefold().replace('ё','е')
    if not city:return True
    hay=(row.get('title','')+' '+row.get('excerpt','')).casefold().replace('ё','е')
    forms={city,*[w.casefold().replace('ё','е') for w,e in _CITY.items() if e==_CITY.get(city,'-')]}
    if city in _CITY:forms.add(_CITY[city].casefold())
    return any(re.search(r'(?<!\w)'+re.escape(word)+r'(?!\w)',hay) for word in forms)
