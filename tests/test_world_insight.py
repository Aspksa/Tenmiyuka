"""Public-source annotation, scoped feedback and reversible evidence without network."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4
from world_insight import analyze,local_advice
from storage import Database


def row(i,host,quote,**extra):
    return dict(id=str(i),title="Atlas 32",url="https://"+host+"/a",excerpt=quote,kind="search-snippet",
                sourceDate="2025-01-01",dateKind="reported-publication",accessedAt="2026-03-03T10:00:00Z",**extra)

class Evidence(unittest.TestCase):
    def test_exact_agreement_not_votes_and_opposition_with_qualified_sources(self):
        yes="Формат JSON поддерживается."
        data=[row(1,"docs.python.org",yes),row(2,"python.org",yes),row(3,"arxiv.org",yes),
              row(4,"community.example.org","Формат JSON не поддерживается."),
              row(5,"x.com","По слухам. "+yes),row(6,"ozon.ru","Промокод. "+yes),row(7,"apnews.com","Если формат JSON не поддерживается?")]
        r=analyze(data,"Python",span="month")
        self.assertEqual([x["type"] for x in r["sources"]],["official","unknown","research","forum","social","market","media"])
        a,=r["agreements"];self.assertEqual(len(a["sourceIds"]),2);self.assertEqual(a["quote"],yes)
        self.assertEqual(r["conflicts"][0]["quotes"],[yes,"Формат JSON не поддерживается."])
        self.assertEqual(r["sources"][4]["flags"],["rumor"]);self.assertEqual(r["sources"][5]["flags"],["promotion"])
        self.assertEqual(r["sources"][0]["freshness"]["status"],"outside-window")
        self.assertFalse(analyze(data[:2],"Python")["agreements"])

    def test_price_quote_currency_product_and_source_validation(self):
        rows=[row(1,"a.example.org","Модель: Atlas 32 — 1 250,50 ₽."),row(2,"example.net","Atlas 32: 990 RUB."),
              row(3,"c.example.com","Atlas 32: 25 EUR."),row(4,"d.example.ai","Atlas 33: 900 RUB."),
              row(5,"apnews.com","Цена: 120 CNY."),row(6,"vk.com","Atlas 32: от 100 до 150 USD."),
              row(7,"arxiv.org","Atlas 32: $80"),row(8,"elsewhere.org","Atlas 32: 1200 RUB/месяц.")]
        out=analyze(rows,"Atlas 32")
        pair,=out['priceComparisons'];self.assertEqual((pair['product'],pair['currency'],pair['amounts']),('Atlas 32','RUB',['1250.50','990']))
        self.assertEqual([o['sourceId'] for o in out['prices']],['1','2','3','4','5'])
        self.assertIsNone(out['prices'][-1]['product'])
        self.assertNotIn("250,50",str(analyze(rows,"Atlas",secret="250,50")))
        self.assertFalse(analyze(rows,"моя почта persona@example.org")['sources'])
        one=row(1,"example.org","Глава.");one.pop("accessedAt");self.assertIsNone(analyze([one],"глава")["sources"][0]["freshness"]["ageDays"])

    def test_readonly_exact_topic_feedback_with_scope_retraction_and_deletion(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup);db=Database(Path(tmp.name));db.initialize()
        def receipt(query,provider,n,status):
            key=uuid4().hex;cid=db.append_turn("", "Начало","Ответ","model/a")
            db.reserve_request(key,"fp","owner",world_digest=key)
            items=[row(1,"example.org","Фрагмент без секретов."),row(2,"example.net","Второй фрагмент.")][:n]
            db.append_turn(cid,"Вопрос","Ответ с проверкой","model/a",request_id=key,owner="owner",
                world=dict(digest=key,provider=provider,destination="https://public.example.org/search",query=query,
                           sources=items,text="Выбранные выдержки"))
            mid=db.messages(cid,include_ids=True)[-1]['messageId'];db.world_receipt(cid,mid,feedback=status,note="");return cid,mid
        c,mid=receipt("Тема","searxng",1,"supported")
        c2,_=receipt("Тема","searxng",2,"incorrect");receipt("Другая","searxng",1,"incorrect");receipt("Тема","wiki-ru",1,"incorrect")
        with db._write() as con:
            r=row(1,"example.org","Сохранённая публичная версия.");con.execute(
                "INSERT INTO world_sources(id,version,provider,query,url,checked_at,record_json) VALUES('xyz',2,'searxng','Тема',?,?,?)",
                (r["url"],r["accessedAt"],json.dumps(r,ensure_ascii=False)))
        def advice():return local_advice(db,"Тема",provider="searxng")
        a=advice();self.assertEqual(a["reviewed"],2);self.assertEqual(a["saved"][0]["version"],2)
        self.assertEqual(a["sourcePatterns"],[dict(publisher="example.org",supported=1,incorrect=0,uncertain=0)])
        self.assertFalse(local_advice(db,"Тема")["reviewed"]);self.assertFalse(local_advice(db,"Тема",secret="Тема",provider="searxng")["saved"])
        db.world_receipt(c,mid,feedback="unchecked",note="");self.assertEqual(advice()["reviewed"],1)
        db.delete_conversation(c2);self.assertEqual(advice()["reviewed"],0)
if __name__=="__main__":unittest.main()
