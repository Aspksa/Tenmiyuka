"""Finite line/prop regression cases; no provider, ranking claims or raw narration in checkpoints."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cloudru import ChatError
from persona_reply import canon_conflict, review_reply
from scene_checkpoints import SceneCheckpoints
from scene_continuity import scene_hint
from storage import Database


def pair(user,assistant="Хорошо."):
    return [{"role":"user","content":user},{"role":"assistant","content":assistant}]


class Lines(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.db=Database(Path(tmp.name));self.db.initialize();self.cp=SceneCheckpoints(self.db)

    def put(self,cid,u,a="Хорошо."):
        return self.db.append_turn(cid,u,a,"test")

    def get(self,cid,text=None):
        return self.cp.preview(cid,text)["checkpoint"]

    def test_isolated_stories_retrieve_only_named_thread_confirm_source(self):
        cid=self.put("","В нашей сцене открой линию письма: мы в библиотеке. Письмо запечатано. На столе лежит медальон. MARKER_A.",
                     "Ты вскрыл письмо. Ты любишь меня.")
        self.put(cid,"Открой линию ключа: мы в саду. У меня ключ. Ключ сломан.")
        for _ in range(14):self.put(cid,"Дальше")
        now=self.get(cid,"Дальше")
        self.assertIn("Ключ: у персонажа пользователя",now["text"])
        text="Вернёмся к линии письма"
        old=self.get(cid,text)
        self.assertIn("«письмо»",old["text"]);self.assertIn("письмо — запечатано",old["text"])
        self.assertIn("Медальон: на столе",old["text"])
        for bad in ("сломан","MARKER","вскрыто","саду","любишь"):
            self.assertNotIn(bad,old["text"])
        with self.assertRaises(ChatError):self.cp.context(old,cid,False,text)
        with self.assertRaises(ChatError):self.cp.context(old,cid,True,"Вернёмся к линии ключа")
        self.assertEqual(self.cp.context(old,cid,True,text),old["text"])
        self.put(cid,text,"Я вскрыла письмо.")
        with self.assertRaises(ChatError):self.cp.context(old,cid,True,text)
        current=self.get(cid); self.assertIn("письмо — вскрыто",current["text"])
        self.assertNotIn("запечатано",current["text"])
        self.put(cid,"Заверши линию письма.")
        self.assertIsNone(self.get(cid,text))
        self.assertEqual([(i["name"],i["status"]) for i in self.cp.lines(cid)],[("ключ","paused"),("письмо","closed")])
        self.assertIn("ключ — сломан",self.get(cid,"Продолжи линию ключа")["text"])
        self.assertIsNone(self.get(cid,"Вне роли, продолжи линию ключа"))
        self.put(cid,"Проверь код")
        self.assertIsNone(self.get(cid,"Продолжи линию ключа"))

    def test_nonfiction_new_frame_source_edits_and_foreign_conversation(self):
        not_scene=self.put("", "Открой линию ключа: у меня ключ.", "Я взяла письмо.")
        self.assertIsNone(self.get(not_scene))
        cid=self.put("","Сцена: открой линию ключа: у меня ключ.")
        first=self.get(cid)
        self.put(cid,"Начни линию встречи: мы на кухне.")
        with self.assertRaises(ChatError):self.cp.context(first,not_scene,True)
        with self.db._write() as c:
            c.execute("UPDATE messages SET content='Другое' WHERE conversation_id=? AND id=?",(cid,first["firstMessageId"]))
            self.assertEqual(c.execute("SELECT COUNT(*) FROM scene_lines WHERE cid=?",(cid,)).fetchone()[0],0)
        self.assertIsNone(self.get(cid,"Вернёмся к линии ключа"))
        self.put(cid,"Сцена: открой линию двора: мы в саду.")
        self.put(cid,"Новая сцена: открой линию ключа: мы в библиотеке.")
        self.assertIsNone(self.get(cid,"Вернёмся к линии двора"))
        self.put(cid,"Стоп")
        self.assertIsNone(self.get(cid,"Вернёмся к линии ключа"))

    def test_room_continuity_without_teleporting_a_prop(self):
        h=pair("Сцена: мы в саду. У двери лежит кольцо. Дверь заперта.")
        h+=pair("Мы перешли в библиотеку. Медальон открыт. Я держу письмо.", "Я вскрыла письмо.")
        now=scene_hint("Где медальон?",h)
        self.assertIn("медальон — открыт",now)
        self.assertNotIn("Кольцо:",now);self.assertNotIn("дверь заперта",now);self.assertNotIn("вскрыто",now)
        h+=pair("Мы перешли в сад.")
        now=scene_hint("Где кольцо?",h)
        self.assertIn("Кольцо: у двери",now);self.assertIn("дверь заперта",now)
        h+=pair("У меня кольцо.")
        h+=pair("Мы перешли в библиотеку.")
        now=scene_hint("Где кольцо?",h)
        self.assertIn("Кольцо: у персонажа пользователя",now);self.assertNotIn("Кольцо: у двери",now)

    def test_explicit_canon_conflict_not_a_story_or_freeform_note(self):
        for text in ("Канон Тэнмиюки: 20 хвостов","Тэнмиюка имеет ровно 25 хвостов.","У Тэнмиюки по канону ровно 4 хвоста"):
            self.assertTrue(canon_conflict(text))
        for text in ("Канон Тэнмиюки: 30 хвостов","Канон Мирай: 4 хвоста",
                     "«Тэнмиюка имеет ровно 25 хвостов»","Сцена: у Тэнмиюки всего два видимых хвоста",
                     "А если у Тэнмиюки по канону ровно 5 хвостов?", "Альтернативный сюжет.\nКанон Тэнмиюки: 20 хвостов"):
            self.assertFalse(canon_conflict(text))

    def test_director_and_canon_apply_only_in_fiction(self):
        hist=pair("Сцена: мы на балконе.")
        for cue,fragment in [("Усиль напряжение","препятствие"),("Добавь неожиданный поворот","новое объяснение"),
                             ("Покажи мысли королевы","Не приписывай"),("Крупный план","одной значимой детали")]:
            self.assertIn(fragment,scene_hint(cue,hist))
            self.assertFalse(scene_hint(cue))
            self.assertFalse(scene_hint(cue,hist+pair("Стоп")))
        body="*Тэнмиюка расправила все свои 12 хвостов.*"
        self.assertEqual(review_reply("Продолжи сцену",body,hist),"*Тэнмиюка расправила все свои 30 хвостов.*")
        self.assertEqual(review_reply("Проверь код",body,hist),body)
        for original in ("*Тэнмиюка расправила 12 хвостов.*","*Мирай расправила 6 хвостов.*","«Тэнмиюка расправила 12 хвостов».","Тэнмиюка расправила 2 видимых хвоста."):
            self.assertEqual(review_reply("Продолжи сцену",original,hist),original)
        good="Я Тэнмиюка, тридцатихвостая королева-лисица; Мирай — шестихвостая. Она сказала: «У меня 6 хвостов»."
        self.assertEqual(review_reply("Кто ты?",good),good)
