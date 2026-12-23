"""Approved public plans and saved public-source comparisons; no live services."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from cloudru import ChatError
from storage import Database
import world_research as wr


class WorldPlans(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.db=Database(Path(tmp.name));self.db.initialize();self.w=wr.WorldResearch(self.db)
        self.original="Проверь официальное правило, но не отправляй эту фразу в поиск."
        self.w.handle("world-settings",dict(provider="searxng",endpoint="https://search.example.org",confirmed=True))
    def plan(self,**params):
        body=dict(text=self.original,query="Python releases",provider="searxng",model="model/a",conversationId="")
        body.update(params);return self.w.handle("world-plan-preview",body)
    def runplan(self,p,**change):
        body={k:p[k] for k in (*wr._PLAN_KEYS,"previewDigest")};body.update(confirmed=True);body.update(change)
        return self.w.handle("world-plan-search",body)
    def approve(self,r):
        return self.w.handle("world-approve",dict(text=self.original,model="model/a",conversationId="",researchId=r["researchId"],
                                sourceIds=[r["results"][0]["id"]],confirmed=True))
    def error(self,code,func,*args,**kw):
        with self.assertRaises(ChatError) as e:func(*args,**kw)
        self.assertEqual(e.exception.status,code)

    def test_editable_variants_echo_filters_not_private_chat_and_cross_endpoint_reuse(self):
        with patch.object(wr,"_fetch_json",return_value={"results":[]}) as net:
            p=self.plan(query="Сравни Python и SQLite",intent="science",language="ru",timeRange="month",domain="example.org")
            self.assertEqual(p["queries"],["site:example.org Сравни Python и SQLite","site:example.org Python","site:example.org SQLite"])
            self.assertFalse(net.called)
            self.error(409,self.runplan,p,queries=p["queries"][::-1]);self.assertFalse(net.called)
            p=self.plan(queries=["Python language reference"],language="en",intent="science",timeRange="month")
            self.error(403,self.runplan,p,confirmed=False);self.assertFalse(net.called)
            r=self.runplan(p)
            dest,args=net.call_args.args
            self.assertEqual(args,dict(q="Python language reference",format="json",safesearch=1,language="en",categories="science",time_range="month"))
            self.assertEqual(dest,"https://search.example.org/search");self.assertNotIn(self.original,repr(net.call_args))
            self.assertEqual(r["quality"]["level"],"empty");self.assertIn("query",r["followUp"])
            self.error(409,self.runplan,p);self.assertEqual(net.call_count,1)
            p=self.plan(queries=["one","two"]);self.error(409,self.w.handle,"world-search",dict(query="plan",provider="wiki-en",previewDigest=p["previewDigest"],confirmed=True))
            for invalid in (dict(queries=["valid","valid"]),dict(queries=["http://127.0.0.1"]),dict(queries=["a","b","c","d"]),
                            dict(domain="bad.local"),dict(timeRange="week"),dict(language="zh-CN",queries=["mail@example.org"])):
                self.error(400,self.plan,**invalid)
            self.assertEqual(net.call_count,1)

    def test_partial_failures_dedup_independent_domains_and_conditional_claims(self):
        def net(_dest,args):
            if args["q"]=="query two":raise ChatError("Недоступен",502)
            rows=[dict(title="Репортаж",url="https://paper.example.org/writeup",content="Формат JSON не поддерживается. Речь об одном из вариантов.",publishedDate="2001-02-01"),
                  dict(title="Python docs",url="https://docs.python.org/reference",content="Формат JSON поддерживается. См. сведения о интерфейсе.")]
            return {"results":rows if args["q"]=="query one" else rows[:1]}
        with patch.object(wr,"_fetch_json",side_effect=net) as fetch:
            p=self.plan(queries=["query one","query two","query three"],intent="official",language="en",timeRange="year");r=self.runplan(p)
            self.assertEqual(fetch.call_count,3);self.assertEqual([x["status"] for x in r["attempts"]],["ok","failed","ok"])
            primary,report=r["results"]
            self.assertEqual(primary["url"],"https://docs.python.org/reference");self.assertIn("названного проекта",primary["sourceHint"])
            self.assertEqual(report["foundBy"],["query one","query three"])
            self.assertEqual(report["freshness"]["status"],"outside-window");self.assertEqual(primary["freshness"]["status"],"unknown")
            self.assertEqual(r["quality"]["undated"],1);self.assertEqual(r["comparison"]["claimDifferences"][0]["label"],"формат json")
            self.assertEqual(r["quality"]["level"],"limited");self.assertEqual(fetch.call_count,3)
            proof=self.approve(r);self.assertIn(primary["title"],proof["text"]);self.assertNotIn("Репортаж",proof["text"])
            self.error(409,self.w.context,proof,"Другой вопрос.","model/a","",True)
            self.assertFalse(self.w.handle("world-journal",{})["entries"])

    def test_zh_ru_en_edition_no_fake_translation_and_domain_enforced_locally(self):
        with patch.object(wr,"_fetch_json",return_value={"query":{"pages":[]}}) as net:
            for provider,lang,host in (("wiki-zh","zh-CN","zh"),("wiki-en","en","en"),("wiki-ru","ru","ru")):
                p=self.plan(query="天文学",provider=provider,language=lang)
                self.runplan(p);dest,params=net.call_args.args;self.assertEqual(params["gsrsearch"],"天文学")
                self.assertEqual(dest,"https://"+host+".wikipedia.org/w/api.php");self.assertNotIn("language",params)
            self.error(400,self.plan,provider="wiki-zh",language="en")
            self.error(400,self.plan,provider="wiki-ru",timeRange="day")
            net.return_value={"results":[dict(title="Примечание",content="Открытый текст",url="https://elsewhere.org/a"),
                                         dict(title="Документ",content="Открытая документация",url="https://docs.example.org/a")]}
            p=self.plan(queries=["失效"],language="zh-CN",domain="example.org")
            r=self.runplan(p);self.assertEqual([x["title"] for x in r["results"]],["Документ"])
            self.assertEqual(net.call_args.args[1]["language"],"zh-CN")
            self.assertEqual(net.call_args.args[1]["q"],"site:example.org 失效")

    def test_lookup_saved_public_versions_deep_read_and_no_private_memory_reads(self):
        import sqlite3
        from contextlib import contextmanager
        original_connect=self.db._connect
        seen=set()
        @contextmanager
        def public_only(*args,**kwargs):
            with original_connect(*args,**kwargs) as con:
                def auth(action,table,*_):
                    if action==sqlite3.SQLITE_READ:
                        seen.add(table)
                        if table not in ("world_sources","settings"):return sqlite3.SQLITE_DENY
                    return sqlite3.SQLITE_OK
                con.set_authorizer(auth)
                yield con
        guard=patch.object(self.db,'_connect',public_only);guard.start();self.addCleanup(guard.stop)
        with patch.object(wr,'_fetch_json',return_value={"results":[dict(title="Маяк",content="Открытое короткое описание.",url="https://example.org/a")]}) as net:
            r=self.runplan(self.plan(query="first search",queries=["first test"]));a=r["results"][0]
            self.w.handle("world-save",dict(researchId=r["researchId"],sourceIds=[a["id"]],confirmed=True))
            net.return_value={"results":[dict(title="Маяк",content="Новый текст из открытой выдачи.",url="https://example.org/a")]}
            r=self.runplan(self.plan(query="second search",queries=["second test"]));a=r["results"][0]
            comparable,=r["savedComparisons"];self.assertEqual((comparable["relation"],comparable["version"],comparable["changed"]),("same-url",1,True))
            self.assertEqual(comparable["sourceId"],a["id"])
            self.assertNotIn("saved",a)   # a different query is not permission to replace a prior note
            proof=self.approve(r)
            long="<article><p>"+("Большой открытый абзац с публичным описанием. "*170)+"</p></article>"
            with patch.object(wr,'_page_bytes',return_value=long) as page:
                args=dict(researchId=r["researchId"],sourceId=a["id"],url=a["url"],deep=True,confirmed=True)
                deep=self.w.handle("world-read",args);page.assert_called_once_with(a["url"],deep=True)
            self.assertIsNone(deep["savedComparisons"][0]["changed"]) # different kind is not evidence of page change
            self.assertEqual(len(deep["results"][0]["excerpt"]),4000);self.assertTrue(deep["results"][0]["deep"])
            self.error(409,self.w.context,proof,self.original,"model/a","",True)
            self.assertEqual(len(self.w.handle("world-journal",{})["entries"]),1)
            self.assertEqual(seen,{"world_sources","settings"})

    def test_one_call_monitor_never_silently_substitutes_destination_or_language(self):
        with patch.object(wr,"_fetch_json",return_value={"results":[]}) as net:
            self.error(409,self.w.monitor_search,"Public topic","searxng","https://different.org/search","en")
            self.assertFalse(net.called)
            r=self.w.monitor_search("Public topic","searxng","https://search.example.org/search","zh-CN")
            self.assertEqual(r["language"],"zh-CN");self.assertNotIn("researchId",r)
            self.assertEqual(net.call_count,1)
            self.assertEqual(net.call_args.args[1],dict(q="Public topic",format="json",safesearch=1,language="zh-CN"))
            self.error(400,self.w.monitor_search,"Public topic","searxng","https://search.example.org/search","en",secret="topic")
            self.assertEqual(net.call_count,1)
if __name__=="__main__":unittest.main()
