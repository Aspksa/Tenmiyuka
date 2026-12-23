"""Ephemeral social delivery and opt-in historical appraisals; no actual model."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import conversation_recall as cr
from cloudru import ChatError
from dialogue_context import _HINTS, context_hint, scene_intent
from experience import Experience
from memory import Memory, _SELECT as NOTES
from storage import Database


def pair(user, answer):
    return [{"role":"user","content":user},{"role":"assistant","content":answer}]


class SocialRegisterTests(unittest.TestCase):
    def test_irony_vs_setback_vs_praise_not_mindreading(self):
        for phrase in ("Это сарказм.", "Ну отлично, я пошутил."):
            self.assertIn(_HINTS["irony"], context_hint(phrase))
        h=pair("Я не сдал экзамен.","Жаль.")
        self.assertIn(_HINTS["possible_irony"],context_hint("Ну просто замечательно!",h))
        self.assertIn(_HINTS["possible_irony"],context_hint("Прекрасно, опять всё сломалось."))
        for q, hist in (("Замечательно!", h), ("Ну просто замечательно!", pair("Получил права.","Поздравляю!")),
                        ("Ну просто замечательно!", pair("Я не сдал экзамен.", "Зато сегодня можно пересдать.")),
                        ("Ну просто замечательно!",pair("Что нового?", "Я не сдал экзамен.")),("😉", h),
                        ("Он написал: «это сарказм».",h),("Ну просто замечательно!",h+pair("Сменим тему.","Да."))):
            self.assertNotIn(_HINTS["irony"],context_hint(q,hist))
            self.assertNotIn(_HINTS["possible_irony"],context_hint(q,hist))
        self.assertNotIn(_HINTS["possible_irony"],context_hint("Ну просто замечательно!",h,resumed=True))
        self.assertIn(_HINTS["serious"],context_hint("Я не шучу!",h))
        self.assertIn(_HINTS["work"],context_hint("Объясни сарказм в примере."))
        self.assertNotIn(_HINTS["tease"], context_hint("Я шучу."))

    def test_opinion_voice_affection_and_literal_boundaries(self):
        self.assertIn(_HINTS["opinion"],context_hint("Ты бы как поступила, ответь подробно?"))
        self.assertIn(_HINTS["long_voice"],context_hint("Ты бы как поступила, ответь подробно?"))
        self.assertIn(_HINTS["dignity"],context_hint("Ответь как королева, но без церемоний."))
        self.assertIn(_HINTS["tease"],context_hint("Подколи меня по-доброму!"))
        self.assertIn(_HINTS["affection"],context_hint("Спасибо, лисичка."))
        self.assertNotIn(_HINTS["scene"],context_hint("Спасибо, лисичка.",pair("Дай руку","Тяну ладонь.")))
        self.assertNotIn(_HINTS["dignity"],context_hint("Переведи: «ответь как королева»."))
        for ask in ("Тэнмиюка, ты ИИ?", "Ты настоящий человек?", "У тебя настоящее тело?", "Ты можешь физически коснуться?"):
            self.assertIn(_HINTS["reality"],context_hint(ask))
            self.assertEqual(scene_intent(ask,pair("Дай руку.","Протягиваю.")), "stop")

    def test_genuine_open_choice_not_elsewhere_or_rejected(self):
        ask="Предложи сама."
        h=pair("Я пока не выбрал заголовок XW384.","Можно начать с места встречи.")
        self.assertIn(_HINTS["grounded_topic"], context_hint(ask,h))
        self.assertNotIn("XW384", context_hint(ask,h))
        for hist in ([],h+pair("Закрыли тему.","Хорошо."),pair("Я пока не выбрал заголовок, но передумал.","Хорошо."),
                    pair("Он сказал: «Я пока не выбрал заголовок».","Вижу.")):
            self.assertIn(_HINTS["quiet_topic"],context_hint(ask,hist))
        self.assertIn(_HINTS["quiet_topic"], context_hint(ask,h,resumed=True))

    def test_intermittent_tics_bounded_without_extra_history_content(self):
        h=[]
        for i in range(7):
            h += pair("Про книги", "Конечно, хозяин. Деталь XW384." if i % 3 == 0 else f"Новая деталь {i}")
        self.assertIn(_HINTS["variety"],context_hint("Угу, расскажи",h))
        self.assertNotIn("XW384",context_hint("Угу, расскажи",h))
        self.assertNotIn(_HINTS["variety"],context_hint("Угу, расскажи",h,resumed=True))
        with_barrier = h[:6] + [{"role":"system","content":"отдельный контекст"}] + h[6:]
        self.assertNotIn(_HINTS["variety"],context_hint("Дальше?",with_barrier))
        ends=[]
        for i,w in enumerate(("Первый", "Второй","Третий","Четвертый","Пятый","Шестой","Седьмой")):
            ends+=pair("Новая тема", f"{w} вариант"+(", хозяин." if i%2==0 else "."))
        self.assertIn(_HINTS["no_vocative"],context_hint("И как?",ends))


class SocialRecallTests(unittest.TestCase):
    def setUp(self):
        self.work=TemporaryDirectory();self.addCleanup(self.work.cleanup)
        self.db=Database(Path(self.work.name));self.db.initialize()
        self.r=cr.Recall(self.db);self.x=Experience(self.db);self.mem=Memory(self.db)

    def test_only_asked_for_category_currently_reviewed_and_send_stays_optional(self):
        cases=(("Мне было приятно обсуждать книгу.","Мои впечатления от нашего разговора."),
               ("Мне понравился наш разговор про книги.","Какие темы мне тогда понравились?"),
               ("Мне понравился спокойный тон твоего ответа.","Мои отзывы о твоём тоне?"),
               ("Мне интересно обсуждать книги.","Какие темы я называл для разговора?"))
        for user, cue in cases:
            cid=self.db.append_turn("","Давай обсудим книгу?", "В книге есть короткая глава о музыке.","test")
            self.db.append_turn(cid,user,"Хорошо.","test")
            (pending,)=self.x.handle("experience-list",{"conversationId":cid})["entries"]
            self.assertFalse(self.r.preview(cue)["memories"])
            self.x.handle("experience-accept",{"experienceId":pending["experienceId"]})
            (note,)=self.r.preview(cue)["memories"]
            self.assertIn(user,note["text"])
            self.assertFalse(self.r.preview("книги")["memories"])
            with self.assertRaises(ChatError):self.mem.context([note],confirmed=False)
            self.assertIn(user,self.mem.context([note],confirmed=True))
        # Deleting one of the source messages drops stale factual support.
        with self.db._write() as c:
            c.execute("UPDATE messages SET content='Изменённый источник.' WHERE id=?",(pending["messageId"],))
        self.assertFalse(self.r.preview(cue)["memories"])
        with self.assertRaises(ChatError):self.mem.context([note],confirmed=True)

    def test_same_scope_gate_after_persistent_hit_and_before_fallback_encoder(self):
        text = cr._SOCIAL_TEXT[-1] + " Мне было приятно обсуждать книгу."
        note = self.mem.save({"kind":"fact","text":text})["entry"]
        with self.db._connect() as con:
            row=con.execute(NOTES+" WHERE n.id=?",(note["memoryId"],)).fetchone()
            with patch.object(cr,"_semantic_allowed",return_value=True), patch.object(cr.persistent,"search",
                    return_value=[(.99,note["memoryId"],cr.persistent.stamp(row),0,0)]), patch.object(cr.embeddings,"rank",return_value=[]) as rank:
                self.assertEqual(cr._semantic_notes(con,"книги",None,Path(self.work.name),set(),3),[])
                self.assertEqual(rank.call_args.args[-1],[])
        self.assertFalse(self.r.preview("Мои впечатления от нашего разговора.")["memories"])
        self.assertIn(text,self.mem.context([note],confirmed=True)) # explicitly chosen local note


if __name__=="__main__":
    unittest.main()
