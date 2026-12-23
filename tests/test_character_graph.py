"""Portable SQLite acceptance tests for local, opt-in character development."""
from pathlib import Path
import tempfile
import unittest

from cloudru import ChatError
from dialogue_context import context_hint
from experience import Experience
from memory import Memory
from memory_graph import graph
from storage import Database


class CharacterGraph(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db=Database(Path(tmp.name)); self.db.initialize()
        self.x=Experience(self.db); self.notes=Memory(self.db)

    def put(self,user,reply="Хорошо.",cid=""):
        return self.db.append_turn(cid,user,reply,"mock")

    def get(self,cid):
        return self.x.handle("experience-list",{"conversationId":cid})["entries"]

    def review(self,entry,**kwargs):
        return self.x.handle("experience-accept",{"experienceId":entry["experienceId"],**kwargs})["entry"]

    def test_authored_fictional_taste_can_change_but_only_with_review_and_literal_reason(self):
        a="Пусть Тэнмиюка предпочитает прогулки в саду, потому что там тихо."
        cid=self.put(a)
        (old,)=self.get(cid)
        self.assertEqual((old["detail"],old["quote"],old["reason"]),("character",a,"там тихо."))
        self.assertFalse(graph(self.db)["nodes"])
        old=self.review(old)
        self.put("По замыслу Тэнмиюка теперь предпочитает вечера в библиотеке, так как там легко сосредоточиться.",cid=cid)
        (new,)=self.get(cid)
        old_ref=new["replacement"]
        self.assertEqual((old_ref["quote"],old_ref["messageId"],old_ref["sourceId"]),(a,old["messageId"],cid))
        with self.assertRaises(ChatError): self.review(new)
        self.assertIn("прогулки в саду",graph(self.db)["nodes"][0]["text"])
        self.review(new,replace={key:old_ref[key] for key in ("version","memoryId")})
        (node,)=graph(self.db)["nodes"]
        self.assertIn(new["reason"],node["text"])
        self.assertNotIn("прогулки в саду",node["text"])
        self.assertIn("не факт о хозяине",node["text"])
        self.notes.revoke(node)
        self.assertFalse(graph(self.db)["nodes"])
        for bad in ("В нашей истории королева предпочитает 40 хвостов.","В нашей истории королева предпочитает любовь.",
                    "Наверное, Тэнмиюка предпочитает чай.","Пусть Тэнмиюка предпочитает чай, потому что мой пароль abc.",
                    "В реальности Тэнмиюка обладает сознанием.","Тэнмиюка в сцене наливала чай."):
            self.assertFalse(self.get(self.put(bad)),bad)

    def test_spontaneous_idea_does_not_count_as_a_confirmed_character_trait(self):
        response="Как персонаж, я предпочитаю чай, потому что мне нравится аромат."
        cid=self.put("Какой напиток ты выберешь как персонаж?",response)
        self.assertFalse(self.get(cid))
        self.assertFalse(self.get(self.put("Это подходит характеру Тэнмиюки.")))
        self.put("Это подходит характеру Тэнмиюки.",cid=cid)
        (entry,)=self.get(cid)
        self.assertEqual((entry["priorQuote"],entry["quote"],entry["reason"]),(response,"Это подходит характеру Тэнмиюки.","мне нравится аромат."))
        self.assertLess(entry["priorMessageId"],entry["messageId"])
        self.assertFalse(graph(self.db)["nodes"])
        self.review(entry)
        # Its drink slot never conflicts with the user's own preferences.
        (personal,)=self.get(self.put("Я не люблю чай."))
        self.assertIsNone(personal["replacement"])
        unrelated=self.put("Выбери вкус.","Я предпочитаю знать пароль.")
        self.put("Это подходит характеру Тэнмиюки.",cid=unrelated)
        self.assertFalse(self.get(unrelated))

    def test_priority_and_conflict_by_explicit_cues_not_volume_or_repetition(self):
        cid=self.put("Важно для меня: я люблю кофе.")
        (e,)=self.get(cid); self.assertEqual(e["importance"],"important")
        self.review(e)
        (new,)=self.get(self.put("Я не люблю кофе!"))
        self.assertEqual(new["importance"],"ordinary")
        self.assertEqual(new["replacement"]["quote"],e["quote"])
        # A manually modified note cannot be overwritten by this old candidate.
        (note,)=self.notes.search()["entries"]
        self.notes.save({**note,"text":"Важна не крепость кофе, а аромат."})
        self.assertFalse(self.get(new["sourceId"])[0]["replacement"]["valid"])
        with self.assertRaises(ChatError):
            self.review(new,replace={"memoryId":note["memoryId"],"version":note["version"]})
        self.assertEqual(graph(self.db)["nodes"][0]["importance"],"ordinary")

    def test_associations_not_inferences_and_no_private_or_deleted_artifacts(self):
        def save(body,source=None):
            return self.notes.save({"kind":"fact","text":body,"sourceId":source})["entry"]
        cid=self.put("О чём пишем?")
        a=save("Рукопись лежит на столе.",cid)
        b=save("Принята новая глава.",None)
        c=save("Часы на полке.",cid)
        d=save("Личный адрес дома: тестовая улица.")
        visible=graph(self.db)
        nodes={n["memoryId"] for n in visible["nodes"]}
        self.assertEqual(nodes,{a["memoryId"],b["memoryId"],c["memoryId"]})
        self.assertNotIn(d["memoryId"],nodes)
        by_pair={frozenset((e["source"],e["target"])):e["reason"] for e in visible["edges"]}
        self.assertEqual(by_pair[frozenset((a["memoryId"],b["memoryId"]))],"Общая тема: книга")
        self.assertEqual(by_pair[frozenset((a["memoryId"],c["memoryId"]))],"Один диалог-источник")
        self.notes.revoke(a)
        self.assertFalse(graph(self.db)["edges"])
        for i in range(32): save("Глава про сад номер "+str(i),cid)
        view=graph(self.db)
        self.assertTrue(view["more"])
        self.assertLessEqual(len(view["nodes"]),12)
        self.assertLessEqual(len(view["edges"]),24)

    def test_scope_and_delivery(self):
        self.assertIn("художественном вкусе",context_hint("Что ты предпочитаешь как королева: чай или кофе?"))
        self.assertIn("оставил выбор",context_hint("Предложи сама"))
        self.assertNotIn("оставил выбор",context_hint("Без советов."))
        self.assertNotIn("художественном вкусе",context_hint("Проверь проект и объясни ошибку."))
        self.assertNotIn("художественном вкусе",context_hint("Я не знаю, что любит Тэнмиюка."))
