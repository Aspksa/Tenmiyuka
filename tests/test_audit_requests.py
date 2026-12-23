"""Audit regressions. Real loopback API/SQLite, synthetic provider, no real account."""
import concurrent.futures
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from uuid import uuid4

import cloudru
import test_chat
from chat import Chat

ORIGINAL_REQUEST=cloudru.request


class AuditRequests(unittest.TestCase):
    setUp=test_chat.ChatTests.setUp
    api=test_chat.ChatTests.api

    def send(self,cid="",text="Продолжим",model="test/model",request_id=None):
        return self.api("send",id=cid,text=text,model=model,requestId=request_id or str(uuid4()),confirmed=True)

    def rejected(self,code,fn,*args,**kwargs):
        with self.assertRaises(HTTPError) as err: fn(*args,**kwargs)
        self.assertEqual(err.exception.code,code)
        err.exception.close()

    def test_long_last_pair_keeps_bounded_suffix_not_predecessor_or_other_model(self):
        self.api("connect",key=test_chat.KEY)
        cid=self.db.append_turn("","НЕ ВКЛЮЧАТЬ","Старый ответ","test/other")
        question="Начало запроса"+"в"*11000+" конец запроса"
        answer="Секрет старого начала"+"б"*24500+" конец ответа"
        self.db.append_turn(cid,question,answer,"test/model")
        self.send(cid,text="Что дальше?")
        prompt=self.calls[-1]["messages"]
        self.assertIn("включена частично",prompt[0]["content"])
        self.assertIn("конец запроса",prompt[1]["content"]);self.assertIn("конец ответа",prompt[2]["content"])
        self.assertLessEqual(len(prompt[1]["content"])+len(prompt[2]["content"]),24000)
        self.assertNotIn("НЕ ВКЛЮЧАТЬ",str(prompt));self.assertNotIn("старого начала",str(prompt))
        self.assertEqual(self.db.messages(cid)[-3]["content"],answer)

    def test_phase_completion_does_not_save_partial_or_replay(self):
        self.api("connect",key=test_chat.KEY)
        for terminal in ("length","content_filter","tool_calls",None):
            rid=str(uuid4())
            with patch.object(cloudru,"request",return_value={"choices":[{"message":{"content":"оборвано"},"finish_reason":terminal}]}) as request:
                self.rejected(502,self.send,request_id=rid)
                self.rejected(409,self.send,request_id=rid)
                self.assertEqual(request.call_count,1)
                self.assertEqual(self.api("request-status",requestId=rid)["status"],"unknown")
        self.assertEqual(self.db.conversations(),[])

    def test_definite_http_rejection_is_durable_but_timeout_ambiguous(self):
        self.api("connect",key=test_chat.KEY)
        rid=str(uuid4())
        with patch.object(cloudru,"complete",side_effect=cloudru.ProviderRejected(402)) as once:
            self.rejected(502,self.send,request_id=rid)
            self.rejected(409,self.send,request_id=rid);self.assertEqual(once.call_count,1)
        self.assertEqual(self.api("request-status",requestId=rid),{"status":"rejected","reason":cloudru.REFUSALS[402]})
        service=Chat(self.root,self.db,True,lambda:{})
        self.assertEqual(service.handle("request-progress",{"requestId":rid})["status"],"rejected")
        self.assertFalse(self.db.conversations())

    def test_actual_http_error_mapping_never_echoes_provider_body(self):
        # The adapter's real exception handling is tested without opening a socket.
        from unittest.mock import Mock
        import io
        opener=Mock()
        # The integration fixture patches request; use its unpatched callable
        # via the module-level import saved at collection time below.
        for code,expected in [(401,True),(402,True),(429,True),(500,False),(504,False)]:
            opener.open.side_effect=HTTPError("https://unused.invalid",code,"private details",{},
                                             io.BytesIO(b"private account body"))
            with patch("urllib.request.build_opener",return_value=opener),self.assertRaises(cloudru.ChatError) as err:
                ORIGINAL_REQUEST(test_chat.KEY,{"stream":False})
            self.assertEqual(isinstance(err.exception,cloudru.ProviderRejected),expected)
            self.assertNotIn("private",str(err.exception))
        self.assertEqual(opener.open.call_count,5)

    def test_free_only_default_and_consistent_model_id(self):
        model="provider/"+"a"*155+"@revision-01"
        with patch.object(cloudru,"request",return_value={"data":[{"id":model,"metadata":{"is_billable":True}},{"id":"bogus model"}]}):
            data=self.api("connect",key=test_chat.KEY)
            self.assertEqual(data["selected"],"");self.assertEqual([x["id"] for x in data["models"]],[model])
        self.api("select",model=model)
        cid=self.send(text="Первый разговор КОД42",model=model)["id"]
        self.send(cid,"А дальше?",model)
        self.assertIn("КОД42",str(self.calls[-1]["messages"]))
        self.assertNotIn("открывает новую цепочку",self.calls[-1]["messages"][0]["content"])

    def test_large_files_not_advertised_as_attachable(self):
        (self.root/"experience.py").write_text("я"*48000,"utf-8")
        (self.root/"dialogue_context.py").write_text("я"*47900,"utf-8")
        info=self.api("state")
        self.assertNotIn("experience.py",info["files"])
        self.assertIn("dialogue_context.py",info["files"])
        self.assertEqual(info["unavailableFiles"][0]["name"],"experience.py")
        self.assertTrue(info["historyPaging"])

    def test_paged_history_source_isolated_and_turn_recovery_exact(self):
        self.api("connect",key=test_chat.KEY)
        old=self.send(text="Самое начало"); cid=old["id"]
        for n in range(24): self.db.append_turn(cid,f"Вопрос {n}",f"Ответ {n}","test/model")
        rid=str(uuid4()); recent=self.send(cid,"Последний",request_id=rid)
        all_rows=self.db.messages(cid,include_ids=True)
        page=self.api("history",id=cid,limit=9,includeIds=True)
        self.assertEqual(page["messages"],all_rows[-9:]);self.assertIsNone(page["nextAfterId"])
        prev=self.api("history",id=cid,limit=9,beforeId=page["nextBeforeId"],includeIds=True)
        self.assertEqual(prev["messages"],all_rows[-18:-9])
        newer=self.api("history",id=cid,limit=9,afterId=prev["nextAfterId"],includeIds=True)
        self.assertEqual(newer["messages"],page["messages"])
        anchor=all_rows[10]["messageId"]
        around=self.api("history",id=cid,limit=5,aroundId=anchor,includeIds=True)
        self.assertEqual(around["messages"],all_rows[8:13])
        self.assertEqual(recent["turn"],dict(user=all_rows[-2],assistant=all_rows[-1],previousId=all_rows[-3]["messageId"]))
        self.assertIsNone(old["turn"]["previousId"])
        self.send(cid,"Позже")
        self.assertEqual(self.api("request-status",requestId=rid)["result"]["turn"],recent["turn"])
        other=self.send(text="Отдельный")["id"]
        self.rejected(404,self.api,"history",id=other,aroundId=anchor)
        for invalid in [dict(limit=0),dict(limit=True),dict(limit=101),dict(afterId=-1),dict(beforeId=2,aroundId=3),dict(aroundId=2**64)]:
            self.rejected(400,self.api,"history",id=cid,**invalid)

    def test_no_network_lock_for_forget_or_delete_other_thread(self):
        self.api("connect",key=test_chat.KEY)
        cid=self.send(text="Активный")["id"];other=self.send(text="Другой")["id"]
        entered=threading.Event(); release=threading.Event()
        def fake(key,*args):
            self.assertEqual(key,test_chat.KEY); entered.set()
            self.assertTrue(release.wait(5))
            return "Ответ уже начатого запроса"
        with patch.object(cloudru,"complete",side_effect=fake) as provider,concurrent.futures.ThreadPoolExecutor(1) as pool:
            future=pool.submit(self.send,cid,"Работай")
            try:
                self.assertTrue(entered.wait(2))
                self.rejected(409,self.api,"delete",id=cid)
                self.assertNotIn(other,str(self.api("delete",id=other)["chats"]))
                self.assertEqual(self.api("forget")["key"],"none")
            finally:release.set()
            self.assertEqual(future.result(timeout=3)["turn"]["assistant"]["content"],"Ответ уже начатого запроса")
            self.assertEqual(provider.call_count,1)
        self.assertEqual(self.api("state")["key"],"none")
