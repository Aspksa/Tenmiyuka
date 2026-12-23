"""Exercise the normal local HTTP/SQLite entry points, with the provider mocked."""
import unittest
from urllib.error import HTTPError
from uuid import uuid4
from unittest.mock import patch

import storage
import test_chat


class CheckpointGraphIntegrationTests(unittest.TestCase):
    setUp = test_chat.ChatTests.setUp
    api = test_chat.ChatTests.api

    def test_graph_is_read_only_confirmed_sources_only(self):
        state=self.api('state')
        self.assertTrue(state['checkpoints'])
        self.assertEqual(state['semantic']['state'],'absent')
        first=self.api('memory-save',kind='fact',text='Ремонт машины.')['entry']
        second=self.api('memory-save',kind='lesson',text='Автомобиль нужно проверить.')['entry']
        self.db.append_turn('', 'Мне нравятся короткие ответы.', 'Хорошо.', 'test/model')
        graph=self.api('memory-graph')
        self.assertEqual({x['memoryId'] for x in graph['nodes']},{first['memoryId'],second['memoryId']})
        self.assertTrue(graph['edges'])
        self.api('memory-revoke',memoryId=first['memoryId'],version=first['version'])
        current=self.api('memory-graph')
        self.assertEqual([x['memoryId'] for x in current['nodes']],[second['memoryId']])
        self.assertFalse(current['edges']);self.assertFalse(self.calls)

    def test_checkpoint_exact_preview_scoped_and_consent(self):
        self.api('connect',key=test_chat.KEY)
        cid=self.db.append_turn('', 'В нашей сцене мы в саду. У меня ключ. Горит свеча.', 'Я стою у окна.', 'test/model')
        for i in range(12):self.db.append_turn(cid,'Дальше','Продолжаем.','test/model')
        self.assertNotIn('checkpoint',self.api('recall-preview',text='Проверь код',id=cid))
        point=self.api('recall-preview',text='Продолжи сцену',id=cid)['checkpoint']
        self.assertEqual(point,self.api('scene-checkpoint',id=cid)['checkpoint'])
        self.assertIn('Ключ: у персонажа пользователя',point['text'])
        ref={k:point[k] for k in ('conversationId','firstMessageId','lastMessageId','version','digest')}
        body=dict(id=cid,text='Продолжи сцену',model='test/model',confirmed=True,checkpoint=ref,requestId=str(uuid4()))
        with self.assertRaises(HTTPError) as err:self.api('send',**body)
        self.assertEqual(err.exception.code,403);err.exception.close();self.assertEqual(self.calls,[])
        result=self.api('send',**body,checkpointConfirmed=True)
        self.assertEqual(result['id'],cid);self.assertEqual(len(self.calls),1)
        self.assertIn(point['text'],self.calls[0]['messages'][-1]['content'])
        self.assertNotIn(point['text'],self.calls[0]['messages'][0]['content'])
        # Old consent is stale after another completed turn, even within same thread.
        with self.assertRaises(HTTPError) as err:self.api('send',**dict(body,requestId=str(uuid4())),checkpointConfirmed=True)
        self.assertEqual(err.exception.code,409);err.exception.close();self.assertEqual(len(self.calls),1)
        self.api('send',id=cid,text='Стоп',model='test/model',confirmed=True,requestId=str(uuid4()))
        self.assertIsNone(self.api('scene-checkpoint',id=cid)['checkpoint'])

    def test_checkpoint_failure_never_erases_reply_or_leaves_stale_scene(self):
        self.api('connect',key=test_chat.KEY)
        cid=self.db.append_turn('', 'Сцена: мы в саду. У меня ключ.', 'Я стою у окна.', 'test/model')
        body=dict(id=cid,text='Продолжи сцену',model='test/model',confirmed=True,requestId=str(uuid4()))
        with patch.object(storage,'record_checkpoint',side_effect=ValueError('test fault')):
            first=self.api('send',**body)
        self.assertEqual(first,self.api('send',**body));self.assertEqual(len(self.calls),1)
        self.assertIsNone(self.api('scene-checkpoint',id=cid)['checkpoint'])
        self.assertEqual(len(self.api('history',id=cid)['messages']),4)

if __name__=='__main__':unittest.main()
