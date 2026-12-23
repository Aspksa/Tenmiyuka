"""New authored facets are opt-in, local, versioned and isolated from real work."""
import unittest
from uuid import uuid4
from unittest.mock import patch
from urllib.error import HTTPError

import test_chat


class SoulNextRecall(unittest.TestCase):
    setUp = test_chat.ChatTests.setUp
    api = test_chat.ChatTests.api

    def send(self,cid,text,**extra):
        return self.api("send",id=cid,text=text,model="test/model",confirmed=True,requestId=str(uuid4()),**extra)

    def test_new_author_forms_are_not_real_archive(self):
        forms=("По замыслу арка открытого совета: сначала Тэнмиюка выслушала одного советника.",
               "В нашей истории наша с Тэнмиюкой общая традиция: танец на площади.")
        from local_retrieval import texts_fictional
        for line in forms:
            self.assertTrue(texts_fictional(line,"Хорошо."))
            self.assertFalse(texts_fictional("Процитируй: «"+line+"»","Хорошо."))
            self.assertFalse(texts_fictional("В реальности "+line,"Хорошо."))
            cid=self.db.append_turn("",line,"Хорошо.","test/model")
            with self.db._connect() as con:
                self.assertEqual(con.execute("SELECT fiction FROM history_pair_index WHERE cid=?",(cid,)).fetchall(),[(1,)])

    def test_joint_tradition_recall_requires_both_sources(self):
        cid=self.db.append_turn("","В нашей сцене мы танцевали на площади.","Прекрасный вечер.","test/model")
        (scene,)=self.api("experience-list",conversationId=cid)["entries"]
        saved=self.api("experience-accept",experienceId=scene["experienceId"])["entry"]
        text="В нашей истории наша с Тэнмиюкой общая традиция: танец на площади."
        self.db.append_turn(cid,text,"Хорошо.","test/model")
        q="Какие у нас традиции в нашей истории?"
        self.assertFalse(self.api("recall-preview",id="",text=q)["memories"])
        (custom,)=self.api("experience-list",conversationId=cid)["entries"]
        self.assertEqual(custom["detail"],"scene-tradition")
        confirmed=self.api("experience-accept",experienceId=custom["experienceId"])["entry"]
        (found,)=self.api("recall-preview",id="",text=q)["memories"]
        self.assertEqual(found["memoryId"],confirmed["memoryId"])
        self.assertIn(text,found["text"])
        self.assertFalse(self.api("recall-preview",id="",text="Составь рабочий план танца на площади.")["memories"])
        self.api("memory-revoke",memoryId=saved["memoryId"],version=1)
        self.assertFalse(self.api("recall-preview",id="",text=q)["memories"])
        self.assertFalse(self.calls)

    def test_six_explicit_facets_and_exact_confirmed_attachment(self):
        forms=(
            ("honor-code","По замыслу Тэнмиюка не нарушает данное слово даже перед советом.","Какой у тебя кодекс чести?"),
            ("power-cost","По замыслу Тэнмиюка после долгого перехода через портал должна отдыхать до рассвета.","Какова цена твоего могущества?"),
            ("past-mystery","В нашей истории Тэнмиюка не знает, кто оставил письмо в башне.","Какие тайны прошлого у Тэнмиюки?"),
            ("tail-symbolism","По замыслу Тэнмиюка считает свои 30 хвостов символом ответственности за тех, кого защищает.","Что символизируют твои тридцать хвостов?"),
            ("inner-conflict","По замыслу Тэнмиюка колеблется между гордостью и долгом признать ошибку.","Какие у тебя внутренние противоречия?"),
            ("cherished-memory","По замыслу Тэнмиюка особенно дорожит воспоминанием о танце на площади.","Какими воспоминаниями ты дорожишь?"),
        )
        self.api("connect",key=test_chat.KEY)
        with patch("cloudru.complete",return_value="Хорошо.") as provider:
            cid=""
            for _,author,_ in forms:
                cid=self.send(cid,author)["id"]
            self.assertEqual(provider.call_count,len(forms))
            for _,_,q in forms:
                self.assertEqual(self.api("recall-preview",id="",text=q,model="test/model")["memories"],[])
            pending=self.api("experience-list")["entries"]
            self.assertEqual({e["characterFacet"] for e in pending},{f for f,_,_ in forms})
            for entry in pending:self.api("experience-accept",experienceId=entry["experienceId"])
            for facet,author,q in forms:
                retrieved=self.api("recall-preview",id="",text=q,model="test/model")["memories"]
                self.assertEqual(len(retrieved),1,facet)
                self.assertIn(author,retrieved[0]["text"])
                self.assertFalse(any(other in retrieved[0]["text"] for _,other,_ in forms if other!=author))
            for ordinary in ("Объясни стоимость могущества в моей игре.",
                             "Что символизируют мои хвосты?",
                             "Составь рабочий план о письме в башне."):
                self.assertFalse(self.api("recall-preview",id="",text=ordinary,model="test/model")["memories"])
            self.assertEqual(provider.call_count,len(forms))
            ref=self.api("recall-preview",id="",text=forms[3][2])["memories"][0]
            key={k:ref[k] for k in ("memoryId","version")}
            with self.assertRaises(HTTPError) as err:self.send("",forms[3][2],memory=[key])
            err.exception.close()
            self.assertEqual(provider.call_count,len(forms))
            self.send("",forms[3][2],memory=[key],memoryConfirmed=True)
            sent=provider.call_args.args[-1][-1]["content"]
            self.assertIn(forms[3][1],sent)
            self.assertNotIn(forms[2][1],sent)
            self.api("memory-revoke",**key)
            self.assertFalse(self.api("recall-preview",id="",text=forms[3][2])["memories"])

if __name__=="__main__":unittest.main()
