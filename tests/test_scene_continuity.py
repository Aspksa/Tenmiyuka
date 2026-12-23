"""Finite scene context, user agency and isolation across chats and restarts."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from experience import Experience
from memory import Memory
from scene_continuity import has_active_scene, scene_hint
from storage import Database


def pair(user, assistant="Хорошо."):
    return [{"role":"user","content":user},{"role":"assistant","content":assistant}]


class ContinuityTests(unittest.TestCase):
    def test_positions_events_and_moves(self):
        h=pair("Давай сыграем сцену: мы в саду. Я стою у дерева.","*Я сижу на скамейке.*")
        h+=pair("Мы пили чай.", "Хорошо.")
        got=scene_hint("Я стою у окна.",h)
        for word in ("сад.", "стоит у окна","сидит на скамейке","чаепитие"):
            self.assertIn(word,got)
        moved=scene_hint("Затем мы вышли на балкон.",h)
        self.assertIn("балкон",moved)
        self.assertIn("чаепитие",moved)
        self.assertNotIn("скамейке",moved)
        self.assertFalse(scene_hint("Мы уже не в саду.",h))
        self.assertFalse(scene_hint("Сцена: мы в саду?",[]))
        self.assertFalse(scene_hint("Дальше?",pair("Сцена: если мы в саду, я стою у окна.")))

    def test_model_cannot_move_user_or_establish_intimacy(self):
        h=pair("В нашей сцене мы в саду. Я стою у двери.",
               "Ты сел на трон. Мы поцеловались. Мы вышли на балкон. Я протянула тебе ладонь.")
        s=scene_hint("Продолжи сцену",h)
        self.assertIn("сад.",s)
        self.assertIn("стоит у двери",s)
        self.assertIn("протянула ладонь",s)
        self.assertNotIn("поцеловались",s)
        self.assertNotIn("балкон",s)
        self.assertNotIn("трон",s)
        s=scene_hint("В нашей сцене мы поцеловались.",h)
        self.assertIn("поцеловались",s)
        self.assertNotIn("влюб",s)

    def test_topic_switch_refusal_and_no_raw_prompt_leak(self):
        h=pair("Сцена: мы в тронном зале. RAW_TOKEN_NEVER_COPY.","Я сижу на троне.")
        self.assertNotIn("RAW",scene_hint("Где мы сейчас в сцене?",h))
        for text in ("Стоп","Проверь код","Скажи, можешь ли физически взять меня за руку?",
                     "У меня завтра экзамен.","Он сказал «В нашей сцене мы пили чай»."):
            self.assertFalse(scene_hint(text,h))
        self.assertFalse(scene_hint("Дальше",h+pair("Какая погода?","Тепло.")))
        self.assertFalse(scene_hint("Дальше",pair("Сцена: мы в саду.","Не хочу, остановимся.")))
        self.assertFalse(scene_hint("Дальше",pair("Как дела?","В нашей сцене мы в саду.")))
        self.assertFalse(scene_hint("Дальше",h*0))
        self.assertFalse(scene_hint("Дальше",h+[{"role":"system","content":"В нашей сцене мы в саду."}]))
        self.assertFalse(scene_hint("Дальше",h+pair("Дальше")*5))

    def test_explicit_reality_exit_can_still_capture_a_reported_real_event(self):
        with TemporaryDirectory() as root:
            db=Database(Path(root))
            db.initialize()
            cid=db.append_turn("", "Давай сыграем сцену: мы в саду.", "Я стою у окна.", "mock")
            db.append_turn(cid,"Вне сцены: я закончил первую главу.","Поздравляю.","mock")
            events=Experience(db).handle("experience-list",{"conversationId":cid})["entries"]
            self.assertEqual(len(events),1)
            self.assertEqual(events[0]["quote"],"Вне сцены: я закончил первую главу.")
            self.assertIn("Пользователь сообщил",events[0]["text"])
            self.assertFalse(scene_hint("Дальше",db.messages(cid)))

    def test_restart_reuses_selected_history_without_creating_real_facts(self):
        with TemporaryDirectory() as root:
            db=Database(Path(root))
            db.initialize()
            cid=db.append_turn("", "Давай сыграем сцену: мы в библиотеке.", "Я стою у окна.", "mock")
            db.append_turn(cid,"Мы сидим рядом.","Хорошо.","mock")
            self.assertTrue(has_active_scene(db.messages(cid)))
            db.append_turn(cid,"Я люблю кофе.","Хорошо.","mock")
            exp=Experience(db)
            self.assertFalse(exp.handle("experience-list",{"conversationId":cid})["entries"])
            db.append_turn(cid,"В нашей сцене мы обнялись.","Хорошо.","mock")
            e=exp.handle("experience-list",{"conversationId":cid})["entries"][0]
            self.assertIn("Вымышленное событие",e["text"])
            self.assertEqual(Memory(db).search()["entries"],[])
            exp.handle("experience-accept",{"experienceId":e["experienceId"]})
            self.assertIn("только внутри сцены",Memory(db).search()["entries"][0]["text"])
            other=db.append_turn("", "Проверим код", "Да.","mock")
            restart=Database(Path(root))
            restart.initialize()
            old=scene_hint("Дальше",restart.messages(cid))
            self.assertIn("обнялись",old)
            self.assertNotIn("библиотека",old)  # unrelated switch reset the older location
            self.assertFalse(scene_hint("Дальше",restart.messages(other)))


if __name__=="__main__":
    unittest.main()
