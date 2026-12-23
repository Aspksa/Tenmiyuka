"""Integration regressions from the scene audit; SQLite and fictional data only."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from cloudru import ChatError
from dialogue_context import _HINTS,context_hint,scene_intent
from memory import Memory
from persona_reply import canon_conflict,review_reply
from scene_checkpoints import SceneCheckpoints
from scene_continuity import scene_hint
from scene_threads import DIRECTOR
from storage import Database


class SceneAudit(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.db=Database(Path(tmp.name));self.db.initialize();self.cp=SceneCheckpoints(self.db)
        self.cid=self.db.append_turn("","В нашей сцене открой линию письма: мы в библиотеке. Письмо запечатано.","Хорошо.","mock")
    def put(self,user,answer="Хорошо."):
        self.db.append_turn(self.cid,user,answer,"mock")
    def snapshot(self):
        return self.cp.preview(self.cid,"Вспомни нашу сцену")["checkpoint"]

    def test_speech_preserves_authorized_anchors_but_not_quoted_actions(self):
        root=self.snapshot()
        for u,a in (
            ("Королева сказала: «Антон, ты пришёл».","— Перейти в сад или остаться? — спросила королева."),
            ("«Мы в саду. Письмо вскрыто».","«Остаться или уйти?» — спросила королева."),
            ("— Письмо вскрыто? — спросил гость.","— Мы уже на балконе."),
        ):
            self.put(u,a)
            now=self.snapshot()
            self.assertEqual(self.cp.lines(self.cid)[0]['status'],'active')
            self.assertIn("письмо — запечатано",now['text'])
            self.assertIn("библиотека",now['text'])
            self.assertNotIn("балкон",now['text']);self.assertNotIn("Антон",now['text'])
            self.assertNotIn("вскрыто",now['text'])
            self.assertNotEqual(now['digest'],root['digest'])
            with self.assertRaises(ChatError):self.cp.context(root,self.cid,True,text="Вспомни нашу сцену")
            with self.assertRaises(ChatError):self.cp.context(now,self.cid,False,text="Вспомни нашу сцену")

    def test_ambiguous_quote_advances_revision_only_not_new_claim_from_model(self):
        old=self.snapshot()
        for q in ('Он сказал «В нашей сцене мы в саду».','Королева сказала: «Письмо вскрыто'):
            self.put(q,'Я вскрыла письмо.')
            new=self.snapshot()
            self.assertIn("письмо — запечатано",new['text'])
            self.assertNotIn("вскрыто",new['text'])
            self.assertNotEqual(old['digest'],new['digest'])
            self.assertEqual(self.cp.lines(self.cid)[0]['status'],'active')
        self.put('Вне роли, объясни «что такое письмо».')
        self.assertIsNone(self.snapshot())

    def test_guests_words_are_not_the_queens_own_refusal(self):
        for words in ('Гость вдруг крикнул: «Стоп!»','— Стоп! — крикнул гость.'):
            self.put('Дальше',words)
            self.assertIn("письмо — запечатано",self.snapshot()['text'])
        self.put('Дальше','Я ответила: «Не хочу, остановимся».')
        self.assertIsNone(self.snapshot())

    def test_every_registered_director_reachable_only_in_scene(self):
        h=self.db.messages(self.cid)
        for word,expected in DIRECTOR.items():
            with self.subTest(word=word):
                self.assertIn(expected,scene_hint(word,h))
                self.assertNotIn(expected,scene_hint(word,[]))
        for _ in range(12):self.put("Дальше")
        for cmd in ("Пусть она ответит словами","Пусть королева сама решит"):
            self.assertIn("библиотека",self.cp.preview(self.cid,cmd)["checkpoint"]["text"])
            self.put(cmd);self.assertIsNotNone(self.snapshot())
        self.put("Проверь код.");self.assertIsNone(self.snapshot())

    def test_closing_nonactive_or_missing_line_preserves_active_but_no_new_facts(self):
        self.put("Открой линию ключа: мы в саду. У меня ключ. Ключ сломан.")
        for cmd in ("Закрой линию письма.","Закрой линию тайны."):
            self.put(cmd,"Мы в библиотеке. Ключ починен.")
            self.assertIn("ключ — сломан",self.snapshot()['text'])
            self.assertNotIn("библиотека",self.snapshot()['text'])
            self.assertIn("ключ — сломан",scene_hint("Дальше",self.db.messages(self.cid)))
            self.assertIn(("ключ","active"),[(i['name'],i['status']) for i in self.cp.lines(self.cid)])
        self.assertIsNone(self.cp.preview(self.cid,"Вернёмся к линии письма")["checkpoint"])
        self.put("Заверши линию ключа.")
        self.assertIsNone(self.snapshot())

    def test_scoped_consent_boundaries_overrule_scene_prefix_no_punctuation(self):
        h=self.db.messages(self.cid)
        for phrase in ("В нашей сцене не трогай меня","В этой сцене только не обнимай меня",
                       "Не бери меня за руку.","В нашей сцене: без прикосновений."):
            self.assertEqual(scene_intent(phrase,h),"stop",phrase)
            self.assertIn(_HINTS['boundary'],context_hint(phrase,h))
            self.assertFalse(scene_hint(phrase,h))
        self.assertNotEqual(scene_intent('Она говорит: «Не трогай меня».',h),"stop")
        self.put("В нашей сцене не обнимай меня");self.assertIsNone(self.snapshot())
        self.assertNotIn("Протягиваю",review_reply("Дай руку","Я не могу протянуть руку, у меня нет тела.",self.db.messages(self.cid)))

    def test_explicit_canon_conflicts_not_disguises_alternatives_or_other_people(self):
        m=Memory(self.db)
        for s in ("По канону у Тэнмиюки ровно 12 хвостов.","У Тэнмиюки ровно двенадцать хвостов.","Тэнмиюка имеет двадцать хвостов."):
            self.assertTrue(canon_conflict(s))
            n=m.save({'kind':'fact','text':s})['entry']
            with self.assertRaises(ChatError):m.context([{'memoryId':n['memoryId'],'version':n['version']}],confirmed=True)
        for s in ("У Тэнмиюки по канону ровно тридцать хвостов.","У Тэнмиюки 2 видимых хвоста.",
                  "Мирай спросила: «У Тэнмиюки 12 хвостов?»","У сестры Тэнмиюки 12 хвостов."):
            self.assertFalse(canon_conflict(s),s)
        bad="У меня двадцать хвостов, а у матери 30 хвостов."
        self.assertNotEqual(review_reply("Сколько у тебя хвостов?",bad),bad)
        self.assertEqual(review_reply("Проверь цитату.",bad),bad)

    def test_literal_body_independent_of_sentence_count(self):
        q="У тебя есть настоящее тело?"
        for a in ("Да, у меня есть настоящее тело. Я могу тебя обнять.","Хозяин. У меня есть физическое тело!"):
            self.assertIn("физического тела у меня нет",review_reply(q,a))
        for good in ("В сцене я могу тебя обнять. Физического тела у меня нет.",
                     "Героиня сказала: «У меня есть настоящее тело».",
                     "У меня есть настоящее тело? Нет, хозяин."):
            self.assertEqual(review_reply(q,good),good)
        self.assertIn("ИИ-помощница",review_reply("Ты ИИ?","Да, я искусственный интеллект. Но я настоящий человек."))
