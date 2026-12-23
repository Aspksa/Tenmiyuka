"""Transient UI signals refer to exactly one saved exchange, not model thoughts."""
import unittest
from uuid import uuid4
from unittest.mock import patch
from urllib.error import HTTPError
import test_chat


class GrowthSignalsHTTP(unittest.TestCase):
    setUp=test_chat.ChatTests.setUp
    api=test_chat.ChatTests.api

    def body(self,cid,text,**extra):
        return dict(id=cid,text=text,model="test/model",confirmed=True,requestId=str(uuid4()),visualize=True,**extra)

    def test_confirmed_context_only_and_no_replay(self):
        self.api("connect",key=test_chat.KEY)
        n=self.api("memory-save",text="Обычно пиши проще.",kind="fact")["entry"]
        ref={k:n[k] for k in ("memoryId","version")}
        with patch("cloudru.complete",return_value="Хорошо.") as provider:
            plain=self.api("send",**self.body("","Привет"))
            self.assertNotIn("turnSignals",plain)
            b=self.body(plain["id"],"Расскажи",memory=[ref],memoryConfirmed=True)
            fresh=self.api("send",**b)
            ids=self.api("history",id=fresh["id"],includeIds=True)["messages"]
            self.assertEqual(fresh["turnSignals"],dict(assistantId=ids[-1]["messageId"],memoryCount=1,recallCount=0,checkpoint=False,habitCandidate=False))
            self.assertNotIn("turnSignals",self.api("send",**b))
            self.assertNotIn("turnSignals",self.api("request-status",requestId=b["requestId"])["result"])
            bad=self.body(fresh["id"],"Расскажи",memory=[ref])
            with self.assertRaises(HTTPError) as err:self.api("send",**bad)
            err.exception.close()
            self.assertEqual(provider.call_count,2)

    def test_habit_pulse_only_when_created_by_exact_exchange(self):
        self.api("connect",key=test_chat.KEY)
        with patch("cloudru.complete",return_value="Какой жанр? Какой жанр?") as provider:
            cid=self.api("send",**self.body("","Обсудим главу?"))["id"]
            first=self.api("send",**self.body(cid,"Ты повторила вопрос."));self.assertNotIn("turnSignals",first)
            self.api("send",**self.body(cid,"Обсудим книгу?"))
            b=self.body(cid,"Ты опять повторила вопрос.")
            result=self.api("send",**b);sig=result["turnSignals"]
            self.assertTrue(sig["habitCandidate"])
            self.assertEqual(sig["memoryCount"],0)
            messages=self.api("history",id=cid,includeIds=True)["messages"]
            self.assertEqual(sig["assistantId"],messages[-1]["messageId"])
            e=next(x for x in self.api("experience-list")["entries"] if x["detail"]=="observed-habit")
            self.assertEqual(sig["habitId"],e["experienceId"])
            self.assertNotIn("turnSignals",self.api("send",**b))
            self.assertNotIn("turnSignals",self.api("send",**self.body(cid,"Красиво!")))
            self.assertEqual(provider.call_count,5)

    def test_failed_decoration_does_not_discard_successful_send(self):
        self.api("connect",key=test_chat.KEY)
        import sqlite3
        with patch("cloudru.complete",return_value="Какой жанр? Какой жанр?") as provider:
            cid=self.api("send",**self.body("","Обсудим главу?"))["id"]
            self.api("send",**self.body(cid,"Ты повторила вопрос."))
            self.api("send",**self.body(cid,"Обсудим книгу?"))
            b=self.body(cid,"Ты опять повторила вопрос.")
            # Fail only the optional source inspection after the durable answer.
            with patch("growth_profile._basis",side_effect=sqlite3.OperationalError) as fault:
                r=self.api("send",**b)
                self.assertEqual(fault.call_count,1)
            self.assertNotIn("turnSignals",r)
            self.assertEqual(self.api("request-status",requestId=b["requestId"])["status"],"complete")
            self.assertTrue(any(x["detail"]=="observed-habit" for x in self.api("experience-list")["entries"]))
            self.assertEqual(provider.call_count,4)
