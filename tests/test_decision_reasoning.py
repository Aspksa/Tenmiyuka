"""Finite local judgments are checked for correctness; mocked calls cannot rate real model reasoning."""
import unittest
from unittest.mock import patch
from uuid import uuid4

import test_chat
from decision_reasoning import check

MATRIX='Сравни А и Б. А: 800,50 ₽, 3 дня. Б: 1000 ₽, 1 день. Приоритет: цена.'
def pair(q,a='Синтетический ответ.'):
    return [dict(role='user',content=q),dict(role='assistant',content=a)]

class Decisions(unittest.TestCase):
    def test_exact_published_units_decimal_tie_conflicting_and_hypothetical(self):
        r=check(MATRIX)
        self.assertEqual(r.kind,'compare');self.assertIn('199,50 ₽',r.hint);self.assertIn('выбор: А',r.hint);self.assertIn('По сроку выигрывает Б',r.hint)
        natural=check('Что выбрать: за 800 рублей через 3 дня или за 1000 рублей через 1 день? Важнее цена.')
        self.assertIn('200 ₽',natural.hint)
        equal=check('Сравни два варианта. А: 1 день, 70 ₽. Б: 70 ₽, 1 день.')
        self.assertEqual(equal.kind,'compare');self.assertIn('равенство',equal.hint)
        r=check('Сравни А и Б. А: 20 ₽. Б: 10 ₽. А: 25 ₽.')
        self.assertEqual(r.kind,'uncertain');self.assertIn('несовместимые',r.hint)
        r=check('Сравни А и Б. А: 1000 ₽. Предположение: Б: 800 ₽. Приоритет: цена.')
        self.assertEqual(r.kind,'uncertain');self.assertNotIn('выигрывает',r.hint)
        both=check('Сравни А и Б. А: 20 ₽, 1 день. Б: 10 ₽, 3 дня.')
        self.assertIn('другой быстрее',both.hint);self.assertNotIn('выбор: ',both.hint)
        for q in (MATRIX.replace(' ₽',' долларов'),MATRIX.replace(' 3 дня',' 3 часа'),MATRIX.replace('800,50','около 800'),
                  MATRIX.replace('А:','А или Б:'),f'Объясни фразу «{MATRIX}»','Привет.','В нашей сцене: '+MATRIX):
            self.assertIsNone(check(q),q)
    def test_bounded_material_revisions_conditional_priority_and_loss(self):
        h=pair(MATRIX)+pair('Поправка: А — 1200 ₽')
        update=check('Поправка: Б — 1300 ₽',h)
        self.assertEqual(update.kind,'update');self.assertIn('разница 100 ₽',update.hint)
        self.assertIn('изменилось',update.hint);self.assertIn('выбор: А',update.hint)
        h+=pair('Поправка: Б — 1300 ₽')
        timed=check('А если срок важнее?',h)
        self.assertIn('выбор: Б',timed.hint);self.assertIn('разница 100 ₽',timed.hint)
        self.assertIn('условный сценарий',timed.hint)
        consequence=check('Что потеряю, если выберу А?',h)
        self.assertIn('уступка по указанным критериям: срок',consequence.hint)
        h3=pair(MATRIX)+pair('Поправка: приоритет — срок')
        self.assertIn('приоритету («срок») выбор: Б',check('Поправка: А — 100 ₽',h3).hint)
        for h2 in ([],h[:-1],h+pair('У меня другой вопрос.'),pair('Посмотри пример',MATRIX),
                   pair(MATRIX)+pair('А если срок важнее?'),h+pair('Поправка: Б — 900 ₽')):
            self.assertIsNone(check('Поправка: А — 770 ₽',h2),h2)
    def test_actual_proposition_steps_reverse_negation_conflict_hypothesis(self):
        rule='Если дверь закрыта, то лампа горит. '
        self.assertIn('прямом направлении',check(rule+'Факт: дверь закрыта. Следует ли, что лампа горит?').hint)
        self.assertIn('прямом направлении',check(rule+'Если лампа горит, то индикатор мигает. Факт: дверь закрыта. Следует ли, что индикатор мигает?').hint)
        self.assertIn('следствие отрицается',check(rule+'Факт: лампа не горит. Следует ли, что дверь не закрыта?').hint)
        for q in ('Факт: лампа горит. Следует ли, что дверь закрыта?','Факт: дверь не закрыта. Следует ли, что лампа не горит?',
                  'Гипотеза: дверь закрыта. Следует ли, что лампа горит?','Факт: дверь закрыта. Факт: лампа не горит. Следует ли, что лампа горит?'):
            with self.subTest(q=q):self.assertEqual(check(rule+q).kind,'uncertain')
        r=check(rule+'Факт: дверь закрыта. Следует ли, что дверь закрыта?')
        self.assertIn('прямо дано',r.hint)
        self.assertIsNone(check('Если дверь обычно закрыта, то лампа горит. Факт: дверь закрыта. Следует ли, что лампа горит?'))
    def test_planning_causality_and_transfer_do_not_derive_validity_from_attachment(self):
        q='Цель: написать главу. Уже сделано: есть завязка. Не хватает: название. Разбей на шаги. Коротко.'
        r=check(q)
        self.assertEqual(r.kind,'plan');self.assertIn('явно выполненную часть',r.hint);self.assertIn('не заявляй о выполнении',r.hint.casefold());self.assertIn('2–4 шага',r.hint);self.assertIn('одним выводом',r.hint)
        self.assertNotIn('завязка',r.hint)
        r=check('До изменения: чат закрывался. После изменения: чат работает. Ещё изменилось: выбран другой файл. Значит, это причина?')
        self.assertEqual(r.kind,'uncertain');self.assertIn('ещё одно изменение',r.hint);self.assertNotIn('другой файл',r.hint)
        q='Тогда: расход высокий. Сейчас: расход низкий. Подойдет ли прошлый урок?'
        self.assertEqual(check(q).kind,'uncertain')
        self.assertIn('различаются',check(q,memory_attached=True).hint)
        self.assertNotIn('различаются',check(q.replace('низкий','высокий'),memory_attached=True).hint)

class Wire(unittest.TestCase):
    setUp=test_chat.ChatTests.setUp
    api=test_chat.ChatTests.api
    def test_same_model_only_single_call_fresh_flag_not_recovery(self):
        self.api('connect',key=test_chat.KEY)
        q='Поправка: А — 1200 ₽.'
        for mod in ('test/model','test/other'):
            cid=self.db.append_turn('',MATRIX,'Я не выбирала вариант.','test/model')
            b=dict(id=cid,text=q,confirmed=True,model=mod,requestId=str(uuid4()),visualize=True)
            with patch('cloudru.complete',return_value='Тестовый ответ, не оценка модели.') as p:
                res=self.api('send',**b)
                self.assertNotIn('turnSignals',self.api('send',**b))
                p.assert_called_once();msgs=p.call_args.args[-1]
                self.assertEqual(msgs[-1],{'role':'user','content':q})
                if mod=='test/model':
                    self.assertIn('выбор: Б',msgs[0]['content'])
                    self.assertEqual(res['turnSignals']['assistantId'],res['turn']['assistant']['messageId'])
                    self.assertEqual(res['turnSignals']['reasoning'],{'kind':'update'})
                else:
                    self.assertNotIn('локальная сверка',msgs[0]['content'].lower());self.assertNotIn('turnSignals',res)
                self.assertNotIn('turnSignals',self.api('request-status',requestId=b['requestId'])['result'])
        r=self.api('send',text='Поправка: А — 1200 ₽.',model='test/model',confirmed=True,requestId=str(uuid4()),visualize=True)
        self.assertNotIn('turnSignals',r)
    def test_only_exact_selected_memory_attached_and_no_data_in_system(self):
        self.api('connect',key=test_chat.KEY)
        note=self.api('memory-save',kind='lesson',text='Учитывай только расход на одном маршруте.')['entry']
        q='Тогда: расход высокий. Сейчас: расход низкий. Подойдет ли прошлый урок?'
        for attach in (False,True):
            b=dict(text=q,confirmed=True,model='test/model',requestId=str(uuid4()),visualize=True)
            if attach:b.update(memory=[dict(memoryId=note['memoryId'],version=note['version'])],memoryConfirmed=True)
            with patch('cloudru.complete',return_value='Тестовый ответ.') as p:
                r=self.api('send',**b);p.assert_called_once()
                msgs=p.call_args.args[-1]
                self.assertEqual(r['turnSignals']['reasoning']['kind'],'verify' if attach else 'uncertain')
                self.assertNotIn('на одном маршруте',msgs[0]['content'])
                self.assertEqual('на одном маршруте' in msgs[-1]['content'],attach)

    def test_explicit_archive_query_without_attachment_never_implies_database_search(self):
        self.api('connect',key=test_chat.KEY)
        q='Вспомни наш разговор про изумрудные башмачки.'
        for text,expected in ((q,True),('Привет.',False),('Процитируй: «'+q+'»',False)):
            with patch('cloudru.complete',return_value='Тестовый ответ.') as p,patch('conversation_recall.Recall.preview',side_effect=AssertionError('no implicit lookup')):
                self.api('send',text=text,confirmed=True,model='test/model',requestId=str(uuid4()))
                p.assert_called_once();msgs=p.call_args.args[-1]
                self.assertEqual('фрагмент из архива или локальной памяти' in msgs[0]['content'],expected)
                self.assertNotIn('башмачки',msgs[0]['content']);self.assertEqual(msgs[-1]['content'],text)
