from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import datetime,timezone
import unittest
from unittest.mock import patch
import copy
from cloudru import ChatError
from storage import Database
import world_research as wr
import world_feeds as feeds
import world_monitor as monitor

class AutomaticResearch(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup);self.db=Database(Path(tmp.name));self.db.initialize();self.w=wr.WorldResearch(self.db)
    def preview(self,q,**extra):return self.w.handle('world-auto-preview',dict(text=q,query=q,model='test/model',conversationId='',**extra))
    def go(self,p,**extra):return self.w.handle('world-auto-search',dict(plan=p['plan'],previewDigest=p['previewDigest'],confirmed=True,**extra))
    def assert_error(self,status,f,*a,**kw):
        with self.assertRaises(ChatError) as err:f(*a,**kw)
        self.assertEqual(err.exception.status,status)
    def endpoint(self):self.w.handle('world-settings',dict(provider='searxng',endpoint='https://search.example.org',confirmed=True))
    def feed(self,provider):
        host='www.newsvl.ru' if provider=='vlnews' else 'deita.ru';stamp=datetime.now(timezone.utc).isoformat()
        return f'<rss><channel><item><title>Новости Владивостока</title><link>https://{host}/article/1</link><description>Открытая новость Владивостока: новая выставка.</description><pubDate>{stamp}</pubDate></item></channel></rss>'.encode()
    def test_actual_city_plan_preview_no_network_and_receipt(self):
        for query in ('Какая новости Владивосток?','какая новсти Владивосток','какие новсоти Владивостока'):
            with patch.object(wr,'_fetch_rss',side_effect=lambda u:self.feed('vlnews' if 'newsvl' in u else 'deita')) as rss,patch.object(wr,'_fetch_json',return_value={'articles':[]}) as net:
                p=self.preview(query);self.assertEqual(p['plan']['category'],'news');self.assertEqual([x['provider'] for x in p['plan']['steps']],['vlnews','deita','gdelt']);self.assertEqual(p['plan']['steps'][-1]['query'],'Vladivostok');self.assertEqual(p['plan']['steps'][0]['parameters'],{});self.assertFalse(rss.called);self.assertFalse(net.called)
                changed=copy.deepcopy(p);changed['plan']['steps'][0]['destination']='https://evil.example.com/rss';self.assert_error(409,self.go,changed);self.assertFalse(rss.called)
                p=self.preview(query);r=self.go(p);self.assertEqual(len(r['results']),2);self.assertEqual(rss.call_count,2);self.assertEqual(net.call_count,1);self.assertEqual(net.call_args.args[1]['query'],'Vladivostok sourcelang:rus');self.assertTrue(all(x['readable'] for x in r['results']));self.assertIn('insights',r)
                hid=monitor.record_auto(self.db,r);hist=monitor.handle(self.db,self.w,'world-history',{'historyId':hid},safe=False,offline=False)['entry'];self.assertFalse(hist['monitorable']);self.assertEqual(hist['sourceCount'],2)
                self.assert_error(409,self.go,p)
    def test_public_categories_and_conditional_fallback(self):
        self.endpoint()
        checks={'social':['searxng']*3,'forum':['searxng','searxng','stackexchange'],'code':['searxng','github','stackexchange'],'science':['searxng','crossref','searxng'],'products':['searxng','searxng'],'images':['searxng','commons'],'video':['searxng','commons'],'general':['searxng','wiki-ru','searxng']}
        with patch.object(wr,'_fetch_json') as n:
            for k,expected in checks.items():self.assertEqual([s['provider'] for s in self.preview('публичная тема',category=k)['plan']['steps']],expected)
            self.assertFalse(n.called)
        p=self.preview('сравнение цен',category='products')
        rows=[dict(title=f'Модель ABC {i}',url=f'https://{host}.example.org/x',content='Модель ABC — 123 руб.') for i,host in enumerate(('a','b','c'))]
        # Distinct publisher groups rather than subdomains; duplicate domains should not prove independence.
        for i,r in enumerate(rows):r['url']=f'https://example{i}.org/x'
        with patch.object(wr,'_fetch_json',return_value={'results':rows}) as n:
            r=self.go(p);self.assertEqual(n.call_count,1);self.assertEqual([a['status'] for a in r['attempts']],['ok','skipped'])
        p=self.preview('сравнение цен',category='products')
        with patch.object(wr,'_fetch_json',side_effect=[ChatError('Недоступно',502),{'results':rows}]) as n:
            r=self.go(p);self.assertEqual(n.call_count,2);self.assertEqual([a['status'] for a in r['attempts']],['failed','ok'])
        p=self.preview('публичная тема',category='social');self.w.handle('world-settings',dict(provider='searxng',endpoint='https://other.example.org',confirmed=True))
        with patch.object(wr,'_fetch_json') as n:self.assert_error(409,self.go,p);self.assertFalse(n.called)
    def test_selective_batch_read_and_stale_receipt(self):
        self.endpoint();p=self.preview('товар цена');rows=[dict(title='Товар A',url='https://example.org/a',content='Товар A — 123 руб.'),dict(title='Товар B',url='https://other.org/b',content='Товар B — 125 руб.')]
        with patch.object(wr,'_fetch_json',return_value={'results':rows}):r=self.go(p)
        selected=[dict(sourceId=x['id'],url=x['url']) for x in r['results']];wrong=copy.deepcopy(selected);wrong[1]['url']='https://bad.org/x'
        with patch.object(wr,'_article',side_effect=[('Текст открытой статьи, более подробный.',None),ChatError('Ошибка',502)]) as page:
            def read(refs):return self.w.handle('world-batch-read',dict(researchId=r['researchId'],sources=refs,confirmed=True,deep=True))
            self.assert_error(409,read,wrong);self.assertFalse(page.called)
            out=read(selected);self.assertEqual(page.call_count,2);self.assertEqual([x['status'] for x in out['readAttempts']],['ok','failed']);self.assertEqual(out['results'][0]['kind'],'page-extract');self.assert_error(409,read,selected)
    def test_xml_and_access_scope(self):
        def parse(b):return feeds.local_news('vlnews',b,'Владивосток',datetime.now(timezone.utc).isoformat(),'day',clean_text=wr._plain,safe_url=wr._safe_url,publisher=wr._publisher)
        self.assertEqual(len(parse(self.feed('vlnews'))),1);self.assertEqual(parse(self.feed('deita')),[])
        self.assert_error(502,parse,b'<!DOCTYPE rss [<!ENTITY x SYSTEM "file:///etc/passwd">]><rss><channel>&x;</channel></rss>')
        self.assert_error(400,self.preview,'my password place')
        self.assert_error(403,self.w.handle,'world-auto-preview',{'text':'общий вопрос'},offline=True)
        self.assertFalse(self.preview('цены магазин')['plan']['steps'])
if __name__=='__main__':unittest.main()
