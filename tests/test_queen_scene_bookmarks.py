"""Loopback HTTP/SQLite; local scene bookmarks are reader metadata, never LLM memory."""
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError
from uuid import uuid4

import cloudru
from chat import Chat
from storage import Database
import test_chat


class SceneBookmarks(TestCase):
    setUp=test_chat.ChatTests.setUp
    api=test_chat.ChatTests.api

    def turn(self, prompt="В нашей сцене мы гуляли в саду.",answer="Королева остановилась у фонаря.",cid=""):
        cid=self.db.append_turn(cid,prompt,answer,"test/model")
        return cid,self.db.messages(cid,limit=1,include_ids=True)[0]["messageId"]

    def mark(self,cid,mid,marked=True):
        return self.api("scene-bookmark",id=cid,messageId=mid,marked=marked)

    def rejected(self,code,action,*args,**kw):
        with self.assertRaises(HTTPError) as err: action(*args,**kw)
        self.assertEqual(err.exception.code,code)
        err.exception.close()

    def test_exact_saved_pair_local_restart_and_settings(self):
        cid,aid=self.turn()
        self.assertEqual(self.api("scene-bookmarks")["entries"],[])
        info=self.api("state");self.assertTrue(info["sceneBookmarks"]);self.assertFalse(info["sceneReader"])
        with patch.object(cloudru,"request",side_effect=AssertionError("no cloud")):
            before=self.db.messages(cid)
            for _ in range(2):self.assertTrue(self.mark(cid,aid)["marked"])
            self.assertTrue(self.api("scene-reader",enabled=True)["enabled"])
            local=Chat(self.root, Database(self.root),True,lambda:{})
            local.offline=True
            with local.lock: # The provider lock is not needed to read books.
                page=local.handle("scene-bookmarks",{})
                self.assertTrue(local.handle("state",{})["sceneReader"])
                for route,body in (("scene-reader",{"enabled":False}),
                    ("scene-bookmark",{"id":cid,"messageId":aid,"marked":False})):
                    with self.assertRaises(cloudru.ChatError) as exc:local.handle(route,body)
                    self.assertEqual(exc.exception.status,403)
            row,=page["entries"]
            self.assertEqual(row,dict(conversationId=cid,messageId=aid,title=before[0]["content"],sceneTitle=before[1]["content"]))
            self.assertEqual(self.api("history",id=cid,limit=3,includeIds=True,sceneMarks=True)["messages"][-1]["sceneBookmarked"],True)
            self.assertNotIn("sceneBookmarked",self.api("history",id=cid,limit=3,includeIds=True)["messages"][-1])
            self.assertEqual(self.api("memory-search")["entries"],[])
            self.assertEqual(self.db.messages(cid),before)
            self.mark(cid,aid,False);self.mark(cid,aid,False)
            self.assertFalse(self.api("scene-reader",enabled=False)["enabled"])
            self.assertFalse(local.handle("scene-bookmarks",{})["entries"])

    def test_rejects_work_model_only_fiction_wrong_thread_and_ephemeral(self):
        cid,aid=self.turn()
        other,real=self.turn("Составь короткий список продуктов.","В нашей сцене есть цветы.")
        for c,i in ((cid,real),(other,aid),(other,real),(cid,aid-1),(cid,2**40)):
            self.rejected(404,self.mark,c,i)
        self.mark(cid,aid)
        self.mark(other,aid,False) # cannot remove a bookmark by passing another chat
        self.assertEqual(len(self.api("scene-bookmarks",id=cid)["entries"]),1)
        for kwargs in ({"messageId":True,"marked":True},{"messageId":aid,"marked":1},{"messageId":-1,"marked":True}):
            self.rejected(400,self.api,"scene-bookmark",id=cid,**kwargs)
        for kwargs in ({"limit":0},{"limit":51},{"limit":True},{"beforeId":None},{"beforeId":2**68},{"id":[]},):
            self.rejected(400,self.api,"scene-bookmarks",**kwargs)
        self.rejected(400,self.api,"scene-reader",enabled="true")
        self.assertFalse(self.api("scene-bookmarks",id=other)["entries"])

    def test_partial_provider_result_and_pending_request_are_never_scenes(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        self.api("connect",key=test_chat.KEY)
        cid,aid=self.turn();rid=str(uuid4());entered=Event();release=Event()
        def bad(key,model,messages,emit):
            emit("Первая строка ещё не закончена.");entered.set()
            self.assertTrue(release.wait(5))
            raise cloudru.ChatError("Поток оборвался.",502)
        with patch.object(cloudru,"complete_stream",side_effect=bad) as provider,ThreadPoolExecutor(1) as pool:
            future=pool.submit(self.api,"send",id=cid,requestId=rid,text="Продолжай сцену.",model="test/model",
                               confirmed=True,stream=True,sceneMarks=True)
            try:
                self.assertTrue(entered.wait(2))
                self.assertEqual(self.api("request-status",requestId=rid)["status"],"pending")
                self.assertEqual(self.api("scene-bookmarks",id=cid)["entries"],[])
                self.rejected(404,self.mark,cid,aid+2)
                self.mark(cid,aid) # an already finished scene remains usable during a send
                self.assertEqual(len(self.api("scene-bookmarks",id=cid)["entries"]),1)
            finally:release.set()
            self.rejected(502,future.result,3)
            self.assertEqual(provider.call_count,1)
        self.assertEqual(self.api("request-status",requestId=rid)["status"],"unknown")
        self.rejected(404,self.mark,cid,aid+2)
        self.assertEqual(len(self.db.messages(cid)),2)

    def test_long_completed_indexed_scene_can_be_marked_without_previewable_search_snippets(self):
        a="Королева вернулась в сад. "*300
        cid,mid=self.turn(answer=a)
        with self.db._connect() as con:
            self.assertEqual(con.execute("select fiction,previewable from history_pair_index where answer_id=?",(mid,)).fetchone(),(1,0))
        self.mark(cid,mid)
        row,=self.api("scene-bookmarks")["entries"]
        self.assertEqual(len(row["sceneTitle"]),73)
        self.assertNotIn(a,str(self.api("scene-bookmarks")))

    def test_explicit_setting_and_time_slate_not_quotes_work_or_withdrawal(self):
        title="Сцена: в саду.\nВремя сцены: вечер"
        prose="В нашей сцене королева задержалась у фонаря. "*60
        cid,mid=self.turn(title,prose)
        with self.db._connect() as con:
            self.assertEqual(con.execute("select fiction from history_pair_index where answer_id=?",(mid,)).fetchone(),(1,))
        row=self.api("history",id=cid,limit=2,includeIds=True,sceneMarks=True)["messages"][-1]
        self.assertTrue(row["sceneBookmarkable"])
        self.assertTrue(self.mark(cid,mid)["marked"])
        for prompt in ("«"+title+"»", "Объясни строку интерфейса: "+title, title+"\nНет, без сцены."):
            c,m=self.turn(prompt,prose)
            self.rejected(404,self.mark,c,m)

    def test_pagination_cursors_with_two_source_threads(self):
        a,i=self.turn();b,j=self.turn();ids=[i,j]
        self.mark(a,i);self.mark(b,j)
        for n in range(8):
            c,mid=self.turn(f"В нашей сцене мы танцевали под фонарями. Глава {n}.",cid=(a if n%2 else b))
            self.mark(c,mid);ids.append(mid)
        seen=[];args={"limit":3}
        for _ in range(8):
            view=self.api("scene-bookmarks",**args)
            seen.extend(i["messageId"] for i in view["entries"])
            if not view["more"]:break
            args["beforeId"]=view["nextBeforeId"]
        self.assertEqual(sorted(ids,reverse=True),seen)
        self.assertTrue(all(i["conversationId"]==a for i in self.api("scene-bookmarks",id=a)["entries"]))

    def test_edited_erased_scope_or_model_never_resurrect(self):
        for op in ("prompt","reply","scope","model","delete"):
            cid,aid=self.turn();self.mark(cid,aid)
            if op=="delete":
                self.api("delete",id=cid)
            else:
                with self.db._write() as con:
                    if op in ("prompt","reply"):
                        source=aid if op=="reply" else aid-1
                        con.execute("UPDATE messages SET content='Другой текст' WHERE id=?",(source,))
                    elif op=="scope":
                        con.execute("UPDATE history_pair_index SET fiction=0 WHERE answer_id=?",(aid,))
                        con.execute("UPDATE history_pair_index SET fiction=1 WHERE answer_id=?",(aid,))
                    else:
                        con.execute("UPDATE messages SET model='other/model' WHERE id=?",(aid,))
                        con.execute("UPDATE messages SET model='test/model' WHERE id=?",(aid,))
            self.assertFalse(self.api("scene-bookmarks",id=cid)["entries"],op)
            with self.db._connect() as con:self.assertFalse(con.execute("select 1 from scene_bookmarks where answer_id=?",(aid,)).fetchone())

    def test_new_sensitive_title_is_hidden_new_key_not_echoed_and_no_duplicate_text(self):
        cid,aid=self.turn(answer="Вымышленная сцена с фонарём.\nВторой абзац не входит в карточку.")
        self.mark(cid,aid)
        self.assertNotIn("Второй абзац",str(self.api("scene-bookmarks")))
        with self.db._connect() as con:
            self.assertEqual([x[1] for x in con.execute("PRAGMA table_info(scene_bookmarks)")],["answer_id","cid"])
        with self.db._write() as con:con.execute("UPDATE conversations SET title=? WHERE id=?",(test_chat.KEY,cid))
        self.api("connect",key=test_chat.KEY)
        self.assertFalse(self.api("scene-bookmarks")["entries"])
        self.assertNotIn("sceneBookmarkable",self.api("history",id=cid,limit=4,includeIds=True,sceneMarks=True)["messages"][-1])

    def test_recovered_exact_send_decorated_once_locally_not_in_provider_input(self):
        self.api("connect",key=test_chat.KEY)
        rid=str(uuid4());body=dict(text="В нашей сцене мы пили чай.",model="test/model",confirmed=True,requestId=rid,sceneMarks=True)
        sent=self.api("send",**body);cid=sent["id"];a=sent["turn"]["assistant"]
        self.assertTrue(a["sceneBookmarkable"]);self.assertFalse(a["sceneBookmarked"])
        self.mark(cid,a["messageId"])
        recovered=self.api("request-status",requestId=rid,sceneMarks=True)["result"]["turn"]["assistant"]
        self.assertTrue(recovered["sceneBookmarked"]);self.assertEqual(a["messageId"],recovered["messageId"])
        self.assertNotIn("sceneBookmarked",self.api("request-status",requestId=rid)["result"]["turn"]["assistant"])
        self.assertEqual(len(self.calls),1)
        self.assertNotIn("sceneMarks",str(self.calls));self.assertNotIn("sceneBookmarks",str(self.calls))
