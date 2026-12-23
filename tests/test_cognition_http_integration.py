"""Read/write scope of the optional local index and metadata-only memory journal."""
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import semantic_embeddings
import test_chat


class CognitionHTTPTests(unittest.TestCase):
    setUp = test_chat.ChatTests.setUp
    api = test_chat.ChatTests.api

    def test_explicit_local_vector_build_and_revoke_no_provider(self):
        entry=self.api('memory-save',kind='fact',text='Специалист ремонтирует двигатель.')['entry']
        self.db.append_turn('', 'Вечером обсуждали автомобиль.', 'Записали.', 'test/model')
        status=self.api('semantic-index-status');self.assertEqual(status['indexed'],0)
        with self.assertRaises(HTTPError) as err:self.api('semantic-index-step')
        self.assertEqual(err.exception.code,403);err.exception.close()
        self.assertFalse(self.api('semantic-index-step',confirmed=True)['modelReady'])
        unit=[1.0]+[0.0]*383
        with patch.object(semantic_embeddings,'status',return_value={'state':'ready'}),patch.object(semantic_embeddings,'encode_local',side_effect=lambda root,texts:[unit for _ in texts]):
            previous=self.api('semantic-index-status');self.assertEqual(previous['indexed'],0)
            result=self.api('semantic-index-step',confirmed=True)
            self.assertTrue(result['complete']);self.assertGreaterEqual(result['indexed'],2);self.assertGreaterEqual(result['chunks'],2)
            # Search on the full built index is read-only and follows exact source revalidation.
            notes=self.api('memory-search',query='Механик чинит мотор')['entries']
            self.assertIn(entry['memoryId'],[row['memoryId'] for row in notes])
            self.api('memory-revoke',memoryId=entry['memoryId'],version=entry['version'])
            after=self.api('semantic-index-status');self.assertLess(after['chunks'],result['chunks'])
            self.assertNotIn(entry['memoryId'],[row['memoryId'] for row in self.api('memory-search',query='Механик чинит мотор')['entries']])
        self.assertEqual(self.calls,[])

    def test_ledger_temporal_metadata_does_not_restore_retracted_text(self):
        first=self.api('memory-save',kind='fact',text='Прежняя проверенная запись.')['entry']
        second=self.api('memory-save',kind='fact',text='Новая проверенная запись.',memoryId=first['memoryId'],version=first['version'])['entry']
        ledger=self.api('memory-ledger')['entries'];related=[e for e in ledger if e['memoryId']==first['memoryId']]
        self.assertEqual([e['action'] for e in related],['changed','created'])
        self.assertEqual(related[0]['text'],second['text']);self.assertIsNone(related[1]['text'])
        self.api('memory-revoke',memoryId=second['memoryId'],version=second['version'])
        self.assertTrue(all(e['text'] is None for e in self.api('memory-ledger')['entries'] if e['memoryId']==first['memoryId']))
        self.assertFalse(self.calls)

    def test_selecting_old_fictional_line_requires_exact_context(self):
        self.api('connect',key=test_chat.KEY)
        cid=self.db.append_turn('', 'В нашей сцене открой линию письма: мы в библиотеке. Письмо запечатано.', 'Хорошо.', 'test/model')
        self.db.append_turn(cid,'Открой линию ключа: мы в саду. У меня ключ.','Хорошо.','test/model')
        for _ in range(12):self.db.append_turn(cid,'Дальше','Продолжаем.','test/model')
        local=self.api('scene-checkpoint',id=cid)
        self.assertEqual([(x['name'],x['status']) for x in local['lines']],[('ключ','active'),('письмо','paused')])
        query='Вернёмся к линии письма'
        point=self.api('recall-preview',text=query,id=cid)['checkpoint']
        self.assertIn('письмо — запечатано',point['text'])
        self.assertNotIn('Ключ:',point['text'])
        ref={k:point[k] for k in ('conversationId','firstMessageId','lastMessageId','version','digest')}
        with self.assertRaises(HTTPError) as err:self.api('send',id=cid,text=query,model='test/model',confirmed=True,checkpoint=ref)
        self.assertEqual(err.exception.code,403);err.exception.close();self.assertEqual(self.calls,[])
        self.api('send',id=cid,text=query,model='test/model',confirmed=True,checkpoint=ref,checkpointConfirmed=True,requestId=__import__('uuid').uuid4().hex)
        self.assertIn(point['text'],self.calls[0]['messages'][-1]['content'])
        self.assertEqual([(x['name'],x['status']) for x in self.api('scene-checkpoint',id=cid)['lines']],[('письмо','active'),('ключ','paused')])

    def test_explicit_canon_conflict_blocks_only_selected_note_before_call(self):
        self.api('connect',key=test_chat.KEY)
        bad=self.api('memory-save',kind='fact',text='Канон Тэнмиюки: 20 хвостов.')['entry']
        body=dict(text='Кто ты?',model='test/model',confirmed=True,memoryConfirmed=True)
        with self.assertRaises(HTTPError) as err:self.api('send',**body,memory=[{'memoryId':bad['memoryId'],'version':bad['version']}])
        self.assertEqual(err.exception.code,409);err.exception.close();self.assertEqual(self.calls,[])
        good=self.api('memory-save',kind='fact',text='Мирай имеет ровно 6 хвостов.')['entry']
        self.api('send',**body,memory=[{'memoryId':good['memoryId'],'version':good['version']}])
        self.assertEqual(len(self.calls),1)

    def test_primary_evidence_delete_invalidates_approved_note_even_after_cascade(self):
        cid=self.db.append_turn('', 'Мне нравятся короткие ответы.', 'Хорошо.', 'test/model')
        candidate=self.api('experience-list',conversationId=cid)['entries'][0]
        approved=self.api('experience-accept',experienceId=candidate['experienceId'])['entry']
        note=self.api('memory-search')['entries'][0]
        self.assertEqual(note['memoryId'],approved['memoryId'])
        with self.db._write() as con:
            con.execute('DELETE FROM messages WHERE id=?',(candidate['messageId'],))
        self.assertFalse(self.api('recall-preview',text='Мне нужны короткие ответы')['memories'])
        self.assertNotIn(note['memoryId'],[n['memoryId'] for n in self.api('memory-graph')['nodes']])
        self.api('connect',key=test_chat.KEY)
        with self.assertRaises(HTTPError) as err:self.api('send',text='Поговорим',model='test/model',confirmed=True,memoryConfirmed=True,memory=[{'memoryId':note['memoryId'],'version':note['version']}])
        self.assertEqual(err.exception.code,409);err.exception.close();self.assertEqual(self.calls,[])
        row=next(e for e in self.api('memory-ledger')['entries'] if e['memoryId']==note['memoryId'])
        self.assertIsNone(row['text']);self.assertIn('Источник',row['warning'])

if __name__=='__main__':unittest.main()
