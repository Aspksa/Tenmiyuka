"""The fictional inner world is source-backed and model-independent, not a cloud-trained persona."""
import unittest
from uuid import uuid4
from unittest.mock import patch
from urllib.error import HTTPError
import test_chat


class SoulHTTP(unittest.TestCase):
    setUp=test_chat.ChatTests.setUp
    api=test_chat.ChatTests.api

    def send(self,cid,text,**more):
        return self.api("send",id=cid,text=text,model="test/model",confirmed=True,requestId=str(uuid4()),**more)

    def bio(self):return self.api("memory-ledger")["evolution"]["profile"]["biography"]["entries"]

    def test_literal_author_biography_requires_review_and_exact_memory_consent(self):
        self.api("connect",key=test_chat.KEY)
        dream="По замыслу Тэнмиюка мечтает увидеть далёкое море."
        childhood="В нашей истории в детстве Тэнмиюка рисовала карты."
        with patch("cloudru.complete",return_value="Хорошо.") as provider:
            cid=self.send("",dream)["id"]
            self.send(cid,childhood)
            self.assertFalse(self.bio())
            self.assertFalse(self.api("recall-preview",text="О чём мечтает Тэнмиюка?",id="",model="test/model")["memories"])
            pending=self.api("experience-list")["entries"]
            self.assertEqual({e["characterFacet"] for e in pending},{"dream","childhood"})
            for e in pending:self.api("experience-accept",experienceId=e["experienceId"])
            self.assertEqual({r["text"] for r in self.bio()},{dream,childhood})
            self.assertTrue(all(x["status"]=="confirmed" for x in self.bio()))
            (found,)=self.api("recall-preview",text="О чём мечтает Тэнмиюка?",id="",model="test/other")["memories"]
            self.assertIn(dream,found["text"])
            childhood_refs=self.api("recall-preview",text="Расскажи о своём детстве.",id="",model="test/model")["memories"]
            self.assertEqual(len(childhood_refs),1)
            self.assertIn(childhood,childhood_refs[0]["text"])
            self.assertFalse(self.api("recall-preview",text="Расскажи о моих мечтах.",id="",model="test/model")["memories"])
            self.assertFalse(self.api("recall-preview",text="Составь рабочий план про море.",id="",model="test/model")["memories"])
            self.assertEqual(provider.call_count,2)
        profile=self.api("memory-ledger")["evolution"]["profile"]
        self.assertEqual(len(profile["compass"]),4)
        self.assertEqual(profile["canon"]["tails"],30)
        ref={k:found[k] for k in ("memoryId","version")}
        with patch("cloudru.complete",return_value="Поговорим об этом." ) as mock:
            # Even a selected source must pass exact explicit confirmation.
            with self.assertRaises(HTTPError) as err:self.send("","О чём мечтаешь?",memory=[ref])
            err.exception.close()
            self.assertFalse(mock.called)
            self.send("","О чём мечтаешь?",memory=[ref],memoryConfirmed=True)
            self.assertIn(dream,mock.call_args.args[-1][-1]["content"])
            self.assertNotIn(childhood,mock.call_args.args[-1][-1]["content"])
        self.api("memory-revoke",**ref)
        self.assertEqual({r["text"] for r in self.bio()},{childhood})
        self.assertFalse(self.api("recall-preview",text="О чём мечтает Тэнмиюка?",id="",model="test/model")["memories"])
        with self.assertRaises(HTTPError) as err:self.send("","О чём мечтаешь?",memory=[ref],memoryConfirmed=True)
        err.exception.close()
        self.assertEqual(self.calls,[])
