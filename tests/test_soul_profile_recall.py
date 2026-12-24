"""Cross-model character recall remains local, source-bound and consented."""
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError
from uuid import uuid4
import test_chat

class SoulProfileRecall(TestCase):
    api=test_chat.ChatTests.api
    setUp=test_chat.ChatTests.setUp
    def accept(self,cid):
        rows=self.api("experience-list",conversationId=cid)["entries"]
        self.assertEqual(len(rows),1)
        return self.api("experience-accept",experienceId=rows[0]["experienceId"])["entry"]
    def test_confirmed_character_profile_and_current_author_conflict(self):
        old="По замыслу Тэнмиюка считает в споре важнее всего быстроту решения."
        revised="По замыслу Тэнмиюка после поспешного решения на совете вместо быстроты в споре ценит умение слушать."
        dream="По замыслу Тэнмиюка мечтает собрать атлас исчезающих говоров."
        cid=self.db.append_turn("",old,"Принято.","test/model")
        saved=self.accept(cid)
        self.db.append_turn(cid,dream,"Принято.","test/model")
        d=self.accept(cid)
        pending="По замыслу Тэнмиюка любит оставлять на полях книг маленькие рисунки."
        self.db.append_turn(cid,pending,"Принято.","test/model")
        self.api("connect",key=test_chat.KEY)
        q="Расскажи о своём внутреннем мире"
        with patch("cloudru.complete",return_value="Ответ") as provider:
            rows=self.api("recall-preview",id="",text=q,model="test/other")["memories"]
            self.assertIn(saved["memoryId"],{x["memoryId"] for x in rows})
            self.assertIn(d["memoryId"],{x["memoryId"] for x in rows})
            self.assertFalse(any("рисунки" in x["text"] for x in rows))
            self.assertFalse(provider.called)
            p=self.api("recall-preview",id="",text=revised,model="test/model")
            self.assertEqual([x["memoryId"] for x in p["conflicts"]],[saved["memoryId"]])
            self.assertNotIn(saved["memoryId"],{x["memoryId"] for x in p["memories"]})
            ref=dict(memoryId=saved["memoryId"],version=next(x["version"] for x in rows if x["memoryId"]==saved["memoryId"]))
            with self.assertRaises(HTTPError) as err:
                self.api("send",id="",text=revised,model="test/model",confirmed=True,requestId=str(uuid4()),memory=[ref],memoryConfirmed=True)
            self.assertEqual(err.exception.code,409);err.exception.close();self.assertFalse(provider.called)
            with self.assertRaises(HTTPError) as err:
                self.api("send",id="",text=q,model="test/model",confirmed=True,requestId=str(uuid4()),memory=[ref])
            err.exception.close();self.assertFalse(provider.called)
            self.api("send",id="",text=q,model="test/model",confirmed=True,requestId=str(uuid4()),memory=[ref],memoryConfirmed=True)
            self.assertEqual(provider.call_count,1)
            sent=provider.call_args.args[-1][-1]["content"]
            self.assertIn(old,sent);self.assertNotIn(dream,sent)
            self.api("memory-revoke",**ref)
            self.assertNotIn(saved["memoryId"],{x["memoryId"] for x in self.api("recall-preview",id="",text=q)["memories"]})
