"""Existing letter -> exact local preview -> one explicit model send; no paid calls."""
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import cloudru
import test_chat
import test_queen_letters_http as fixtures
from test_queen_letters_http import ASK, PERSONAL, OFFICIAL


class Correspondence(TestCase):
    api=test_chat.ChatTests.api
    fails=fixtures.Letters.fails
    send=fixtures.Letters.send
    def setUp(self):
        test_chat.ChatTests.setUp(self)
        self.api('connect',key=test_chat.KEY)
    def first(self,q=ASK,a=PERSONAL,**kw):
        r,_,_=self.send(q,a,**kw)
        return r['id'],r['turn']['assistant']['messageId']
    def prepare(self,c,i):
        text=f'Ответь на письмо Тэнмиюки №{i}:\nВ северном архиве я нашёл другую дату.'
        p=self.api('queen-letter-preview',id=c,text=text,model='test/model')
        b=dict(id=c,model='test/model',text=text,confirmed=True,requestId=str(uuid4()),letterMarks=True,
               letterReply=p['source'],letterReplyConfirmed=True)
        return p,b
    def test_receipt_digest_exact_single_call_and_no_inherited_context(self):
        c,mid=self.first('Напиши официальное письмо от королевы',OFFICIAL)
        earlier,_=self.first(a=PERSONAL.replace('на полке','на Аметистовой полке'),id=c)
        self.assertEqual(earlier,c)
        p,b=self.prepare(c,mid)
        self.assertEqual(p['text'],OFFICIAL)
        s=p['source'];self.assertEqual((s['kind'],s['messageId'],s['conversationId']),('official',mid,c))
        self.assertEqual(self.api('queen-letter-preview',id=c,messageId=mid,model='test/model'),p)
        self.assertEqual(self.api('queen-letter-preview',id=c,text='Обычный вопрос'),dict(source=None,text=''))
        self.assertEqual(self.api('state')['queenLettersUnread'],2)
        with patch.object(cloudru,'complete',return_value=OFFICIAL.replace('на утро','на среду')) as provider:
            out=self.api('send',**b)
            self.assertEqual(self.api('send',**b),out)
            self.assertEqual(provider.call_count,1)
            msgs=provider.call_args.args[2]
            self.assertEqual([m['role'] for m in msgs],['system','user'])
            self.assertIn('уместный для двора титул',msgs[0]['content'])
            self.assertNotIn(OFFICIAL,msgs[0]['content']);self.assertNotIn('Аметистовой',repr(msgs))
            self.assertEqual(msgs[-1]['content'].count(OFFICIAL),1);self.assertIn(b['text'],msgs[-1]['content'])
            self.fails(409,'send',**dict(b,letterReply=dict(s,digest='invalid')))
        new=out['turn']['assistant']
        for view in (new,self.api('request-status',requestId=b['requestId'],letterMarks=True)['result']['turn']['assistant'],
                     self.api('history',id=c,aroundId=new['messageId'],limit=1,includeIds=True,letterMarks=True)['messages'][0]):
            self.assertEqual(view['queenLetter']['replyTo'],mid)
            self.assertEqual(view['queenLetter']['kind'],'official')
            self.assertIn('среду',view['queenLetter']['subject'])
            self.assertEqual(view['queenLetter']['createdAt'],new['queenLetter']['createdAt'])
        row=self.api('queen-letters',id=c)['entries'][0]
        self.assertEqual(row['replyTo'],mid);self.assertEqual(row['subject'],new['queenLetter']['subject'])
    def test_no_consent_bad_references_empty_body_wrong_model_not_sent(self):
        c,i=self.first();other,_=self.first();p,b=self.prepare(c,i);ref=p['source']
        def attempt(code,**changes):
            self.fails(code,'send',**dict(b,**changes))
        with patch.object(cloudru,'complete',side_effect=AssertionError('unexpected provider')) as call:
            attempt(403,letterReplyConfirmed=False);attempt(403,letterReplyConfirmed=1);attempt(403,confirmed=False)
            attempt(409,letterReply={});attempt(409,letterReply=dict(ref,messageId=True))
            attempt(409,letterReply=dict(ref,digest='0'*64));attempt(409,text='Обычное сообщение')
            attempt(409,id=other);attempt(404,id=other,letterReply=dict(ref,conversationId=other))
            attempt(409,model='test/other');self.fails(409,'queen-letter-preview',id=c,messageId=i,model='test/other')
            attempt(400,text=f'Ответь на письмо Тэнмиюки №{i}:\n ')
            attempt(400,text='Ответь на письмо Тэнмиюки №123456789012345678901:\nОтвет')
            self.fails(400,'queen-letter-preview',id=c,messageId=True)
            self.fails(400,'queen-letter-preview',id=c,text=b['text'],messageId=i)
            self.fails(400,'queen-letter-preview',id=c,messageId=i,text=None)
            self.assertEqual(call.call_count,0)
    def test_edit_before_consent_and_after_saved_reply_is_source_safe(self):
        c,i=self.first();p,b=self.prepare(c,i)
        with self.db._write() as con:con.execute("UPDATE messages SET content='other' WHERE id=?",(i,))
        with patch.object(cloudru,'complete',side_effect=AssertionError('unexpected cloud')):
            self.fails(404,'send',**b);self.fails(404,'queen-letter-preview',id=c,messageId=i)
        c,i=self.first();p,b=self.prepare(c,i)
        with patch.object(cloudru,'complete',return_value=PERSONAL):
            later=self.api('send',**b)['turn']['assistant']['messageId']
        with self.db._write() as con:con.execute('DELETE FROM messages WHERE id=?',(i,))
        entry,=self.api('queen-letters',id=c)['entries']
        self.assertEqual(entry['messageId'],later);self.assertNotIn('replyTo',entry)
        self.assertEqual(self.api('request-status',requestId=b['requestId'],letterMarks=True)['result']['turn']['assistant']['messageId'],later)
        self.api('delete',id=c)
        self.assertEqual(self.api('queen-letters',id=c)['entries'],[])
    def test_unread_filter_favorites_and_locally_computed_bounded_subject(self):
        c,old=self.first(a='Дорогой друг!\nТема: Из архива вернули письмо с полярной станции. Потом была другая история.\nТэнмиюка')
        c,read=self.first(id=c);c,new=self.first(id=c,a='Дорогой друг!\n'+'Я отправила тебе письмо с севера '*11+'\nТэнмиюка')
        self.api('queen-letter',id=c,messageId=read,read=True,favorite=True)
        self.api('queen-letter',id=c,messageId=old,favorite=True)
        page=self.api('queen-letters',id=c,unread=True,limit=1)
        self.assertEqual(page['unreadCount'],2);self.assertEqual(page['entries'][0]['messageId'],new)
        self.assertLessEqual(len(page['entries'][0]['subject']),72)
        next_page=self.api('queen-letters',id=c,unread=True,limit=1,beforeId=page['nextBeforeId'])
        self.assertEqual(next_page['entries'][0]['subject'],'Из архива вернули письмо с полярной станции')
        self.assertFalse(next_page['more'])
        self.assertEqual([x['messageId'] for x in self.api('queen-letters',favorites=True,unread=True)['entries']],[old])
        self.assertEqual(len(self.api('queen-letters',unread=False)['entries']),3)
        self.fails(400,'queen-letters',unread=1)
    def test_provider_partial_or_unsigned_no_new_chain_link_and_private_not_eligible(self):
        c,i=self.first();p,b=self.prepare(c,i)
        with patch.object(cloudru,'complete_stream',side_effect=cloudru.ChatError('Ответ оборвался.',502)):
            self.fails(502,'send',**dict(b,stream=True))
        self.assertEqual(self.api('request-status',requestId=b['requestId'])['status'],'unknown')
        with patch.object(cloudru,'complete',return_value='Просто разговор, а не письмо.'):
            rejected=self.api('send',**dict(b,requestId=str(uuid4())))
            self.assertNotIn('queenLetter',rejected['turn']['assistant'])
        private_c,private_id=self.first(a=PERSONAL.replace('на полке','на листе с паролем'))
        self.fails(404,'queen-letter-preview',id=private_c,messageId=private_id)
        self.assertEqual(self.api('queen-letters')['unreadCount'],1)
        with self.db._connect() as con:self.assertFalse(con.execute('SELECT 1 FROM queen_letter_replies').fetchone())
