"""Recorded evidence and author controls, not scores for literary or model quality."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cloudru import ChatError
from scene_checkpoints import SceneCheckpoints
from scene_continuity import has_active_scene,scene_hint
from storage import Database


def pair(u,a="Хорошо."):
    return [{"role":"user","content":u},{"role":"assistant","content":a}]


class FictionalMeetings(unittest.TestCase):
    def test_witnesses_are_author_grounded_and_do_not_travel_with_characters(self):
        h=pair("Сцена: мы в тронном зале. Мы перед советом.")
        s=scene_hint("Покажи подтекст диалога",h)
        self.assertIn("слышат свидетели",s)
        h+=pair("Мы перешли в сад.","Мы наедине.")
        s=scene_hint("Покажи мысли королевы",h)
        self.assertNotIn("Они наедине",s);self.assertNotIn("перед советом",s)
        h+=pair("Мы наедине.","Я оставила место рядом.")
        s=scene_hint("Покажи сближение через поступок",h)
        self.assertIn("Один знак внимания уже показан",s);self.assertIn("не объявляй отношения взаимными",s)
        self.assertIn("Они наедине",scene_hint("Продолжи только диалогом",h))
        self.assertFalse(scene_hint("Покажи подтекст диалога",pair("Я закончил отчёт.")))
        self.assertFalse(has_active_scene(pair("Мы наедине.","Я оставила место рядом.")))
        self.assertFalse(scene_hint("Дальше",h+pair("Стоп.")))

    def test_proposal_not_permission_and_a_new_meeting_is_not_a_teleport(self):
        h=pair("Сцена: мы в покоях. Ключ лежит на столе. Тэнмиюка предложила встретиться в саду.",
               "Ты согласился встретиться в саду.")
        self.assertIn("ответ пока не показан",scene_hint("Дальше",h))
        wrong=h+pair("Я согласился потанцевать.")
        self.assertNotIn("Договорились",scene_hint("Дальше",wrong))
        s=scene_hint("Началась следующая встреча.",h)
        self.assertNotIn("Договорились",s);self.assertNotIn("Ключ: на столе",s)
        h+=pair("Я согласился встретиться в саду.")
        s=scene_hint("Началась следующая встреча.",h)
        self.assertIn("Итог прошлой встречи: Договорились встретиться в саду",s)
        for text in ("Место: сад","Место: покои","Ключ: на столе","Уже описано"):
            self.assertNotIn(text,s)
        self.assertIn("не согласие на новый жест",s)
        changed=h+pair("Я отказался встретиться в саду.")
        self.assertIn("Приглашение встретиться в саду отклонено",scene_hint("Началась следующая встреча.",changed))
        refused=pair("Сцена: Тэнмиюка предложила потанцевать.")+pair("Я отказался потанцевать.")
        self.assertIn("Приглашение потанцевать отклонено",scene_hint("Началась следующая встреча.",refused))
        direct=pair("Сцена: мы договорились поговорить после совета.")
        self.assertIn("Договорились поговорить после совета",scene_hint("Началась следующая встреча.",direct))

    def test_explicit_cause_and_twist_not_accusation_or_mind_reading(self):
        h=pair("В нашей сцене печать на письме надломлена. Тэнмиюка насторожилась из-за надломленной печати.")
        s=scene_hint("Добавь неожиданный поворот",h)
        self.assertIn("личность виновного не установлены",s);self.assertIn("Названная в сцене причина",s)
        h+=pair("Тэнмиюка успокоилась.","Ты расстроился.")
        s=scene_hint("Покажи мысли королевы",h)
        self.assertNotIn("Названная в сцене причина",s);self.assertNotIn("расстроился",s)
        self.assertFalse(scene_hint("Покажи мысли королевы",pair("Может, печать надломлена?")))
        generated=scene_hint("Дальше",pair("Сцена: мы в саду.","Я обрадовалась возвращению медальона."))
        self.assertIn("обрадовалась",generated)
        self.assertNotIn("медальон",generated)
        s=scene_hint("Покажи мысли королевы",pair("Сцена: мы на балконе.","«Я насторожилась из-за надломленной печати»."))
        self.assertNotIn("Названная в сцене причина",s)

    def test_older_meeting_exact_preview_not_copied_to_other_thread_or_chat(self):
        with TemporaryDirectory() as td:
            db=Database(Path(td));db.initialize();c=SceneCheckpoints(db)
            def put(u,a="Хорошо."): db.append_turn(cid,u,a,"test")
            cid=db.append_turn("","В нашей сцене открой линию встречи: мы перед советом. Тэнмиюка предложила встретиться в саду.","Я стою у окна.","test")
            put("Я согласился встретиться в саду.")
            for _ in range(52):put("Дальше.")
            boundary="Началась следующая встреча."
            self.assertFalse(scene_hint(boundary,db.messages(cid,limit=20)))
            cp=c.preview(cid,boundary)["checkpoint"]
            self.assertIn("Договорились встретиться в саду",cp["text"]);self.assertNotIn("у окна",cp["text"])
            self.assertNotIn("перед советом",cp["text"]);self.assertFalse(c.context(None,cid))
            with self.assertRaises(ChatError):c.context(cp,cid,False,boundary)
            self.assertEqual(c.context(cp,cid,True,boundary),cp["text"])
            put(boundary);put("Мы наедине.")
            with self.assertRaises(ChatError):c.context(cp,cid,True,boundary)
            self.assertIn("Итог прошлой встречи",c.preview(cid)["checkpoint"]["text"])
            put("Открой линию ключа: мы в зале.")
            self.assertNotIn("Договорились",c.preview(cid)["checkpoint"]["text"])
            other=db.append_turn("","Мы наедине.","Привет.","test")
            self.assertIsNone(c.preview(other)["checkpoint"])
            put("Проверь код")
            self.assertEqual(c.lines(cid),[])
