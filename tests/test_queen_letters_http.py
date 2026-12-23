"""Loopback HTTP, actual SQLite, synthetic single provider calls. No live model."""
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError
from uuid import uuid4

import cloudru
import test_chat
from chat import Chat
from storage import Database

PERSONAL="Дорогой друг!\n\nЯ оставила на полке тот самый том, о котором мы говорили.\n\nТэнмиюка"
OFFICIAL="Уважаемые члены совета!\nЗаседание о городском мосте назначено на утро.\nС уважением, Тэнмиюка"
ASK="Напиши мне личное письмо Тэнмиюки"


class Letters(TestCase):
    api=test_chat.ChatTests.api
    def setUp(self):
        test_chat.ChatTests.setUp(self)
        self.api('connect',key=test_chat.KEY)
    def send(self,q=ASK,a=PERSONAL,**kw):
        body=dict(model="test/model",text=q,confirmed=True,requestId=str(uuid4()),letterMarks=True)
        body.update(kw)
        with patch.object(cloudru,'complete',return_value=a) as provider:
            out=self.api('send',**body)
            self.assertEqual(provider.call_count,1)
            msgs=provider.call_args.args[2]
        return out,body,msgs
    def fails(self,code,route,**kw):
        with self.assertRaises(HTTPError) as err:self.api(route,**kw)
        self.assertEqual(err.exception.code,code)
        err.exception.close()

    def test_fictional_letter_is_not_real_learning_or_promise(self):
        for prompt,answer in ((ASK,PERSONAL),(ASK,"Я обещаю завтра написать отчет.")):
            out,_,_=self.send(prompt,answer)
            cid=out["id"];aid=out["turn"]["assistant"]["messageId"]
            with self.db._connect() as con:
                self.assertEqual(con.execute("SELECT COUNT(*) FROM reflection_turns WHERE cid=?",(cid,)).fetchone()[0],0)
                self.assertEqual(con.execute("SELECT COUNT(*) FROM experience_candidates WHERE cid=?",(cid,)).fetchone()[0],0)
                self.assertEqual(con.execute("SELECT fiction FROM history_pair_index WHERE answer_id=?",(aid,)).fetchone(),(1,))
        out,_,_=self.send()
        (entry,)=self.api("queen-letters",id=out["id"])["entries"]
        with self.db._connect() as con:
            self.assertEqual(entry["createdAt"],con.execute("SELECT created_utc FROM messages WHERE id=?",(entry["messageId"],)).fetchone()[0])

    def test_exact_commit_archive_notifications_replay_restart(self):
        out,b,msgs=self.send();cid=out['id'];a=out['turn']['assistant'];mid=a['messageId']
        self.assertEqual(a['content'],PERSONAL)
        self.assertEqual({k:a['queenLetter'][k] for k in ('kind','read','favorite')},dict(kind='personal',read=False,favorite=False))
        self.assertEqual(msgs[-1]['content'],ASK)
        self.assertIn('камерный голос',msgs[0]['content'])
        with patch.object(cloudru,'request',side_effect=AssertionError('no provider')):
            self.assertEqual(self.api('send',**b),out)
            status=self.api('request-status',requestId=b['requestId'],letterMarks=True)
            self.assertEqual(status['result']['turn']['assistant'],a)
            self.assertNotIn('queenLetter',self.api('request-status',requestId=b['requestId'])['result']['turn']['assistant'])
            self.assertTrue(self.api('state')['queenLetters'])
            self.assertEqual(self.api('state')['queenLettersUnread'],1)
            archive=self.api('queen-letters');entry,=archive['entries']
            self.assertEqual(entry['messageId'],mid);self.assertEqual(entry['conversationId'],cid)
            self.assertNotIn(PERSONAL,repr(archive))
            self.assertIn('queenLetter',self.api('history',id=cid,limit=2,includeIds=True,letterMarks=True)['messages'][-1])
            self.assertNotIn('queenLetter',self.api('history',id=cid,limit=2,includeIds=True)['messages'][-1])
            for _ in range(2):self.assertEqual(self.api('queen-letter',id=cid,messageId=mid,read=True,favorite=True)['unreadCount'],0)
            local=Chat(self.root,Database(self.root),True,lambda:{})
            with local.lock:
                fav=local.handle('queen-letters',{'favorites':True})
                self.assertEqual(fav['entries'][0]['favorite'],True);self.assertTrue(fav['entries'][0]['read'])
                with self.assertRaises(cloudru.ChatError) as e:
                    local.handle('queen-letter',{'id':cid,'messageId':mid,'favorite':False})
                self.assertEqual(e.exception.status,403)
            self.assertEqual(self.api('request-status',requestId=b['requestId'],letterMarks=True)['result']['turn']['assistant']['queenLetter'],dict(a['queenLetter'],read=True,favorite=True))
            self.api('queen-letter',id=cid,messageId=mid,favorite=False)
            self.assertEqual(self.api('queen-letters',favorites=True)['entries'],[])
        with self.db._connect() as con:
            self.assertEqual([x[1] for x in con.execute('pragma table_info(queen_letters)')],['answer_id','user_id','cid','kind','seen','favorite'])

    def test_written_reply_named_story_official_and_exact_user_only(self):
        out,_,msgs=self.send('Напиши официальное письмо от королевы',OFFICIAL)
        self.assertIn('уместный для двора титул',msgs[0]['content'])
        self.assertEqual(out['turn']['assistant']['queenLetter']['kind'],'official')
        for q in ('В нашей сцене напиши письмо','Напиши личное письмо от королевы по истории «Тихий сад»','Ответь на моё письмо в нашей истории: Я принесу карту к северным воротам.'):
            out,_,msgs=self.send(q)
            self.assertEqual(out['turn']['assistant']['queenLetter']['kind'],'personal')
            self.assertEqual(msgs[-1]['content'],q)
            for detail in ('Тихий сад','Я принесу карту'):
                self.assertNotIn(detail,msgs[0]['content'])
        self.assertIn('именно на приведённое письмо',msgs[0]['content'])
        page=self.api('queen-letters',limit=2);p2=self.api('queen-letters',limit=2,beforeId=page['nextBeforeId'])
        self.assertTrue(page['more']);self.assertFalse(p2['more'])
        self.assertEqual(len(set(x['messageId'] for x in page['entries']+p2['entries'])),4)
        self.assertEqual(self.api('queen-letters',id=out['id'])['entries'][0]['conversationId'],out['id'])

    def test_false_positives_legacy_unsigned_malformed_secret_not_archived(self):
        for q,a in [(ASK,'Вот несколько идей для письма.'),(ASK,'Дорогой друг!\nОчень содержательный текст, но без подписи.'),(ASK,'Дорогой друг\n\nТэнмиюка'),(ASK,'Текст. '*8500+'\nТэнмиюка'),(ASK,PERSONAL.replace('на полке','в паспорте')),(ASK,PERSONAL.replace('на полке','[ключ скрыт]')),
                    ('Напиши официальное письмо поставщику',OFFICIAL),('Приведи пример: «Напиши мне личное письмо Тэнмиюки»',PERSONAL),('Нет, не пиши письмо от королевы',PERSONAL),('В нашей сцене прочитай письмо',PERSONAL),
                    ('Ответь на моё письмо в нашей истории: '+('а'*6200),PERSONAL)]:
            out,_,_=self.send(q,a)
            self.assertNotIn('queenLetter',out['turn']['assistant'])
        with patch.object(cloudru,'complete',return_value=PERSONAL):
            old=self.api('send',text=ASK,model='test/model',confirmed=True)
            self.assertNotIn('turn',old)
        self.assertEqual(self.api('state')['queenLettersUnread'],0)
        self.assertEqual(self.api('queen-letters')['entries'],[])

    def test_edited_or_deleted_sources_invalidate_not_recovered_by_reverting(self):
        for which in ('user','assistant','delete','model','clear receipt'):
            out,b,_=self.send()
            mid=out['turn']['assistant']['messageId'];cid=out['id']
            if which=='delete':
                self.api('delete',id=cid)
            else:
                with self.db._write() as con:
                    if which=='model':con.execute("UPDATE messages SET model='other/model' WHERE id=?",(mid,))
                    elif which=='clear receipt':con.execute('DELETE FROM chat_requests WHERE request_id=?',(b['requestId'].replace('-',''),))
                    else:
                        i=out['turn'][which]['messageId'];orig=out['turn'][which]['content']
                        con.execute("UPDATE messages SET content='edited' WHERE id=?",(i,))
                        con.execute("UPDATE messages SET content=? WHERE id=?",(orig,i))
            self.assertEqual(self.api('queen-letters',id=cid)['entries'],[])
            self.assertEqual(self.api('state')['queenLettersUnread'],0)
            self.fails(404,'queen-letter',messageId=mid,id=cid,read=True)
    def test_provider_failure_never_badged_and_online_retries_never_triggered(self):
        rid=str(uuid4());b=dict(requestId=rid,text=ASK,model='test/model',confirmed=True,stream=True,letterMarks=True)
        def fail(k,m,msgs,emit):
            emit(PERSONAL)
            self.assertEqual(self.api('queen-letters')['unreadCount'],0)
            raise cloudru.ChatError('Поток оборвался.',502)
        with patch.object(cloudru,'complete_stream',side_effect=fail) as p:
            self.fails(502,'send',**b)
            self.assertEqual(self.api('request-status',requestId=rid,letterMarks=True),{'status':'unknown'})
            self.fails(409,'send',**b)
            self.assertEqual(p.call_count,1)
        self.assertEqual(self.api('state')['queenLettersUnread'],0)

    def test_argument_validation_other_conversation_and_local_counts(self):
        a,b,_=self.send();mid=a['turn']['assistant']['messageId']
        other,_,_=self.send()
        self.fails(404,'queen-letter',id=other['id'],messageId=mid,favorite=True)
        for args in ({'favorites':1},{'limit':51},{'beforeId':False},{'id':[]}):
            self.fails(400,'queen-letters',**args)
        for args in ({'favorite':0},{},{'read':'true'},{'read':True,'favorite':None}):
            self.fails(400,'queen-letter',id=a['id'],messageId=mid,**args)
        self.assertEqual(self.api('queen-letters')['unreadCount'],2)
