"""Loopback HTTP with temporary SQLite. Never calls a real cloud model."""
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4
from urllib.error import HTTPError

import cloudru
from chat import Chat
from storage import Database
import test_chat


class ChatPositions(TestCase):
    setUp=test_chat.ChatTests.setUp
    api=test_chat.ChatTests.api

    def turn(self, cid=''):
        cid=self.db.append_turn(cid,'Тестовое сообщение','Тестовый ответ','test/model')
        mid=self.db.messages(cid,limit=1,include_ids=True)[0]['messageId']
        return cid,mid

    def fails(self,code,**kw):
        with self.assertRaises(HTTPError) as e:self.api('chat-position-save',**kw)
        self.assertEqual(e.exception.code,code)
        e.exception.close()

    def test_local_reopen_independent_positions_and_safe_mode(self):
        c,i=self.turn(); d,j=self.turn();_,new=self.turn(c)
        self.assertTrue(self.api('state')['chatPositions'])
        self.assertEqual(self.api('chat-position-get',id=c),{'position':None})
        before=self.db.messages(c)
        with patch.object(cloudru,'request',side_effect=AssertionError('no provider')):
            for cid,mid,ofs in [(c,i,20530),(d,j-1,-30),(c,new,-2),(c,i,20530)]:
                receipt=dict(latest=False,messageId=mid,offset=ofs)
                self.assertEqual(self.api('chat-position-save',id=cid,**receipt),{'position':receipt})
            reopened=Database(self.root);reopened.initialize()
            local=Chat(self.root,reopened,True,lambda:{})
            with local.lock: # portable server restart; no provider lock, state or browser port required
                for cid,mid,ofs in [(c,i,20530),(d,j-1,-30)]:
                    self.assertEqual(local.handle('chat-position-get',{'id':cid})['position'],dict(latest=False,messageId=mid,offset=ofs))
                with self.assertRaises(cloudru.ChatError) as err:local.handle('chat-position-save',dict(id=c,latest=True))
                self.assertEqual(err.exception.status,403)
            recent={'position':dict(messageId=None,offset=0,latest=True)}
            self.assertEqual(self.api('chat-position-save',id=c,latest=True),recent)
            self.assertEqual(local.handle('chat-position-get',{'id':c}),recent)
            self.assertEqual(self.api('state')['lastReadChat'],c)
            self.api('chat-position-save',id=d,latest=False,messageId=j-1,offset=-30)
            self.assertEqual(self.api('state')['lastReadChat'],d)
            self.assertEqual(reopened.recent_chat_position(),d)
            self.assertEqual(self.db.messages(c),before)
            self.assertNotEqual(local.handle('chat-position-get',{'id':c}),local.handle('chat-position-get',{'id':d}))
            self.assertEqual(self.api('memory-search')['entries'],[])
        with self.db._connect() as con:
            self.assertEqual([r[1] for r in con.execute('PRAGMA table_info(chat_positions)')],['cid','message_id','offset_px','opened_utc'])

    def test_anchor_deletion_does_not_seek_an_unrelated_turn(self):
        c,i=self.turn();d,j=self.turn()
        self.api('chat-position-save',id=c,latest=False,messageId=i,offset=13)
        self.fails(404,id=c,latest=False,messageId=j,offset=0)
        self.assertEqual(self.api('chat-position-get',id=c)['position']['messageId'],i)
        with self.db._write() as con:con.execute('DELETE FROM messages WHERE id=?',(i,))
        self.assertIsNone(self.api('chat-position-get',id=c)['position'])
        self.api('chat-position-save',id=d,latest=False,messageId=j,offset=0)
        self.api('delete',id=d)
        self.assertIsNone(self.api('chat-position-get',id=d)['position'])
        self.assertIsNone(self.api('state')['lastReadChat'])
        self.fails(404,id=d,latest=True)
        with self.db._connect() as con:self.assertEqual(con.execute('SELECT COUNT(*) FROM chat_positions').fetchone()[0],0)

    def test_input_types_range_and_missing_sources(self):
        c,i=self.turn()
        for data in ({},{'latest':1},{'latest':False},{'latest':True,'offset':1},{'latest':True,'messageId':i},
                     {'latest':False,'offset':0,'messageId':True},{'latest':False,'offset':1.5,'messageId':i},
                     {'latest':False,'offset':True,'messageId':i},{'latest':False,'offset':1000001,'messageId':i},
                     {'latest':False,'offset':0,'messageId':2**63},{'latest':False,'messageId':i}):
            self.fails(400,id=c,**data)
        for cid in ('', 'bad', 13,[]):self.fails(400,id=cid,latest=True)
        self.fails(404,id=c,latest=False,messageId=2**40,offset=0)
        self.assertEqual(self.api('chat-position-get',id=c),{'position':None})

    def test_actual_utc_dates_legacy_and_paged_history_and_single_durable_replay(self):
        self.api('connect',key=test_chat.KEY)
        rid=str(uuid4());sent=dict(requestId=rid,text='Первая реплика',model='test/model',confirmed=True)
        a=self.api('send',**sent,includeDates=True)
        self.assertEqual(len(self.calls),1)
        self.assertNotIn('includeDates',repr(self.calls))
        self.assertTrue(self.api('state')['historyDates'])
        c=a['id']
        with self.db._write() as con:
            dates=dict(con.execute('SELECT role,created_utc FROM messages WHERE conversation_id=?',(c,)))
            for role in ('user','assistant'):
                self.assertEqual(a['turn'][role]['createdAt'],dates[role])
            # Synthetic chronological fixture bridges midnight on two individual rows.
            con.execute("UPDATE messages SET created_utc=? WHERE conversation_id=? AND role='user'",('2026-12-24T23:59:59.899+00:00',c))
            con.execute("UPDATE messages SET created_utc=? WHERE conversation_id=? AND role='assistant'",('2026-12-25T00:00:00.001+00:00',c))
            dates=dict(con.execute('SELECT role,created_utc FROM messages WHERE conversation_id=?',(c,)))
        for kwargs in ({},{'limit':5,'includeIds':True},{'limit':1,'aroundId':a['turn']['assistant']['messageId']}):
            for m in self.api('history',id=c,includeDates=True,**kwargs)['messages']:self.assertEqual(m['createdAt'],dates[m['role']])
            for m in self.api('history',id=c,**kwargs)['messages']:self.assertNotIn('createdAt',m)
        self.assertNotIn('createdAt',self.api('request-status',requestId=rid)['result']['turn']['assistant'])
        self.assertNotIn('createdAt',self.api('send',**sent)['turn']['user'])
        for role in ('user','assistant'):
            self.assertEqual(self.api('request-status',requestId=rid,includeDates=True)['result']['turn'][role]['createdAt'],dates[role])
        self.assertEqual(len(self.calls),1)
