"""Finite routing and exact grounded conversational carry; not a prose benchmark."""
import unittest
from unittest.mock import patch
from uuid import uuid4

import test_chat
from dialogue_context import _HINTS,context_hint,scene_intent
from persona_reply import canon_conflict

def pair(q,a):return [dict(role='user',content=q),dict(role='assistant',content=a)]

class Rhythm(unittest.TestCase):
    def test_explicit_work_after_play_keeps_task_and_tone(self):
        h=pair("Пошути про список дел.","У него уже свой список.")
        q="Ладно, пошутили. Теперь по делу: сравни два раздела."
        hint=context_hint(q,h);self.assertIn(_HINTS['sober_task'],hint);self.assertIn(_HINTS['work'],hint)
        self.assertNotIn(_HINTS['humor'],hint);self.assertNotIn(_HINTS['scene'],hint)
        for not_q in ('Переведи: «'+q+'»','Теперь поиграем?','Мне показалось, что ты шутишь.'):
            self.assertNotIn(_HINTS['sober_task'],context_hint(not_q,h))
    def test_concise_then_optional_example_not_auto_request_to_expand(self):
        q='Сначала ответь одной фразой. Подробности только если спрошу.'
        h=pair(q,'Поездка удобнее без лишней пересадки.')
        self.assertIn(_HINTS['one_then_wait'],context_hint(q))
        self.assertIn(_HINTS['asked_example'],context_hint('А теперь приведи один пример.',h))
        for past in ([],h[:-1],pair('Сравни две дороги.',h[1]['content']),pair(q,'Первый или второй?')):
            self.assertNotIn(_HINTS['asked_example'],context_hint('А теперь приведи один пример.',past))
        self.assertNotIn(_HINTS['asked_example'],context_hint('А теперь приведи один пример.',h,resumed=True))
    def test_actually_parked_topic_and_named_return(self):
        h=pair('Давай отложим название главы до завтра.','Договорились.')+pair('На минуту отойду.','Хорошо.')
        q='Вернёмся к названию главы.'
        got=context_hint(q,h,resumed=True);self.assertIn(_HINTS['named_deferred'],got);self.assertNotIn('названию главы',got)
        for past in ([],pair('Можно отложить название главы?','Договорились.'),pair('Давай отложим название главы до завтра.','Нет, я бы решила сейчас.'),
                     h+pair('Мы уже выбрали название главы.','Да.'),h+pair('Переведи фразу.','Хорошо.')):
            self.assertIn(_HINTS['no_deferred'],context_hint(q,past))
        self.assertIn(_HINTS['no_deferred'],context_hint('Вернёмся к выбору обложки.',h))
        self.assertNotIn(_HINTS['named_deferred'],context_hint('Процитируй: «'+q+'»',h))
    def test_choice_is_not_permission_and_thesis_requires_two_grounded_sides(self):
        q='Из этих двух выбери сама.'
        pick=pair('Обсудим оформление?','Можно выбрать синий или золотой.')
        self.assertIn(_HINTS['one_of_offers'],context_hint(q,pick))
        for a in ('Синий.','Можно выбрать синий или золотой или серый.','Нет, не синий или серый.','«Синий или золотой».'):
            self.assertNotIn(_HINTS['one_of_offers'],context_hint(q,pair('Поговорим об оформлении?',a)))
        ask='Ты просто согласилась. Назови свою причину.'
        h=pair('Я считаю, обложке нужен крупный заголовок.','Да, согласна.')
        self.assertIn(_HINTS['instead_of_assent'],context_hint(ask,h))
        self.assertNotIn(_HINTS['instead_of_assent'],context_hint(ask,pair(h[0]['content'],'Согласна: название трудно читать издали.')))
        self.assertNotIn(_HINTS['instead_of_assent'],context_hint(ask,pair('Так считает автор.','Согласна.')))
    def test_address_varies_by_omission_not_fabricated_new_intimacy(self):
        h=pair('Привет','Мой друг, хорошо, что ты написал.')+pair('Расскажу позже.','Дорогой мой, тогда позже.')
        self.assertIn(_HINTS['vary_address'],context_hint('Как дела?',h))
        h[1]['content']='«Мой друг, именно так он и сказал».'
        self.assertNotIn(_HINTS['vary_address'],context_hint('Как дела?',h))
        h[1]['content']='Хозяин дома вернулся к обеду.'
        self.assertNotIn(_HINTS['vary_address'],context_hint('Как дела?',h))
    def test_carry_author_mixed_affect_not_model_manufactured_or_restarted(self):
        q='В нашей сцене королева рада, но насторожена.'
        h=pair(q,'Королева придержала дверь.')+pair('Дальше.','Она кивнула в сторону стола.')
        hold='Продолжи в том же настроении.'
        self.assertEqual(scene_intent(hold,h),'continue')
        got=context_hint(hold,h);self.assertIn(_HINTS['hold_stage'],got);self.assertIn(_HINTS['mixed_scene'],got)
        for past in ([],pair('Привет',q),h+pair('Проверь код.','Всё верно.'),h+pair('Стоп.','Хорошо.')):
            self.assertNotIn(_HINTS['mixed_scene'],context_hint(hold,past))
            self.assertNotIn(_HINTS['hold_stage'],context_hint(hold,past))
        self.assertNotIn(_HINTS['mixed_scene'],context_hint(hold,h,resumed=True))
    def test_only_direct_total_canon_declarations(self):
        for text in ('По замыслу Тэнмиюка теперь имеет 20 хвостов.','В нашей истории у Тэнмиюки 20 хвостов.'):
            self.assertTrue(canon_conflict(text))
            self.assertFalse(canon_conflict('«'+text+'»'))
            self.assertFalse(canon_conflict(text.rstrip('.')+'?'))
        for text in ('По замыслу у Тэнмиюки видны два хвоста.','По замыслу Тэнмиюка имеет 30 хвостов.',
                     'В нашей истории у сестры Тэнмиюки 20 хвостов.','Что если у Тэнмиюки 20 хвостов?'):
            self.assertFalse(canon_conflict(text))

class Wire(unittest.TestCase):
    setUp=test_chat.ChatTests.setUp
    api=test_chat.ChatTests.api
    def test_topic_from_current_model_and_thread_only(self):
        self.api('connect',key=test_chat.KEY)
        q='Вернёмся к финалу истории.'
        for model in ('test/model','test/other'):
            cid=self.db.append_turn('','Отложим финал истории на потом.','Вернёмся позже.','test/model')
            with patch('cloudru.complete',return_value='Есть два честных финала.') as provider:
                self.api('send',id=cid,text=q,model=model,confirmed=True,requestId=str(uuid4()))
            provider.assert_called_once();msgs=provider.call_args.args[-1]
            self.assertEqual(msgs[-1],dict(role='user',content=q))
            self.assertEqual(_HINTS['named_deferred'] in msgs[0]['content'],model=='test/model')

class EditorialFrames(unittest.TestCase):
    def test_flash_focus_end_and_false_editing_commands(self):
        from scene_continuity import scene_hint
        h=pair('Сцена: мы в саду. У меня ключ. Горит свеча.','Я сижу у окна.')
        flash='Воспоминание: мы в библиотеке. Я положил ключ на стол.'
        with_flash=h+pair(flash,'Я погасила свечу.')+pair('Дальше','Я взяла ключ.')
        for text,past in ((flash,h),('Дальше',with_flash),('Продолжи в том же настроении.',with_flash),('В нашей сцене: Флешбэк: мы в библиотеке.',[]),
                          ('Покажи воспоминание королевы',h)):
            hint=scene_hint(text,past)
            self.assertIn('воспоминание внутри художественной сцены',hint)
            self.assertNotIn('Ключ: на столе',hint)
            self.assertNotIn('Место: сад',hint)
        for text in ('Возвращаемся в настоящее','Вернись к текущей сцене','Вернёмся к настоящему'):
            hint=scene_hint(text,with_flash)
            self.assertIn('Место: сад.',hint)
            self.assertIn('Ключ: у персонажа пользователя.',hint)
            self.assertNotIn('свеча погасла',hint)
        for text in ('Важный момент: она услышала шаги.','Выдели важный момент в сцене'):
            self.assertIn('выделяет один момент',scene_hint(text,h))
            self.assertFalse(scene_hint(text,[]))
        for text in (flash,'Покажи воспоминание королевы','Заверши сцену','Вернись к текущей сцене'):
            self.assertFalse(scene_hint(text,[]))
        for text in ('Объясни: «Покажи воспоминание королевы».','Воспоминание: проверь код.','Стоп.','Проверь код.'):
            self.assertFalse(scene_hint(text,with_flash))
        self.assertIn('Последний такт',scene_hint('Заверши сцену',h))
        self.assertFalse(scene_hint('Дальше',h+pair('Заверши сцену','Пора закончить.')))
        self.assertFalse(scene_hint('Дальше',h+pair('Закончи сцену','Хорошо.')))

class DurableFrame(unittest.TestCase):
    setUp=test_chat.ChatTests.setUp
    def test_checkpoint_projection_and_experience_are_isolated(self):
        from scene_checkpoints import SceneCheckpoints
        cid=self.db.append_turn('','Сцена: мы в саду. У меня ключ. Горит свеча.','Я сижу.','test/model')
        cp=SceneCheckpoints(self.db)
        self.db.append_turn(cid,'Флешбэк: мы в библиотеке. Я положил ключ на стол.','Я погасила свечу.','test/model')
        self.db.append_turn(cid,'Дальше','Я взяла ключ.','test/model')
        view=cp.preview(cid)['checkpoint']['text']
        self.assertIn('воспоминание внутри художественной сцены',view);self.assertNotIn('Место: сад.',view)
        self.db.append_turn(cid,'Вернёмся к настоящему','Я перешла в библиотеку.','test/model')
        got=cp.preview(cid)['checkpoint']['text']
        self.assertIn('Место: сад.',got);self.assertIn('Ключ: у персонажа пользователя.',got)
        self.assertNotIn('свеча погасла',got);self.assertNotIn('библиотек',got)
        with self.db._connect() as con:
            self.assertEqual(con.execute('SELECT COUNT(*) FROM memory_notes').fetchone()[0],0)
        self.db.append_turn(cid,'Проверь код.','Напиши строку.','test/model')
        self.assertIsNone(cp.preview(cid)['checkpoint'])
