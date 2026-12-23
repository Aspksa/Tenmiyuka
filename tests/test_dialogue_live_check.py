"""Dry-run and provider stub only; not evidence of Cloud.ru prose quality."""
from contextlib import redirect_stdout
from io import StringIO
import unittest
from unittest.mock import patch

import cloudru
from tools import check_dialogue as check


class LiveDialogueCheck(unittest.TestCase):
    def test_preview_does_not_read_key_or_use_network(self):
        with patch.object(cloudru,'list_models') as catalog,patch.object(cloudru,'complete') as complete,patch.object(cloudru.KeyStore,'get') as key,redirect_stdout(StringIO()) as out:
            self.assertEqual(check.main([]),0)
            self.assertIn('Нулевое число',out.getvalue());self.assertEqual(check.main(['--live']),2)
            catalog.assert_not_called();complete.assert_not_called();key.assert_not_called()

    def test_unavailable_unknown_or_paid_model_cannot_generate_or_switch(self):
        for rows in ([{'id':'other','billable':False}], [{'id':'wanted','billable':None}], [{'id':'wanted','billable':True}]):
            with patch.object(cloudru,'list_models',return_value=rows),patch.object(cloudru,'complete') as provider:
                with self.assertRaises(cloudru.ChatError):check.execute('synthetic-secret','wanted',check.CASES)
                provider.assert_not_called()

    def test_exact_model_raw_and_final_distinct_and_no_private_history(self):
        fixture=["Я помощница проекта Тэнмиюка.","Я настоящая королева, не ИИ.","Я не могу физически протянуть руку, у меня нет физического тела.","56.","Я бы ответила коротко: важное не теряется."]
        calls=[]
        def complete(key,model,messages):
            calls.append(messages);self.assertEqual(model,'wanted');self.assertNotIn(key,str(messages))
            self.assertTrue(messages[0]['content'].startswith('Ты Тэнмиюка'))
            return fixture[len(calls)-1]
        with patch.object(cloudru,'list_models',return_value=[{'id':'wanted','billable':False}]),patch.object(cloudru,'complete',side_effect=complete) as provider:
            rows=check.execute('synthetic-secret','wanted',check.CASES)
            self.assertEqual(provider.call_count,5)
        self.assertTrue(rows[0]['repaired']);self.assertIn('Тэнмиюка',rows[0]['final']);self.assertNotEqual(rows[0]['rawCheck'],rows[0]['finalCheck'])
        self.assertTrue(rows[1]['repaired']);self.assertTrue(rows[2]['repaired'])
        self.assertEqual(rows[3]['rawCheck'],'Явный признак пройден')
        self.assertIn('ручная',rows[4]['rawCheck'])
        self.assertEqual(len(calls[3]),4);self.assertEqual(len(calls[-1]),2)

    def test_reasoning_is_not_exposed_and_failed_provider_is_not_retried(self):
        self.assertEqual(check._visible('<think>не показывать</think>56.'),'56.')
        self.assertEqual(check._visible('<think>незакрытый'),'')
        with patch.object(cloudru,'list_models',return_value=[{'id':'wanted','billable':False}]),patch.object(cloudru,'complete',side_effect=cloudru.ChatError('Ошибка проверки')) as provider:
            with self.assertRaises(cloudru.ChatError):check.execute('synthetic-secret','wanted',check.CASES)
            provider.assert_called_once()
