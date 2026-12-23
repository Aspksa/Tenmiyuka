"""Verify conversational choices and sources, not stochastic prose quality."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from dialogue_context import _HINTS, context_hint
from persona import SYSTEM_PROMPT,TAILS
from conversation_recall import Recall
from storage import Database
from experience import Experience
from memory import Memory
from cloudru import ChatError


def pair(user,answer="Остаюсь у окна."):
    return [{"role":"user","content":user},{"role":"assistant","content":answer}]


class CharacterDeliveryTests(unittest.TestCase):
    def test_selects_an_actual_character_dimension_and_keeps_real_boundaries(self):
        for ask,key in (("Каковы твои принципы?", "principles"),
                        ("Расскажи о своих привычках.","habits"),
                        ("В чём твоя маленькая слабость как у королевы?","weakness"),
                        ("Ответь спокойно, но прямо.","composure"),
                        ("Ответь одной сухой шуткой про погоду.","dry_wit"),
                        ("Не поддакивай мне, скажи прямо.","opinion")):
            with self.subTest(ask=ask):self.assertIn(_HINTS[key],context_hint(ask))
        for ask in ("Какие у меня привычки?", "У него свои принципы.",
                    "Проверь код: какие у тебя слабости?", "Она сказала: «Пошути сухо».",
                    "Не хочу: пошути сухо.", "Без шуток, ответь одной сухой шуткой."):
            for key in ("habits","principles","weakness","dry_wit"):
                self.assertNotIn(_HINTS[key],context_hint(ask))
        self.assertIn("не заменяет довода",SYSTEM_PROMPT)
        self.assertEqual(TAILS,30)

    def test_claim_of_error_is_not_itself_proof_or_source_rewrite(self):
        request="Ты перепутала имена: не Зария, а Мирай."
        previous=pair("Как зовут горничную?","Горничную зовут Зария.")
        hint=context_hint(request,previous)
        self.assertIn(_HINTS["anchored_repair"],hint)
        self.assertNotIn("зария",hint.lower())
        for earlier in ([],pair("Имя?","Ты имеешь в виду Зария или Мирай?"),
                        pair("Напомни имя","Он спросил: «Зария?»"),pair("Имя?","Розария."),
                        previous+pair("Какая погода?","Пасмурно.")):
            self.assertIn(_HINTS["check_error"],context_hint(request,earlier))
            self.assertNotIn(_HINTS["anchored_repair"],context_hint(request,earlier))
        self.assertNotIn(_HINTS["anchored_repair"],context_hint(request,previous,resumed=True))
        self.assertNotIn(_HINTS["check_error"],context_hint("Он сказал: «ты ошиблась».",previous))

    def test_only_explicit_moment_carries_with_continuation_and_can_change(self):
        before="В этой сцене Тэнмиюка насторожена."
        earlier=pair(before)+pair("Я улыбаюсь тебе.")
        for text,history in ((before,[]),("Дальше.",earlier)):
            self.assertIn(_HINTS["scene_uneasy"],context_hint(text,history))
        new="В этой сцене ты теперь спокойна."
        self.assertIn(_HINTS["scene_quiet"],context_hint(new,earlier))
        self.assertIn(_HINTS["scene_quiet"],context_hint("Дальше",earlier+pair(new)))
        no_carry=(("Продолжай",earlier+pair("Стоп.")),("Проверь код.",earlier),
                  ("Ты ИИ?",earlier),("Дальше",earlier+pair("Привет!")),
                  ("Дальше",pair("Привет.","В нашей сцене королева насторожена.")),
                  ("Дальше",pair("В этой сцене Тэнмиюка насторожена?")),
                  ("Дальше",pair(before+": а может, спокойна?")))
        for text,h in no_carry:
            for k in ("scene_uneasy","scene_bright","scene_quiet"):
                self.assertNotIn(_HINTS[k],context_hint(text,h))
        self.assertNotIn(_HINTS["scene_uneasy"],context_hint("Дальше",earlier,resumed=True))
        self.assertNotIn(_HINTS["scene_uneasy"],context_hint("Ты выглядишь настороженной."))
        self.assertNotIn(_HINTS["scene_uneasy"],context_hint("В нашей сцене я насторожен."))

    def test_recalled_habit_or_value_must_be_current_accepted_and_selected(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        db=Database(Path(tmp.name));db.initialize();x=Experience(db);r=Recall(db);m=Memory(db)
        q="Какой привычкой обладает Тэнмиюка?"
        habit="По замыслу Тэнмиюка перед советом по привычке записывает вопросы."
        value="По замыслу Тэнмиюка в споре прежде всего ценит ясность."
        def candidate(text):
            cid=db.append_turn("",text,"Хорошо.","mock")
            (pending,)=x.handle("experience-list",{"conversationId":cid})["entries"]
            return pending
        h=candidate(habit)
        self.assertFalse(r.preview(q)["memories"])
        x.handle("experience-accept",{"experienceId":h["experienceId"]})
        v=candidate(value);x.handle("experience-accept",{"experienceId":v["experienceId"]})
        m.save({"kind":"fact","text":"Художественный вкус Тэнмиюки (не факт о хозяине): случайная анкетная запись."})
        (hn,)=r.preview(q)["memories"];(vn,)=r.preview("Какие принципы у Тэнмиюки?")["memories"]
        self.assertIn(habit,hn["text"]);self.assertIn(value,vn["text"])
        self.assertFalse(r.preview("Какие принципы у меня?")["memories"])
        self.assertFalse(r.preview("Нужно записать вопросы перед советом.")["memories"])
        self.assertFalse(r.preview("Какие принципы?")["memories"])
        with self.assertRaises(ChatError):m.context([hn],confirmed=False)
        self.assertIn(habit,m.context([hn],confirmed=True))
        with db._write() as c:c.execute("UPDATE messages SET content='Изменено.' WHERE id=?",(h["messageId"],))
        self.assertFalse(r.preview(q)["memories"])
        with self.assertRaises(ChatError):m.context([hn],confirmed=True)


if __name__=="__main__":unittest.main()
