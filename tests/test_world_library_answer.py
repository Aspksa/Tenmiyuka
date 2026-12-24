"""Saved public material can ground an answer only after exact separate approval."""
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError
from uuid import uuid4
import test_chat
import world_research as wr

class LibraryAnswer(TestCase):
    api=test_chat.ChatTests.api
    def setUp(self):
        test_chat.ChatTests.setUp(self)
        self.api("connect",key=test_chat.KEY)
    def test_selected_saved_versions_ground_answer_without_new_search(self):
        text="Порт Владивостока"
        p=self.api("world-preview",text=text,query=text,provider="wiki-ru")
        with patch.object(wr,"_fetch_json",return_value={"query":{"pages":[{"title":text,"extract":"Открыли причал порта."}]}}) as get:
            r=self.api("world-search",query=text,provider="wiki-ru",previewDigest=p["previewDigest"],confirmed=True)
            saved=self.api("world-save",researchId=r["researchId"],sourceIds=[r["results"][0]["id"]],confirmed=True)["entries"][0]
            ref=dict(id=saved["id"],version=saved["version"])
            packet=self.api("world-library-use",text=text,model="test/model",conversationId="",refs=[ref],confirmed=True)
            self.assertEqual(packet["provider"],"library")
            self.assertEqual(get.call_count,1)
            ids=[packet["results"][0]["id"]]
            proof=self.api("world-approve",researchId=packet["researchId"],sourceIds=ids,text=text,model="test/model",conversationId="",confirmed=True)
            self.assertIn("не перепроверялись",proof["text"])
            self.assertIn(saved["url"],proof["text"])
            self.assertIn(saved["excerpt"],proof["text"])
            self.assertFalse(self.calls)
            b=dict(id="",model="test/model",text=text,confirmed=True,requestId=str(uuid4()),worldConfirmed=True,
                  world=dict(researchId=packet["researchId"],sourceIds=ids,digest=proof["digest"]))
            # A fresh separate receipt can ground a mock model answer, with no private history.
            self.db.append_turn("", "Секретный разговор о поездке", "Личные детали", "test/model")
            with patch("cloudru.complete",return_value="Открыли причал порта. "+saved["url"]) as gen:
                answered=self.api("send",**b)
                self.assertEqual(gen.call_count,1)
                self.assertEqual(answered["turn"]["assistant"]["worldResearch"]["provider"],"library")
                msgs=gen.call_args.args[-1]
                self.assertIn(saved["url"],msgs[-1]["content"]);self.assertNotIn("Личные детали",str(msgs))
            self.calls.clear()
            packet=self.api("world-library-use",text=text,model="test/model",conversationId="",refs=[ref],confirmed=True)
            ids=[packet["results"][0]["id"]]
            proof=self.api("world-approve",researchId=packet["researchId"],sourceIds=ids,text=text,model="test/model",conversationId="",confirmed=True)
            b.update(requestId=str(uuid4()),world=dict(researchId=packet["researchId"],sourceIds=ids,digest=proof["digest"]))
            # A revoked source cannot still be dispatched with an older approval.
            self.api("world-remove",confirmed=True,**ref)
            with self.assertRaises(HTTPError) as err:self.api("send",**b)
            self.assertEqual(err.exception.code,409);err.exception.close()
            self.assertFalse(self.calls)
            self.assertEqual(get.call_count,1)
