"""Model change is explicit, ordinary history never jumps provider runs."""
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from uuid import uuid4
import test_chat
from persona import SYSTEM_PROMPT


class ModelChoiceHTTP(unittest.TestCase):
    setUp = test_chat.ChatTests.setUp
    api = test_chat.ChatTests.api

    def send(self,cid,model,text):
        return self.api('send',id=cid,model=model,text=text,confirmed=True,requestId=str(uuid4()))

    def test_selected_model_disappears_no_default_substitution(self):
        self.api('connect',key=test_chat.KEY)
        cid=self.send('','test/model','Первый вопрос')['id']
        self.assertEqual(self.db.get_setting('cloud.model'),'test/model')
        with patch('cloudru.list_models',return_value=[{'id':'test/other','billable':True}]):
            info=self.api('models')
        self.assertEqual(info['selected'],'');self.assertTrue(info['modelMissing'])
        self.assertEqual(self.db.get_setting('cloud.model'),'test/model')
        with self.assertRaises(HTTPError) as err:self.send(cid,'test/model','Ещё вопрос')
        err.exception.close();self.assertEqual(len(self.calls),1)
        self.api('select',model='test/other')
        self.send(cid,'test/other','Новый вопрос')
        self.assertEqual(len(self.calls),2)
        self.assertNotIn('Первый вопрос',str(self.calls[-1]['messages']))

    def test_same_model_suffix_only_and_stable_persona_after_two_switches(self):
        self.api('connect',key=test_chat.KEY)
        cid=self.send('','test/model','Первый уникальный текст QZ8372')['id']
        self.send(cid,'test/model','Вторая реплика')
        self.assertIn('QZ8372',str(self.calls[-1]['messages']))
        self.api('select',model='test/other')
        self.send(cid,'test/other','Новая тема ZK392')
        self.assertNotIn('QZ8372',str(self.calls[-1]['messages']))
        self.send(cid,'test/other','Продолжим')
        self.assertIn('ZK392',str(self.calls[-1]['messages']))
        self.api('select',model='test/model')
        self.send(cid,'test/model','Возвращаемся')
        self.assertNotIn('QZ8372',str(self.calls[-1]['messages']))
        self.assertNotIn('ZK392',str(self.calls[-1]['messages']))
        for call in self.calls:self.assertTrue(call['messages'][0]['content'].startswith(SYSTEM_PROMPT))
        self.assertEqual(len(self.api('history',id=cid)['messages']),10)
