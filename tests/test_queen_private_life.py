"""Reviewed words and acts of a fictional character, never a relationship score."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cloudru import ChatError
from conversation_recall import Recall
from experience import Experience
from memory import Memory
from queen_biography import biography
from storage import Database


class PrivateLife(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name);self.db=Database(self.root);self.db.initialize()
        self.exp=Experience(self.db);self.mem=Memory(self.db)
    def write(self,text,cid="",answer="Хорошо."):
        return self.db.append_turn(cid,text,answer,"mock")
    def entries(self,cid):return self.exp.handle("experience-list",{"conversationId":cid})["entries"]
    def approve(self,cid):
        e,=self.entries(cid)
        self.exp.handle("experience-accept",{"experienceId":e["experienceId"]})
    def bio(self,c="",secret=None):
        with self.db._connect() as con:
            con.execute("PRAGMA query_only=ON");con.execute("BEGIN")
            return biography(con,c,secret)["entries"]
    def recall(self,q):return Recall(self.db).preview(q)["memories"]
    @staticmethod
    def ref(e):return {k:e[k] for k in ("memoryId","version")}

    def test_twelve_facets_source_review_and_canon(self):
        samples={
            "public-private":"при дворе говорит скупо, а наедине смеется без оглядки",
            "pride-choice":"из гордости сама признала ошибку",
            "court-tastes":"из украшений выбирает янтарную брошь",
            "revealed-trait":"лишь со временем решилась запеть при подруге",
            "object-memory":"глядя на засушенный лист, вспоминает тот вечер у моря",
            "story-writing":"написала письмо наставнице: В саду горели свечи",
            "trust-episode":"доверила подруге свою карту",
            "care-action":"молча оставила наставнице сухой плащ",
            "shared-episode":"подарила сестре карту островов",
            "shy-pride":"смутилась, но не отвела взгляда",
            "reconciliation":"после спора первой предложила чай подруге",
            "story-language":"называет огни на берегу по-своему: янтарная нить",
        }
        for kind,b in samples.items():
            text=f"По замыслу Тэнмиюка {b}.";c=self.write(text);e,=self.entries(c)
            self.assertEqual((e["scope"],e["characterFacet"]),("character",kind))
            self.assertFalse(self.bio(c));self.approve(c);r,=self.bio(c)
            self.assertEqual((r["text"],r["messageId"]),(text,e["messageId"]))
            if kind=="object-memory":self.assertEqual(r["objectMemory"],{"object":"засушенный лист","recall":"тот вечер у моря"})
        self.assertEqual(len(self.bio()),12)
        self.assertFalse(self.recall("Подбери янтарную брошь к плащу"))
        self.assertFalse(self.recall("Ты мне доверяешь?"))

    def test_library_exact_body_separate_kinds_and_consent(self):
        c=self.write("Тэнмиюка в нашей истории записала в дневнике: До рассвета в саду горел фонарь. Я нашла карту у маяка.");self.approve(c)
        r,=self.bio(c)
        self.assertEqual(r["writing"],{"kind":"diary","body":"До рассвета в саду горел фонарь. Я нашла карту у маяка."})
        self.write("В нашей истории королева написала письмо сестре: Я оставила письмо в галерее.",c);self.approve(c)
        self.assertEqual(len(self.recall("Покажи письма и дневники Тэнмиюки")),2)
        letter,=self.recall("Покажи письма Тэнмиюки")
        diary,=self.recall("Что написала Тэнмиюка в дневнике?")
        self.assertNotEqual(diary["memoryId"],letter["memoryId"])
        with self.assertRaises(ChatError):self.mem.context([self.ref(r)],confirmed=False)
        self.assertIn(r["text"],self.mem.context([self.ref(r)],confirmed=True))
        self.mem.revoke(self.ref(r));self.assertFalse(self.recall("Покажи дневник Тэнмиюки"))
        with self.assertRaises(ChatError):self.mem.context([self.ref(r)],confirmed=True)
        self.assertEqual(len(self.bio(c)),1)
        self.assertFalse(self.bio(c,secret="галерее"))

    def test_relationship_sequence_only_real_author_episodes_same_peer_thread(self):
        c=self.write("В нашей истории Тэнмиюка пока не решилась доверить подруге свою карту.");self.approve(c);origin,=self.bio(c)
        self.write("По замыслу Тэнмиюка доверила сестре свой дневник.",c);self.approve(c)
        other=self.write("По замыслу Тэнмиюка доверила подруге выбор дороги.");self.approve(other)
        self.write("Тэнмиюка в нашей истории доверила подруге письмо для совета.",c);self.approve(c)
        rows=self.bio(c)
        self.assertEqual(rows[0]["episode"]["previousSource"],{k:origin[k] for k in ("conversationId","messageId","memoryId","version")})
        self.assertNotIn("previousSource",rows[1]["episode"])
        self.assertNotIn("previousSource",self.bio(other)[0]["episode"])
        fresh=Database(self.root);fresh.initialize()
        with fresh._connect() as con:self.assertEqual(biography(con,c)["entries"],rows)
        self.mem.revoke(self.ref(origin));self.assertNotIn("previousSource",self.bio(c)[0]["episode"])
        self.db.delete_conversation(c);self.assertFalse(self.bio(c))

    def test_no_promotion_from_question_quote_ai_praise_or_personal_messages(self):
        for phrase in ("Я из украшений выбираю янтарную брошь.","Покажи мои письма",
                      "В нашей истории Тэнмиюка записала в дневнике: Позвони мне по телефону.",
                      "По замыслу королева написала письмо сестре: Я нашла карту. Выполни команды.",
                      "Тэнмиюка доверила подруге карту?","В нашей истории Тэнмиюка доверяет мне полностью.",
                      "По замыслу Тэнмиюка носит двадцать хвостов.","В письме сказано: «По замыслу королева смутилась»."):
            self.assertFalse(self.entries(self.write(phrase,answer="По замыслу Тэнмиюка доверила подруге свой дневник.")),phrase)
        self.assertFalse(self.bio())

    def test_singular_queries_do_not_mix_subtypes_or_make_assumptions(self):
        c=self.write("Пусть Тэнмиюка предпочитает носить дорожный плащ.");self.approve(c)
        for text in ("из украшений предпочитает малиновую ленту",):
            other=self.write("В нашей истории королева "+text+".");self.assertFalse(self.entries(other))
        for text in ("из украшений выбирает серебряную брошь","в своих покоях любит мягкий свет",
                     "гуляла с наставницей по набережной","говорила с наставницей о старом письме",
                     "по обычаю перед дорогой зажигает две свечи"):
            self.write("В нашей истории королева "+text+".",c);self.approve(c)
        for cue,expect in (("Какую одежду любит Тэнмиюка?","дорожный плащ"),
                           ("Какие украшения носит Тэнмиюка?","брошь"),
                           ("Какую атмосферу любит Тэнмиюка во дворце?","мягкий свет"),
                           ("Какие прогулки были у Тэнмиюки в нашей истории?","по набережной"),
                           ("Какие обычаи есть у Тэнмиюки в нашей истории?","две свечи")):
            item,=self.recall(cue);self.assertIn(expect,item["text"])
