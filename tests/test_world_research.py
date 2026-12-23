"""Public search adapter with controlled JSON; live HTTP only to a loopback fixture."""
import json
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import socket
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs,urlsplit
from cloudru import ChatError
from storage import Database
import world_research as wr


def wiki(value="10",title="Высота маяка"):
    return {"query":{"pages":[{"title":title,"index":1,"extract":"Официальное описание объекта. Высота: "+value+" м.",
            "revisions":[{"timestamp":"2020-03-02T03:04:05Z"}]},{"title":"Иное место","index":2,"extract":"Другой маяк без даты."}]}}


class PublicResearch(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name);self.db=Database(self.root);self.db.initialize();self.w=wr.WorldResearch(self.db)
        self.q="Высота маяка";self.original="Проверь, какова высота маяка."
        self.f=patch('world_research._fetch_json',return_value=wiki());self.fetch=self.f.start();self.addCleanup(self.f.stop)
    def call(self,route,**kw):return self.w.handle("world-"+route,kw)
    def preview(self,provider='wiki-ru'):
        return self.call('preview',text=self.original,query=self.q,provider=provider,conversationId='',model='one')
    def results(self,p=None):
        p=p or self.preview()
        return self.call('search',query=p['query'],provider=p['provider'],previewDigest=p['previewDigest'],confirmed=True)
    def approval(self,r):
        ids=[r['results'][0]['id']]
        return self.call('approve',researchId=r['researchId'],sourceIds=ids,text=self.original,model='one',conversationId='',confirmed=True)
    def fail(self,code,func,*args,**kw):
        with self.assertRaises(ChatError) as e:func(*args,**kw)
        self.assertEqual(e.exception.status,code)
    def test_exact_consent_and_no_auto_source_or_remote_storage(self):
        p=self.preview();self.assertEqual(self.fetch.call_count,0)
        self.fail(403,self.call,'search',**{k:p[k] for k in ('previewDigest','provider','query')},confirmed=False)
        self.fail(409,self.call,'search',previewDigest=p['previewDigest'],provider='wiki-en',query=self.q,confirmed=True)
        self.assertEqual(self.fetch.call_count,0)
        r=self.results()
        dest,args=self.fetch.call_args.args
        self.assertEqual(dest,'https://ru.wikipedia.org/w/api.php');self.assertEqual(args['gsrsearch'],self.q)
        self.assertNotIn(self.original,str(args));self.assertNotIn('one',args.values())
        self.assertEqual(r['comparison']['publishers'],1);self.assertEqual(r['results'][0]['dateKind'],'revision')
        self.assertNotEqual(r['results'][0]['sourceDate'],r['results'][0]['accessedAt'])
        self.assertIsNone(r['results'][1]['sourceDate'])
        self.assertEqual(self.call('journal')['entries'],[])
        proof=self.approval(r);self.assertIn('2020-03-02',proof['text']);self.assertNotIn('Иное место',proof['text'])
        self.assertEqual(self.w.context(proof,self.original,'one','',True),proof['text'])
        for text,model,cid in (('Другой вопрос.','one',''),(self.original,'two',''),(self.original,'one','a'*32)):
            self.fail(409,self.w.context,proof,text,model,cid,True)
        self.fail(403,self.w.context,proof,self.original,'one','',False)
        self.fail(403,self.w.context,proof,self.original,'one','',True,secret='Официальное')
        self.fail(409,self.w.context,dict(proof,digest='ü'),self.original,'one','',True)
        self.fail(409,self.w.context,dict(proof,sourceIds=[r['results'][1]['id']]),self.original,'one','',True)
        with patch('world_research.time.monotonic',return_value=10**14):self.fail(409,self.w.context,proof,self.original,'one','',True)
        self.assertEqual(self.fetch.call_count,1)
    def test_approved_refresh_with_version_comparison_and_deletion(self):
        a=self.results()
        def save(r,**change):
            return self.call('save',researchId=r['researchId'],sourceIds=[r['results'][0]['id']],confirmed=True,**change)['entries'][0]
        old=save(a);self.assertEqual(old['version'],1);self.assertEqual(save(a)['version'],1)
        self.fetch.return_value=wiki('15');b=self.results()
        self.assertTrue(b['results'][0]['saved']['changed'])
        self.assertEqual(b['results'][0]['saved']['previous']['excerpt'],old['excerpt'])
        self.fail(409,save,b);self.assertEqual(self.call('journal')['entries'][0]['excerpt'],old['excerpt'])
        new=save(b,replace=[{'id':old['id'],'version':1}]);self.assertEqual(new['version'],2)
        self.fail(409,save,a);self.fail(409,self.call,'remove',id=old['id'],version=1,confirmed=True)
        self.w=wr.WorldResearch(Database(self.root))
        j=self.w.handle('world-journal',{},read_only=True,offline=True)
        self.assertEqual(j['entries'][0]['excerpt'],new['excerpt'])
        self.assertEqual({e['type'] for e in j['graph']['edges']},{'found-for','published-on'})
        self.call('remove',id=new['id'],version=2,confirmed=True);self.assertFalse(self.call('journal')['entries'])
    def test_config_data_minimization_sources_and_comparison(self):
        self.fail(400,self.preview,'searxng')
        self.call('settings',provider='searxng',endpoint='https://search.example.org',confirmed=True)
        self.fetch.return_value={'results':[
            {'title':'Первый','content':'<script>skip-me</script>Географический объект. Высота: 12 м.','url':'https://news.site-one.org/a','publishedDate':'2020-03-02'},
            {'title':'Тот же домен','content':'Второе описание объекта. Высота: 12 м.','url':'https://blog.site-one.org/b'},
            {'title':'Иная выдача','content':'Географический объект. Высота: 15 м.','url':'https://site-two.org/c','publishedDate':'вчера'},
            {'title':'Закрыто','content':'утечка','url':'http://127.0.0.1/x'}]}
        p=self.preview('searxng');self.assertIn('SearXNG',p['notice']);r=self.results(p)
        dest,args=self.fetch.call_args.args;self.assertEqual(dest,'https://search.example.org/search')
        self.assertEqual(set(args),{'q','format','safesearch'});self.assertEqual(args['q'],self.q)
        self.assertEqual(r['comparison']['publishers'],2);self.assertEqual(len(r['results']),3)
        self.assertIn('географический',r['comparison']['sharedTerms'])
        self.assertEqual(r['comparison']['differences'][0]['values'],['12 м','15 м'])
        self.assertTrue(all(x['kind']=='search-snippet' for x in r['results']))
        self.assertNotIn('skip-me',repr(r));self.assertEqual(r['results'][-1]['dateKind'],'unknown')
        self.assertEqual(self.fetch.call_count,1)  # No visits to individual pages; no cross-provider retry.
    def test_private_offline_changed_config_and_replayed_search(self):
        for s in ('мой пароль: test','/home/private/file','test@example.org','C:\\private\\file','127.0.0.1'):
            self.fail(400,self.call,'preview',text=s)
        self.fail(400,self.w.handle,'world-preview',dict(text='публичная цель abcdef',query='публичная цель'),secret='abcdef')
        for s in ('http://10.0.0.1/search','http://127.0.0.1:8080/admin','https://domain.local/search','https://user@domain.org/search','https://example.org/search?q=inside'):
            self.fail(400,self.call,'settings',endpoint=s,confirmed=True)
        p=self.preview()
        for opts in ({'offline':True},{'read_only':True}):
            self.fail(403,self.w.handle,'world-search',dict(query=p['query'],provider=p['provider'],previewDigest=p['previewDigest'],confirmed=True),**opts)
        self.call('settings',provider='wiki-en',confirmed=True)
        self.fail(409,self.results,p);self.assertEqual(self.fetch.call_count,0)
        p=self.preview();self.results(p);self.fail(409,self.results,p);self.assertEqual(self.fetch.call_count,1)
    def test_real_loopback_json_transport_does_not_follow_result_links_or_redirect(self):
        class Fixture(BaseHTTPRequestHandler):
            requests=[]
            def log_message(self,*_):pass
            def do_GET(self):
                Fixture.requests.append(self.path);q=parse_qs(urlsplit(self.path).query)['q'][0]
                if q=='Переход':
                    self.send_response(302);self.send_header('Location','/not-searched');self.end_headers();return
                self.send_response(200);self.send_header('Content-type','application/json; charset=utf-8');self.end_headers()
                self.wfile.write(json.dumps({'results':[{'url':'https://example.org/reference','title':'Example','content':'Учебное описание.'}]}).encode())
        server=ThreadingHTTPServer(('127.0.0.1',0),Fixture);th=threading.Thread(target=server.serve_forever,daemon=True);th.start()
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        self.f.stop();self.call('settings',provider='searxng',endpoint=f'http://127.0.0.1:{server.server_port}/search',confirmed=True)
        self.assertEqual(len(self.results(self.preview('searxng'))['results']),1)
        self.q='Переход';self.fail(502,self.results,self.preview('searxng'))
        self.assertEqual(len(Fixture.requests),2);self.assertTrue(all(x.startswith('/search?') for x in Fixture.requests))
        bad=[(socket.AF_INET,socket.SOCK_STREAM,0,'',('10.0.0.2',443))]
        with patch('socket.getaddrinfo',return_value=bad):self.fail(403,wr._resolve,'search.example.org',443,1)
    def test_explicit_selected_page_refreshes_receipt_but_nothing_is_auto_read_or_saved(self):
        self.call('settings',provider='searxng',endpoint='https://search.example.org',confirmed=True)
        self.fetch.return_value={'results':[{'url':'https://example.org/article','title':'Маяк','content':'Отрывок выдачи о маяке.'},
                                            {'url':'https://another.org/other','title':'Башня','content':'Другая краткая выдержка.'}]}
        r=self.results(self.preview('searxng'));s=r['results'][0];old=self.approval(r)
        args=dict(researchId=r['researchId'],sourceId=s['id'],url=s['url'],confirmed=True)
        page=('<html><head><meta property="article:published_time" content="2025-02-01"></head>'
              '<body><nav><p>Ненужное меню с частной информацией.</p></nav><article>'
              '<p>Высота маяка: 18 м. Эта статья рассказывает о маяке у моря.</p>'
              '<script>trigger-remote()</script><p>Второй абзац с <strong>цифрами</strong>.</p>'
              '<img src="https://other.invalid/img"></article></body></html>')
        with patch.object(wr,'_page_bytes',return_value=page) as fetch_page:
            self.fail(403,self.call,'read',**dict(args,confirmed=False))
            self.fail(409,self.call,'read',**dict(args,url='https://other.org/private'))
            fetch_page.assert_not_called()
            updated=self.call('read',**args);fetch_page.assert_called_once_with(s['url'])
        self.assertNotEqual(updated['researchId'],r['researchId'])
        full,still=updated['results'];self.assertEqual(full['kind'],'page-extract');self.assertEqual(still['kind'],'search-snippet')
        self.assertEqual(full['sourceDate'],'2025-02-01');self.assertEqual(full['dateKind'],'page-publication')
        self.assertIn('цифрами',full['excerpt']);self.assertNotIn('trigger',full['excerpt']);self.assertNotIn('меню',full['excerpt'])
        self.assertFalse(self.call('journal')['entries']);self.fail(409,self.w.context,old,self.original,'one','',True)
        proof=self.approval(updated);self.assertIn('Отрывок прочитанной HTML-страницы',proof['text']);self.assertNotIn('Башня',proof['text'])
        self.assertEqual(self.fetch.call_count,1)
        with patch.object(wr,'_page_bytes',return_value='<p>Точный адрес и персональные данные test@example.org.</p>'):
            self.fail(403,wr._article,s['url'],None)

    def test_page_transport_declines_redirects_private_dns_and_non_html(self):
        from email.message import Message
        from io import BytesIO
        from unittest.mock import MagicMock
        url='https://example.org/article';response=MagicMock()
        response.headers=Message();response.headers['Content-Type']='text/html; charset=utf-8'
        response.getheader.side_effect=lambda name,default=None:response.headers.get(name,default)
        response.status=200;conn=MagicMock();conn.sock=None;conn.getresponse.return_value=response
        with patch.object(wr,'_resolve',return_value='198.41.192.2') as dns,patch.object(wr.http.client,'HTTPSConnection',return_value=conn) as connect:
            response.read1.side_effect=BytesIO(b'<p>world</p>').read1
            self.assertEqual(wr._page_bytes(url),'<p>world</p>')
            dns.assert_called_once_with('example.org',443,3);self.assertEqual(connect.call_args.args,('example.org',443))
            args=conn.request.call_args;self.assertEqual(args.args,('GET','/article'));self.assertNotIn('Cookie',args.kwargs['headers'])
            self.assertNotIn('Referer',args.kwargs['headers'])
            response.status=302;self.fail(502,wr._page_bytes,url);self.assertEqual(conn.request.call_count,2)
            response.status=200;response.headers.replace_header('Content-Type','application/pdf');self.fail(422,wr._page_bytes,url)
            response.headers.replace_header('Content-Type','text/html');response.read1.side_effect=BytesIO(b'a'*(256*1024+1)).read1
            self.fail(422,wr._page_bytes,url)
        with patch.object(wr.socket,'getaddrinfo',return_value=[(socket.AF_INET,socket.SOCK_STREAM,0,'',('127.0.0.1',443))]),patch.object(wr.http.client,'HTTPSConnection') as connect:
            self.fail(403,wr._page_bytes,url);connect.assert_not_called()

if __name__=='__main__':unittest.main()
