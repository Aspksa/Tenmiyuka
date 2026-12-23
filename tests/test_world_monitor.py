"""Public-history/standing-consent contracts. Network is mocked at the HTTP
adapter including the test that exercises the real localhost server worker."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import threading
import time
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError

import main
import test_chat
import world_monitor as mon
import world_research as wr
from storage import Database

T=datetime(2030,3,7,9,tzinfo=timezone(timedelta(hours=10)))
PRIV='Локальный скрытый черновик обсуждения'
ENTRY=dict(id='for-test',title='Aurora',excerpt='Одна строка учебных данных.',publisher='wikipedia.org',url='https://ru.wikipedia.org/wiki/Aurora',kind='page-extract',sourceDate=None,dateKind='unknown',accessedAt='2030-01-02')
def sample(q='Северное сияние',**kw):
    return dict(dict(query=q,provider='wiki-ru',destination='https://ru.wikipedia.org/w/api.php',results=[dict(ENTRY)],
                     checkedAt=T.isoformat()),**kw)

class Monitoring(TestCase):
    def setUp(self):
        f=tempfile.TemporaryDirectory();self.addCleanup(f.cleanup)
        self.root=Path(f.name);self.db=Database(self.root);self.db.initialize();self.w=wr.WorldResearch(self.db)
    def api(self,r,b=None,now=T,safe=False,offline=False):
        return mon.handle(self.db,self.w,r,b or {},now=now,safe=safe,offline=offline)
    def save(self,q='Северное сияние',s='daily',data=None,**kw):
        h=mon.record_search(self.db,data or sample(q))
        entry=self.api('world-history',dict(historyId=h))['entry']
        return self.api('world-topic-save',{k:entry[k] for k in ('historyId','query','provider','destination','language')}|dict(schedule=s,confirmed=True)|kw)['topic']
    def tick(self,n,**kw):mon.tick(self.db,self.w,now=T+timedelta(hours=n),**kw)
    def test_exact_consent_default_none_quota_fairness_and_after_long_sleep(self):
        with patch.object(self.w,'monitor_search',return_value=sample()) as network:
            for n in (24,120):self.tick(n)
            self.assertFalse(network.called)
            self.save('Тихий океан','off')
            for q in ('Альфа','Бета','Гамма','Дельта'):self.save(q)
            with self.assertRaises(wr.ChatError):self.save('Шестая')
            self.tick(23);self.assertFalse(network.called)
            with ThreadPoolExecutor(max_workers=5) as pool:list(pool.map(lambda _:self.tick(24),range(5)))
            self.assertEqual(network.call_count,1)
            self.assertEqual(network.call_args.args,('Альфа','wiki-ru','https://ru.wikipedia.org/w/api.php','ru'))
            for h in (24,24.5,31.9,32,40,41,43):self.tick(h)
            self.assertEqual(network.call_count,3)
            for _ in range(3):self.tick(500)
            self.assertEqual(network.call_count,4)
            self.assertNotIn('Тихий океан',[c.args[0] for c in network.call_args_list])
            self.assertGreaterEqual(len(set(c.args[0] for c in network.call_args_list)),4)
    def test_diff_receipt_failure_undo_restart_and_privacy(self):
        topic=self.save(); hid=topic['lastHistoryId']
        old=self.api('world-history',dict(historyId=hid))['entry']
        self.assertTrue(old['changes']['baseline'])
        with patch.object(self.w,'monitor_search',return_value=sample(results=[dict(ENTRY,title='Aurora  ',excerpt='Одна   строка учебных данных.',accessedAt='updated')])):
            self.tick(24)
        row=self.api('world-topics')['topics'][0];self.assertEqual(row['lastStatus'],'checked')
        with patch.object(self.w,'monitor_search',return_value=sample(results=[dict(ENTRY,excerpt='Изменённый публичный фрагмент.')])):
            self.tick(48)
        self.db=Database(self.root);self.db.initialize();self.w=wr.WorldResearch(self.db)
        active=self.api('world-topics')['topics'][0]
        self.assertEqual(active['lastHistoryId'],active['lastChangeHistoryId'])
        change=self.api('world-history',{'historyId':active['lastHistoryId']})['entry']
        self.assertEqual(change['changes']['changed'],1)
        self.assertEqual(change['diff'][0]['after']['excerpt'],'Изменённый публичный фрагмент.')
        self.assertNotIn('accessedAt',change['diff'][0]['before'])
        with patch.object(self.w,'monitor_search',side_effect=wr.ChatError('public unavailable',502)) as net:
            self.tick(72); self.tick(73);net.assert_called_once()
            self.assertEqual(self.api('world-topics')['topics'][0]['lastStatus'],'failed')
        # Last known changed receipt remains even when the most recent attempt failed.
        self.assertEqual(self.api('world-topics')['topics'][0]['lastChangeHistoryId'],change['historyId'])
        self.api('world-history-delete',dict(historyId=change['historyId'],confirmed=True))
        self.assertIsNone(self.api('world-topics')['topics'][0]['lastChangeHistoryId'])
        self.api('world-topic-remove',dict(topicId=topic['topicId'],confirmed=True))
        self.assertEqual(self.api('world-topics')['topics'],[])
        with self.db._connect() as con:
            for table in ('world_sources','world_receipts','messages','memory_notes'):self.assertFalse(con.execute('SELECT 1 FROM '+table).fetchone())
    def test_changed_endpoint_paused_even_when_switched_back_and_reject_wrong_scope(self):
        first='https://search.example.org/search';second='https://other.example.org/search'
        self.w.handle('world-settings',dict(provider='searxng',endpoint=first,confirmed=True))
        topic=self.save(data=sample(provider='searxng',destination=first))
        self.w.handle('world-settings',dict(provider='searxng',endpoint=second,confirmed=True));mon.pause_changed(self.db,self.w)
        self.w.handle('world-settings',dict(provider='searxng',endpoint=first,confirmed=True))
        self.assertEqual(self.api('world-topics')['topics'][0]['status'],'paused')
        new={k:topic[k] for k in ('topicId','query','provider','destination','language')}|dict(schedule='daily',confirmed=True)
        for override in ({'language':'ru'},{'query':'Другой поиск'},{'destination':second},{'confirmed':1}):
            with self.assertRaises(wr.ChatError):self.api('world-topic-save',new|override)
        with patch.object(self.w,'monitor_search') as net:
            self.tick(60);self.tick(90,safe=True);self.tick(120,offline=True);self.assertFalse(net.called)
        with self.assertRaises(wr.ChatError):self.api('world-topic-save',new,safe=True)
        with self.assertRaises(wr.ChatError):self.api('world-topic-save',new,offline=True)
        self.assertEqual(self.api('world-topic-save',new|dict(schedule='off'),offline=True)['topic']['status'],'favorite')
    def test_hold_reserved_after_crash_unselected_private_fields_and_retention(self):
        t=self.save(s='weekly');self.tick(24)
        with patch.object(self.w,'monitor_search',side_effect=SystemExit('simulated crash')):
            with self.assertRaises(SystemExit):self.tick(168)
        self.db=Database(self.root);self.db.initialize();self.w=wr.WorldResearch(self.db)
        with patch.object(self.w,'monitor_search') as net:self.tick(169);self.assertFalse(net.called)
        self.assertEqual(self.api('world-topics')['topics'][0]['lastStatus'],'attempted')
        with self.db._connect() as con:self.assertEqual(con.execute('SELECT count(*) FROM world_quota').fetchone()[0],1)
        p=sample(PRIV,language='en',plan={'queries':['public search','public source'],'query':PRIV,'intent':'general','timeRange':'','domain':'','language':'en'},attempts=[{'query':'public search','status':'ok'},{'query':'public source','status':'failed'}])
        one=mon.record_search(self.db,p,planned=True);e=self.api('world-history',dict(historyId=one))['entry']
        self.assertNotIn(PRIV,repr(e));self.assertFalse(e['complete']);self.assertFalse(e['monitorable'])
        for j in range(83):mon.record_search(self.db,sample('публичная тема '+str(j)))
        with self.db._connect() as con:self.assertEqual(con.execute('SELECT count(*) FROM world_history').fetchone()[0],80)
        with self.assertRaises(wr.ChatError):self.api('world-history',dict(historyId=one))
        self.assertEqual(len(self.api('world-history',dict(limit=30))['entries']),30)

class ActualHTTP(TestCase):
    setUp=test_chat.ChatTests.setUp
    api=test_chat.ChatTests.api
    def test_manual_search_reused_without_model_or_lost_private_input(self):
        p={'query':{'pages':[{'title':'Aurora','extract':ENTRY['excerpt']}]}}
        with patch.object(wr,'_fetch_json',return_value=p) as net:
            preview=self.api('world-preview',text=PRIV,query='Северное сияние',provider='wiki-ru')
            got=self.api('world-search',query=preview['query'],provider='wiki-ru',previewDigest=preview['previewDigest'],confirmed=True)
            self.assertIn('historyId',got);net.assert_called_once()
            e=self.api('world-history',historyId=got['historyId'])['entry']
            keys={k:e[k] for k in ('historyId','provider','query','destination','language')}
            self.api('world-topic-save',**keys,schedule='off',confirmed=True)
            with self.assertRaises(HTTPError):self.api('world-topic-save',**keys,schedule='daily',confirmed=False)
            self.assertNotIn(PRIV,repr(e));self.assertEqual(self.api('world-topics')['topics'][0]['schedule'],'off')
            self.assertTrue(self.api('state')['worldHistory']);self.assertEqual(self.calls,[])
            self.api('world-history-delete',historyId=e['historyId'],confirmed=True)
            self.assertFalse(self.api('world-history')['entries']);self.assertEqual(net.call_count,1)
    def test_explicit_deep_page_history_only_one_page_diff_not_monitorable(self):
        dest='https://search.example.org/search';url='https://news.example.org/article'
        self.api('world-settings',provider='searxng',endpoint=dest,confirmed=True)
        for word in ('AAAA','BBBB'):
            with patch.object(wr,'_fetch_json',return_value={'results':[
                    dict(title='Public report',url=url,content='Первоначальный публичный сниппет.'),
                    dict(title='Other ignored report',url='https://news.example.org/other',content='Оборот другой страницы.')]}) as search:
                p=self.api('world-preview',text=PRIV,query='Северное сияние',provider='searxng')
                data=self.api('world-search',query=p['query'],provider=p['provider'],previewDigest=p['previewDigest'],confirmed=True)
                first=data['results'][0]
                with patch.object(wr,'_article',return_value=((word+' ')*500,None)) as article:
                    read=self.api('world-read',researchId=data['researchId'],sourceId=first['id'],url=url,confirmed=True,deep=True)
                search.assert_called_once();article.assert_called_once()
            item=self.api('world-history',historyId=read['historyId'])['entry']
            self.assertEqual(item['origin'],'read');self.assertEqual(item['destination'],url)
            self.assertFalse(item['monitorable']);self.assertEqual(item['sourceCount'],1)
            self.assertGreater(len(item['sources'][0]['excerpt']),2000);self.assertNotIn(PRIV,repr(item))
        self.assertEqual(item['changes']['changed'],1);self.assertEqual(item['diff'][0]['before']['excerpt'][:4],'AAAA')
        self.assertNotIn('Other ignored',repr(item))
    def test_normal_server_waits_for_inflight_monitor_before_shutdown(self):
        other=Database(self.root/'другая копия');other.initialize();w=wr.WorldResearch(other)
        hid=mon.record_search(other,sample());r=mon.handle(other,w,'world-history',dict(historyId=hid),safe=False,offline=False)['entry']
        body={k:r[k] for k in ('historyId','query','provider','destination','language')}|dict(schedule='daily',confirmed=True)
        mon.handle(other,w,'world-topic-save',body,safe=False,offline=False,now=T)
        began=threading.Event();release=threading.Event()
        def fake(*args,**kw):
            began.set();release.wait(3);return sample()
        with patch.object(main,'DB',other),patch.object(mon,'_clock',return_value=T+timedelta(days=2)),patch.object(wr.WorldResearch,'monitor_search',fake):
            with main.create_server() as second:
                th=threading.Thread(target=second.serve_forever,args=(.01,),daemon=True);th.start()
                try:
                    self.assertTrue(began.wait(2))
                    done=threading.Event()
                    closer=threading.Thread(target=lambda:(second.shutdown(),done.set()));closer.start()
                    self.assertFalse(done.wait(.06));release.set()
                    self.assertTrue(done.wait(2));closer.join(2)
                finally:release.set();second.shutdown();th.join(2)
        with other._connect() as con:self.assertEqual(con.execute("SELECT count(*) FROM world_history WHERE origin='monitor'").fetchone()[0],1)
