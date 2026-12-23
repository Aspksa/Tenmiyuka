"""Finite behavior contracts with actual wire shape, not a model quality score."""
import unittest
from unittest.mock import patch
from uuid import uuid4

from decision_reasoning import check
import test_chat

def pair(text,response='Тестовый ответ.'):
    return [{'role':'user','content':text},{'role':'assistant','content':response}]
GOAL='Моя цель: собрать сводку. Обязательно: сохранить примечания.'
MORE='Добавлю: желательно: график. Не хватает: цифры за июль.'
MATRIX='Сравнй А и Б. А: стоимость 250 ₽, доставка 2 дня. Б: 100 ₽, 4 дня. Для меня важнее скорость.'

class Frames(unittest.TestCase):
    def test_comparison_aliases_only_in_action_cells(self):
        for verb in ('Сравнй','Сопоставь','Сравни-ка'):
            r=check(MATRIX.replace('Сравнй',verb))
            self.assertEqual('compare',r.kind);self.assertIn('выбор: А',r.hint)
            self.assertIn('150 ₽',r.hint)
        updated=check('Уточню: А — 8 дней',pair(MATRIX))
        self.assertIn('выбор: Б',updated.hint)
        for q in (MATRIX.replace('Сравнй','Сравнй.py'), MATRIX.replace('250 ₽','250_₽'),
                  MATRIX.replace('А: стоимость','Группа_А: стоимость'), 'Переведи: «'+MATRIX+'»'):
            self.assertIsNone(check(q),q)
    def test_contiguous_goal_with_opaque_constraints_and_multiple_refinements(self):
        h=pair(GOAL)+pair(MORE)+pair('Только без рекламы.')+pair('Поправка: обязательно: сохранить даты.')
        r=check('Как теперь поступить?',h)
        self.assertEqual(r.kind,'plan')
        for s in ('Обязательных условий: 1','Мягкие пожелания','недостающая предпосылка','явное исключение'):
            self.assertIn(s,r.hint)
        self.assertNotIn('июль',r.hint)
        self.assertEqual(check('Уточнение: нельзя: сохранить даты.',h).kind,'uncertain')
        self.assertEqual(check('Уточнение: нельзя: сохранить примечания.',h).kind,'update')
        multi=pair(GOAL)+pair('Уточнение: обязательно: держать подписи.')
        self.assertIn('нескольким',check('Поправка: обязательно: нужен файл.',multi).hint)
        for boundary in ('Стоп.','Не надо.','Другая тема: свечи.','В нашей сцене: сад.','Процитируй: «'+GOAL+'».','В чем разница?'):
            self.assertIsNone(check('Что дальше?',h+pair(boundary)),boundary)
        self.assertIsNone(check('Что дальше?',[]))
        self.assertIsNone(check('Что дальше?',pair('Привет.',GOAL)))
        self.assertIsNone(check('Что дальше?',pair(GOAL,'Я не могу продолжить эту задачу.')))
        self.assertIsNone(check('Что дальше?',pair(GOAL)+pair(MORE,'Остановимся.')))
        self.assertEqual(check(GOAL).kind,'plan')
        self.assertIsNone(check('Что дальше?',h+pair('Что дальше?')*3))
        self.assertEqual('plan',check('Хочу подготовить отчет. Обязательно сохранить строки. Желательно: график. Как действуем дальше?').kind)
    def test_observed_predictions_not_proof_and_only_explicit_competing_versions(self):
        q='Что заметил: охват вырос. Версия А: смена темы. Версия Б: новый график. '
        self.assertIn('две пользовательские версии',check(q+'Что вероятнее?').hint)
        p=q+'Прогноз А: OMEGA. Прогноз Б: omega. Проверили: OMEGA. Какая версия подходит?'
        r=check(p);self.assertEqual(r.kind,'verify');self.assertIn('только прогноз А',r.hint)
        self.assertNotIn('OMEGA',r.hint);self.assertIn('не доказывает',r.hint)
        self.assertIn('один и тот же',check(p.replace('Прогноз Б: omega','Прогноз Б: OMEGA')).hint)
        self.assertIn('Ни один',check(p.replace('Проверили: OMEGA','Проверили: омега')).hint)
        self.assertIsNone(check('Представь в сцене: '+q+'Что вероятнее?'))
        self.assertIsNone(check(q.replace('Версия Б: новый график. ','')+'Что вероятнее?'))
        self.assertIn('не проверку причины',check('После смены формата стало больше просмотров. Это причина или совпадение?').hint)
    def test_missing_link_and_ambiguity_without_resolving_by_nearest_name(self):
        broken='Если лампа погасла, то индикатор мигает. Если дверь закрыта, то звонок звучит. Факт: дверь закрыта. Следует ли, что индикатор мигает?'
        self.assertIn('условия №1',check(broken).hint)
        for field,q in [('Участники: Ольга и Ирина.','Кому именно?'),('События: бал и встреча.','О каком событии речь?')]:
            r=check(q,pair(field));self.assertEqual(r.kind,'uncertain');self.assertNotIn('Ольга',r.hint)
            self.assertIsNone(check(q,pair(field)+pair('Кстати, про другое.')))
            self.assertIsNone(check(q,pair('Покажи пример.',field)))
        self.assertIsNone(check('Участники: Ольга. Кто именно?'))
        self.assertIsNone(check('В нашей сцене: участники: Ольга и Ирина. Кто именно?'))

class Wire(unittest.TestCase):
    setUp=test_chat.ChatTests.setUp
    api=test_chat.ChatTests.api
    def test_ordinary_selected_model_raw_user_data_and_fresh_only_receipt(self):
        self.api('connect',key=test_chat.KEY)
        q='Как теперь планируем?'
        for same in (True,False):
            cid=self.db.append_turn('',GOAL,'Ясно.','test/model')
            self.db.append_turn(cid,MORE,'Хорошо.','test/model')
            with patch('cloudru.complete',return_value='План по сообщённым условиям.') as provider:
                b=dict(text=q,id=cid,model='test/model' if same else 'test/other',confirmed=True,requestId=str(uuid4()),visualize=True)
                res=self.api('send',**b)
                self.assertNotIn('turnSignals',self.api('send',**b))
                provider.assert_called_once();messages=provider.call_args.args[-1]
                self.assertEqual(messages[-1],dict(role='user',content=q))
                self.assertNotIn('собрать сводку',messages[0]['content'])
                self.assertEqual('Обязательных условий: 1' in messages[0]['content'],same)
                if same:self.assertEqual(res['turnSignals']['reasoning'],{'kind':'plan'})
                else:self.assertNotIn('turnSignals',res);self.assertNotIn('примечания',repr(messages))

if __name__=='__main__':unittest.main()
