"""Local automatic suggestion from ordinary correction exchanges, through HTTP."""
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from uuid import uuid4
import test_chat


class AutoGrowthHTTP(unittest.TestCase):
    setUp=test_chat.ChatTests.setUp
    api=test_chat.ChatTests.api

    def send(self,cid,text,**rest):
        return self.api('send',id=cid,model='test/model',text=text,confirmed=True,requestId=str(uuid4()),**rest)

    def test_two_corrections_propose_once_and_acceptance_is_local_until_consent(self):
        self.api('connect',key=test_chat.KEY);cid=''
        with patch('cloudru.complete',return_value='Книги? Музыка?') as provider:
            cid=self.send(cid,'О чём поговорим?')['id']
            self.send(cid,'Ты задала сразу несколько вопросов.')
            entries=self.api('experience-list',conversationId=cid)['entries']
            self.assertFalse(any(x.get('detail')=='observed-habit' for x in entries))
            self.send(cid,'Предложи тему')
            self.send(cid,'Ты опять задала сразу несколько вопросов.')
            self.assertEqual(provider.call_count,4)
        habit=next(x for x in self.api('experience-list',conversationId=cid)['entries'] if x.get('detail')=='observed-habit')
        self.assertEqual(len(habit['habitSources']),2)
        self.assertEqual(len({r['priorMessageId'] for r in habit['habitSources']}),2)
        self.assertTrue(habit['sourceValid'])
        self.assertEqual(self.api('memory-search')['entries'],[])
        self.api('experience-accept',experienceId=habit['experienceId'])
        (note,)=self.api('memory-search')['entries'];ref={k:note[k] for k in ('memoryId','version')}
        # A new conversation's ordinary send has no selected habit or old raw correction.
        self.send('','Привет')
        self.assertNotIn(habit['text'],str(self.calls[-1]['messages']));self.assertNotIn('Книги? Музыка?',str(self.calls[-1]['messages']))
        with self.assertRaises(HTTPError) as err:self.send('','Что нового?',memory=[ref])
        err.exception.close()
        self.send('','Что нового?',memory=[ref],memoryConfirmed=True)
        self.assertIn(habit['text'],str(self.calls[-1]['messages']))
        self.assertNotIn(habit['habitSources'][0]['quote'],str(self.calls[-1]['messages']))
        # Losing even one cited original makes old accepted preview unusable.
        with self.db._write() as con:
            con.execute("UPDATE messages SET content='Другая реплика.' WHERE id=?",(habit['habitSources'][0]['priorMessageId'],))
        with self.assertRaises(HTTPError) as err:self.send('','Что нового?',memory=[ref],memoryConfirmed=True)
        err.exception.close()
        self.assertEqual(len(self.calls),2)

    def test_same_thread_correction_guides_next_followup_but_not_new_topic_or_model(self):
        from dialogue_context import _HINTS
        self.api('connect',key=test_chat.KEY);cid='';observed=[]
        def provider(key,model,messages):
            observed.append(messages)
            if len(observed)==1:return 'Что выбрать? Когда начать?'
            return 'Продолжим коротко.'
        with patch('cloudru.complete',side_effect=provider):
            cid=self.send(cid,'Сравни две версии')['id']
            self.send(cid,'Ты задала сразу несколько вопросов.')
            self.send(cid,'Можно ещё один пример?')
            self.assertIn(_HINTS['one_at_once'],observed[-1][0]['content'])
            self.assertEqual(observed[-1][-1]['content'],'Можно ещё один пример?')
            self.send(cid,'Теперь другой вопрос: как дела?')
            self.assertNotIn(_HINTS['one_at_once'],observed[-1][0]['content'])
            self.api('select',model='test/other')
            self.api('send',id=cid,model='test/other',text='Дальше',confirmed=True,requestId=str(uuid4()))
            self.assertNotIn(_HINTS['one_at_once'],observed[-1][0]['content'])
            self.assertNotIn('Ты задала сразу несколько вопросов.',str(observed[-1]))
        self.assertEqual(len(observed),5)
        self.assertEqual(self.calls,[])


class HabitMigration(unittest.TestCase):
    def test_database_upgrade_keeps_observations_without_retroactive_habit(self):
        import storage
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from memory_ledger import HABIT_SOURCE_MIGRATION
        from experience import Experience
        with TemporaryDirectory() as tmp:
            db=storage.Database(Path(tmp));old=storage.MIGRATIONS[:storage.MIGRATIONS.index(HABIT_SOURCE_MIGRATION)]
            with patch.object(storage,'MIGRATIONS',old),patch.object(storage,'VERSION',len(old)),patch.object(storage.Database,'_state',return_value={}):
                db.initialize()
                # Simulate the former app's completed exchanges; it had no
                # habit-basis table, so its extractor could only record feedback.
                with patch('experience._propose_habit',return_value=None):
                    cid=db.append_turn('','Тема','Книги? Музыка?','test/model')
                    db.append_turn(cid,'Ты задала сразу несколько вопросов.','Поняла.','test/model')
                    db.append_turn(cid,'Ещё тема','Сад? Книга?','test/model')
                    db.append_turn(cid,'Ты опять задала сразу несколько вопросов.','Поняла.','test/model')
            db.initialize();x=Experience(db)
            before=x.handle('experience-list',{'conversationId':cid})['entries']
            self.assertEqual(len([s for s in before if s.get('detail')=='style-error']),2)
            self.assertFalse(any(s.get('detail')=='observed-habit' for s in before))
            self.assertTrue(list((db.path.parent/'backups').glob('*.sqlite3')))
            db.append_turn(cid,'Ещё вопрос','Пойдём или останемся?','test/model')
            db.append_turn(cid,'Ты снова задала сразу несколько вопросов.','Поняла.','test/model')
            after=x.handle('experience-list',{'conversationId':cid})['entries']
            self.assertEqual(len([s for s in after if s.get('detail')=='observed-habit']),1)
