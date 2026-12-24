"""Public saved material only; exercise the real save, removal and rating flow."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from cloudru import ChatError
from storage import Database
from world_library import recall, select_for_research
from world_research import WorldResearch


class Library(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = Database(self.root)
        self.db.initialize()
        self.world = WorldResearch(self.db)

    def put(self, subject, excerpt):
        args = dict(query=subject, provider='wiki-ru')
        preview = self.world.handle('world-preview',dict(args, text=subject))
        fixture = {'query':{'pages':[{'index':1,'title':subject,'extract':excerpt}]}}
        with patch('world_research._fetch_json', return_value=fixture):
            result = self.world.handle('world-search',dict(args,confirmed=True,previewDigest=preview['previewDigest']))
        return result

    def save(self, result, **extra):
        r = result['results'][0]
        return self.world.handle('world-save',dict(confirmed=True,researchId=result['researchId'],sourceIds=[r['id']],**extra))['entries'][0]

    def test_explicit_save_only_concept_match_exact_quote_and_revoke(self):
        result = self.put("Дорожная сводка", "Во Владивостоке закрыли трассу. Большая очередь.")
        query = "перекрытие дороги Владивостока"
        self.assertEqual(recall(self.db,query)['results'],[])
        self.db.append_turn('', query, "Приватная запись из чата", "model/a")
        self.save(result)
        newer = Database(self.root)
        with patch('world_research._fetch_json',side_effect=AssertionError):
            data = recall(newer,query)
            row, = data['results']
            self.assertEqual(row['match'],'concept')
            self.assertIn(row['excerpt'],result['results'][0]['excerpt'])
            self.assertIn(row['url'],data['context'])
            self.assertNotIn("Приватная запись",data['context'])
            self.assertEqual(recall(newer,"вулкан в Исландии")['results'],[])
            self.assertFalse(recall(newer,query,secret='очередь')['results'])
            with self.assertRaises(ChatError):
                recall(newer, "моя почта persona@example.org")
            self.world.handle('world-remove',dict(id=row['id'],version=row['version'],confirmed=True))
            self.assertFalse(recall(newer,query)['context'])

    def test_same_material_confirmed_answer_only_retraction_and_stale_version(self):
        result = self.put("Стоимость машины", "Цена автомобиля выросла.")
        stored = self.save(result)
        key=uuid4().hex; cid=self.db.append_turn("", "Начало","Ответ","model/a")
        self.db.reserve_request(key,"fp","owner",world_digest=key)
        self.db.append_turn(cid,"Вопрос","Ответ с проверкой","model/a",request_id=key,owner="owner",
             world=dict(digest=key,provider="wiki-ru",destination="https://ru.wikipedia.org/w/api.php",
                        query="Стоимость машины",sources=result['results'],text="Цитата"))
        mid=self.db.messages(cid,include_ids=True)[-1]['messageId']
        q="цена автомобиля"
        self.assertFalse(recall(self.db,q)['lessons'])
        self.db.world_receipt(cid,mid,feedback="supported",note="")
        self.assertEqual(recall(self.db,q)['lessons'][0]['supported'],1)
        self.db.world_receipt(cid,mid,feedback="unchecked",note="")
        self.assertFalse(recall(self.db,q)['lessons'])
        self.db.world_receipt(cid,mid,feedback="supported",note="")
        newer = self.put("Стоимость машины", "Цена автомобиля изменилась.")
        self.save(newer,replace=[dict(id=stored["id"],version=stored["version"])])
        self.assertFalse(recall(self.db,q)['lessons'])
        self.assertIn("изменилась",recall(self.db,q)['context'])

    def test_exact_saved_selection_changes_reject_all_and_preserves_quote(self):
        r=self.put("Дорожная сводка","Закрыли трассу. Длинный точный текст.")
        saved=self.save(r)
        ref={k:saved[k] for k in ("id","version")}
        self.assertEqual(select_for_research(self.db,[ref])[0]["excerpt"], saved["excerpt"])
        self.assertEqual(select_for_research(self.db,[ref])[0]["libraryId"], saved["id"])
        for bad in ([dict(ref,version=2)],[ref,ref],[dict(ref,version=True)],[dict(ref,excerpt="Замена")]):
            with self.assertRaises(ChatError):
                select_for_research(self.db,bad)
        with self.assertRaises(ChatError):
            select_for_research(self.db,[ref],secret="точный")
        updated=self.put("Дорожная сводка","Трассу открыли.")
        new=self.save(updated,replace=[ref])
        with self.assertRaises(ChatError):
            select_for_research(self.db,[ref])
        newref={k:new[k] for k in ("id","version")}
        self.assertEqual(select_for_research(self.db,[newref])[0]["excerpt"],"Трассу открыли.")
        self.world.handle("world-remove",dict(newref,confirmed=True))
        with self.assertRaises(ChatError):
            select_for_research(self.db,[newref])

class LibraryHttp(unittest.TestCase):
    def test_actual_loopback_dispatch_find_withdraw_without_cloud(self):
        import test_chat
        self.api = test_chat.ChatTests.api.__get__(self)
        test_chat.ChatTests.setUp(self)
        topic = "Порт Владивостока"
        preview = self.api("world-preview",text=topic,query=topic,provider="wiki-ru")
        with patch("world_research._fetch_json",return_value={
                "query":{"pages":[{"index":1,"title":topic,"extract":"В порту Владивостока открыли причал."}]}}) as fetch:
            result = self.api("world-search",query=topic,provider="wiki-ru",confirmed=True,previewDigest=preview["previewDigest"])
            self.assertFalse(self.api("world-library-recall",query=topic)["results"])
            self.api("world-save",researchId=result["researchId"],sourceIds=[result["results"][0]["id"]],confirmed=True)
            row,=self.api("world-library-recall",query=topic)["results"]
            self.assertIn("причал",row["excerpt"])
            self.api("world-remove",id=row["id"],version=row["version"],confirmed=True)
            self.assertFalse(self.api("world-library-recall",query=topic)["results"])
            self.assertEqual(fetch.call_count,1)
            self.assertFalse(self.calls)


if __name__ == "__main__":
    unittest.main()
