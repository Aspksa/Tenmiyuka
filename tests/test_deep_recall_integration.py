"""Local search entry point, migration/backup and provider consent tests."""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from uuid import uuid4

import test_chat
import storage
from conversation_recall import Recall


class DeepRecallIntegrationTests(unittest.TestCase):
    setUp = test_chat.ChatTests.setUp
    api = test_chat.ChatTests.api

    def test_local_search_includes_current_and_older_chats_without_provider(self):
        c1=self.db.append_turn('', 'Обсуждали ремонт автомобиля.', 'Начали с двигателя.', 'test/model')
        c2=self.db.append_turn('', 'Записал отчёт о работе.', 'Поняла.', 'test/model')
        for i in range(25):
            self.db.append_turn(c2, f'Запись {i} о рыбалке.', 'Дальше.', 'test/model')
        hits=self.api('history-search',query='ремонт автомобиля')['turns']
        self.assertTrue(hits)
        self.assertEqual(hits[0]['conversationId'],c1)
        self.assertIn('ремонт автомобиля',hits[0]['text'])
        history=self.api('history',id=c1,includeIds=True)['messages']
        self.assertEqual(history[0]['messageId'],hits[0]['userId'])
        self.assertEqual(history[1]['messageId'],hits[0]['assistantId'])
        self.assertNotIn('messageId',self.api('history',id=c1)['messages'][0])
        self.assertFalse(self.calls)
        self.api('delete',id=c1)
        self.assertFalse(self.api('history-search',query='ремонт автомобиля')['turns'])

    def test_index_failure_does_not_repeat_or_lose_successful_chat(self):
        self.api('connect',key=test_chat.KEY)
        body=dict(model='test/model',text='Обновил приложение.',confirmed=True,requestId=str(uuid4()))
        with patch.object(storage,'index_pair',side_effect=sqlite3.OperationalError('test index fault')):
            first=self.api('send',**body)
        again=self.api('send',**body)
        self.assertEqual(first['answer'],again['answer'])
        self.assertEqual(first['id'],again['id'])
        self.assertEqual(len(self.calls),1)
        self.assertEqual(len(self.api('history',id=first['id'])['messages']),2)
        with self.db._connect() as con:
            self.assertEqual(con.execute('SELECT count(*) FROM history_index_repairs').fetchone()[0],1)
        reopened=storage.Database(self.root);reopened.initialize()
        with reopened._connect() as con:
            self.assertEqual(con.execute('SELECT count(*) FROM history_index_repairs').fetchone()[0],0)
        self.assertTrue(Recall(reopened).search_history('приложение')['turns'])

    def test_selected_old_fragment_requires_exact_confirmation(self):
        self.api('connect',key=test_chat.KEY)
        old=self.db.append_turn('', 'Мы обсуждали ремонт автомобиля.', 'Проверили двигатель.', 'test/model')
        other=self.db.append_turn('', 'Что нового?', 'Есть новости.', 'test/model')
        text='Вспомни наш разговор про ремонт автомобиля'
        suggestions=self.api('recall-preview',text=text,id=other)['turns']
        self.assertEqual(len(suggestions),1)
        self.assertEqual(suggestions[0]['conversationId'],old)
        ref={k:suggestions[0][k] for k in ('conversationId','userId','assistantId','digest')}
        request=dict(model='test/model',text=text,id=other,confirmed=True,recall=[ref])
        with self.assertRaises(HTTPError) as err:self.api('send',**request)
        self.assertEqual(err.exception.code,403);err.exception.close();self.assertFalse(self.calls)
        self.api('send',**request,recallConfirmed=True,requestId=str(uuid4()))
        self.assertEqual(len(self.calls),1)
        self.assertIn(suggestions[0]['text'],self.calls[0]['messages'][-1]['content'])


class IndexMigrationTests(unittest.TestCase):
    def test_older_database_backfill_and_backup(self):
        with tempfile.TemporaryDirectory() as folder:
            db=storage.Database(Path(folder));db.path.parent.mkdir()
            with closing(sqlite3.connect(db.path)) as conn:
                for migration in storage.MIGRATIONS[:-1]:
                    for statement in migration:conn.execute(statement)
                conn.execute(f'PRAGMA application_id={storage.APP_ID}')
                conn.execute(f'PRAGMA user_version={storage.VERSION-1}')
                cid='a'*32;now='2026-01-01T10:00:00+00:00'
                conn.execute('INSERT INTO conversations VALUES (?,?,?)',(cid,'Автомобиль',now))
                conn.executemany('INSERT INTO messages(conversation_id,role,content,model,created_utc) VALUES (?,?,?,?,?)',[
                    (cid,'user','Обсуждали ремонт автомобиля.','mock',now),(cid,'assistant','Проверили двигатель.','mock',now)])
                conn.commit()
            db.initialize();self.assertEqual(db.inspect()['schema'],storage.VERSION)
            self.assertTrue(list((db.path.parent/'backups').glob('*.sqlite3')))
            result=Recall(db).search_history('ремонт автомобиля')['turns']
            self.assertTrue(result);self.assertEqual(result[0]['conversationId'],cid)
            with db._connect() as con:
                self.assertEqual(con.execute('SELECT count(*) FROM history_pair_index').fetchone()[0],1)
            db.initialize();self.assertEqual(Recall(db).search_history('ремонт автомобиля')['turns'],result)
            db.delete_conversation(cid);self.assertFalse(Recall(db).search_history('ремонт автомобиля')['turns'])

if __name__=='__main__':unittest.main()
