"""Internet 4.0: drive the loopback HTTP chat API with controlled public services."""
import copy
from datetime import datetime, timezone
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError

import test_chat
import world_paths as paths
import world_research as wr

class DeepPublicRoutes(TestCase):
    api=test_chat.ChatTests.api
    def setUp(self):
        test_chat.ChatTests.setUp(self)
        self.api('world-settings',provider='searxng',endpoint='https://search.example.org',confirmed=True)
    def preview(self,q,**extra):return self.api('world-auto-preview',text=q,query=q,model='test/model',conversationId='',**extra)
    def go(self,preview):return self.api('world-auto-search',plan=preview['plan'],previewDigest=preview['previewDigest'],confirmed=True)
    def rejects(self,code,fn,*args,**kw):
        with self.assertRaises(HTTPError) as e:fn(*args,**kw)
        self.assertEqual(e.exception.code,code);e.exception.close()
    def test_domain_city_source_order_and_manual_evidence_driven_followup(self):
        q='новости Python'; net=patch.object(wr,'_fetch_json',return_value={'results':[
            {'title':'Python 3.14: Владивосток открыл выставку','url':'https://news.example.org/a','content':'Открытие состоялось 21 декабря 2026 года. Подробный отчёт предоставлен редакцией.'},
            {'title':'Python 3.14: Владивосток','url':'https://elsewhere.org/b','content':'Владивосток'},
            {'title':'Python 3.14: Москва','url':'https://news.example.org/c','content':'Москва'}]})
        with net as requests:
            p=self.preview(q,site='news.example.org',city='Владивосток')
            self.assertFalse(requests.called);self.assertEqual(len(p['plan']['steps']),1)
            r=self.go(p);self.assertEqual(len(r['results']),1)
            self.assertEqual(requests.call_args.args[1]['q'],'site:news.example.org Python Владивосток')
            nav=r['researchNavigation'];self.assertEqual(nav['events'][0]['date'],'2026-12-21')
            self.assertEqual(nav['events'][0]['sourceId'],r['results'][0]['id'])
            self.assertEqual(nav['freshness']['undated'],1)
            self.assertIn('3.14',nav['followUps'][0]['query']);self.assertEqual(requests.call_count,1)
            self.preview(nav['followUps'][0]['query']);self.assertEqual(requests.call_count,1)
            self.assertEqual(self.preview('документация Python')['plan']['steps'][0]['domain'],'docs.python.org')
            self.rejects(400,self.preview,'общая тема',site='example.org:443')
            self.rejects(400,self.preview,'новости на сайте example.org',site='other.org')
            self.assertEqual(requests.call_count,1)
    def test_safe_feed_discovery_single_selected_get_and_tamper(self):
        q='Новости выставки'
        with patch.object(wr,'_fetch_json',return_value={'results':[{'title':'Выставки','url':'https://news.example.org/city','content':'Местная открытая страница о новой выставке.'}]}):
            r=self.go(self.preview(q,site='news.example.org'));row=r['results'][0]
        html='<html><head><link rel="alternate" type="application/rss+xml" href="/rss.xml"><link rel="alternate" type="application/rss+xml" href="//other.org/rss.xml"></head><article><p>Достаточно длинный текст открытой статьи для отдельного чтения.</p></article></html>'
        rss='https://news.example.org/rss.xml';stamp=datetime.now(timezone.utc).isoformat()
        with patch.object(wr,'_page_bytes',return_value=html) as html_get,patch.object(wr,'_fetch_rss',return_value=f'<rss><channel><item><title>Выставки сегодня</title><link>https://news.example.org/item</link><pubDate>{stamp}</pubDate></item></channel></rss>'.encode()) as rss_get:
            out=self.api('world-read',researchId=r['researchId'],sourceId=row['id'],url=row['url'],confirmed=True,deep=True)
            self.assertEqual(out['results'][0]['feedCandidates'],[rss]);self.assertEqual(html_get.call_count,1);self.assertFalse(rss_get.called)
            p=self.preview(q,feedUrl=rss);self.assertEqual(len(p['plan']['steps']),1);self.assertEqual(p['plan']['steps'][0]['parameters'],{})
            wrong=copy.deepcopy(p);wrong['plan']['scope']['feedUrl']='https://evil.org/rss.xml';self.rejects(409,self.go,wrong);self.assertFalse(rss_get.called)
            for url in ('http://news.example.org/rss','https://127.0.0.1/rss','https://news.example.org/rss?token=xx'):
                self.rejects(400,self.preview,q,feedUrl=url)
            p=self.preview(q,feedUrl=rss);out=self.go(p);self.assertEqual(len(out['results']),1);rss_get.assert_called_once_with(rss,selected=True)
    def test_duplicate_sources_never_suppress_free_fallback_and_revisions_not_events(self):
        base=dict(title='Открыт новый большой городской центр',excerpt='Одинаковые слова полного сообщения о городском центре в трёх разных публикациях.',dateKind='revision',sourceDate='2026-12-15',sourceProvider='searxng')
        rows=[dict(base,id=str(i),publisher=f'p{i}.org',url=f'https://p{i}.org/news') for i in range(3)]
        self.assertFalse(paths.enough(rows));nav=paths.navigate(rows,dict(query='Новости центра',language='ru',steps=[dict(timeRange='day')]),'2026-12-24T00:00:00Z')
        self.assertEqual(len(nav['storyGroups']),1);self.assertEqual(nav['storyGroups'][0]['sourceIds'],['0','1','2']);self.assertEqual(nav['timeline'],[])
        self.assertEqual(nav['freshness']['revisionOnly'],3)
        rows[0]['excerpt']='Открытие не состоялось 20 декабря 2026 года.'
        self.assertEqual(paths.navigate(rows,dict(query='центр',language='ru'), '2026-12-24T00:00:00Z')['events'],[])
