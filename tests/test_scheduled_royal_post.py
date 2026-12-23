"""Normal show/mark/archive APIs and persisted PC-local time, no Cloud.ru calls."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import queen_letters as letters
from storage import Database
import test_chat
from test_queen_letters_http import ASK,PERSONAL

ZONE=timezone(timedelta(hours=10))
def pc(day,h,m=0):
    return datetime(2030,7,day,h,m,tzinfo=ZONE)

class Schedule(unittest.TestCase):
    def setUp(self):
        f=tempfile.TemporaryDirectory();self.addCleanup(f.cleanup)
        self.root=Path(f.name);self.db=Database(self.root);self.db.initialize()
    def ls(self):
        return letters.route(self.db,'queen-letters',{'includeScheduled':True},False,None)
    def test_boundaries_downtime_first_enable_and_clock_regression(self):
        letters.tick(self.db,pc(1,14));self.assertEqual(self.ls()['entries'],[]) # first open after 09
        letters.tick(self.db,pc(1,16,59));self.assertFalse(self.ls()['entries'])
        letters.tick(self.db,pc(1,17));eve,=self.ls()['entries']
        self.assertEqual((eve['origin'],eve['slot'],eve['kind']),('local-template','evening','reflection'))
        self.assertNotIn('model',eve);self.assertNotIn('conversationId',eve);self.assertNotIn('messageId',eve)
        letters.tick(self.db,pc(1,9)) # backwards clock never reissues
        letters.tick(self.db,pc(5,20));self.assertEqual(len(self.ls()['entries']),2) # 4-day outage: only evening
        letters.tick(self.db,pc(8,3));self.assertEqual(len(self.ls()['entries']),2) # no previous evening
        letters.tick(self.db,pc(8,8,59));letters.tick(self.db,pc(8,9))
        r=self.ls()['entries'][0];self.assertEqual((r['slot'],r['kind']),('morning','personal'))
        self.assertEqual(r['createdAt'],'2030-07-07T23:00:00.000+00:00')
        self.assertEqual(self.db.conversations(),[])
        with self.db._connect() as con:
            for table in ('messages','chat_requests','history_pair_index','experience_candidates','memory_notes','chat_drafts'):
                self.assertEqual(con.execute('SELECT count(*) FROM '+table).fetchone()[0],0,table)
    def test_restart_parallel_and_disabled_slot_no_backfill(self):
        letters.tick(self.db,pc(1,8))
        with ThreadPoolExecutor(max_workers=8) as pool:list(pool.map(lambda i:letters.tick(self.db,pc(1,9)),range(12)))
        p,=self.ls()['entries']
        letters.route(self.db,'queen-letter',dict(localLetterId=p['localLetterId'],read=True,favorite=True),False,None)
        self.db=Database(self.root);self.db.initialize();letters.tick(self.db,pc(1,10))
        q,=self.ls()['entries'];self.assertTrue(q['favorite'] and q['read']);self.assertEqual(p['localLetterId'],q['localLetterId'])
        with patch.object(letters,'local_now',return_value=pc(1,17)):
            pref=letters.route(self.db,'queen-post-settings',dict(evening=False),False,None)
            self.assertTrue(pref['morning']);self.assertFalse(pref['evening'])
            self.assertTrue(letters.route(self.db,'queen-post-settings',dict(evening=True),False,None)['evening'])
        letters.tick(self.db,pc(1,18));self.assertEqual(len(self.ls()['entries']),1)
        letters.tick(self.db,pc(2,17));self.assertEqual(len(self.ls()['entries']),2)
        with self.db._connect() as con:
            count=con.execute('SELECT count(*) FROM queen_post').fetchone()[0]
        self.assertEqual(count,2)
    def test_safe_mode_no_marks_or_schedule_edit(self):
        letters.tick(self.db,pc(1,8));letters.tick(self.db,pc(1,9));i=self.ls()['entries'][0]['localLetterId']
        for route,b in [('queen-post-settings',{'morning':False}),('queen-letter',dict(localLetterId=i,favorite=True))]:
            with self.assertRaises(letters.ChatError) as e:letters.route(self.db,route,b,True,None)
            self.assertEqual(e.exception.status,403)
        self.assertEqual(letters.route(self.db,'queen-schedule-status',{},True,None)['unreadCount'],1)
        self.assertTrue(letters.route(self.db,'queen-post-open',{'localLetterId':i},True,None)['text'].endswith('Тэнмиюка'))

class MailHTTP(unittest.TestCase):
    api=test_chat.ChatTests.api
    def setUp(self):
        p=patch.object(letters,'local_now',return_value=pc(1,8));self.now=p.start();self.addCleanup(p.stop)
        test_chat.ChatTests.setUp(self)
    def test_archive_cursor_favorites_stored_text_offline_and_no_disclosure(self):
        letters.tick(self.db,pc(1,8));letters.tick(self.db,pc(1,9))
        self.assertTrue(self.api('state')['queenScheduledLetters']);self.assertEqual(self.api('state')['queenLettersUnread'],0)
        self.assertEqual(self.api('state',includeScheduled=True)['queenLettersUnread'],1)
        self.assertEqual(self.calls,[])
        latest=self.api('queen-schedule-status');m=latest['latestLocalLetterId']
        original=self.api('queen-post-open',localLetterId=m)
        self.assertFalse(original['entry']['read']);self.assertIn('Тэнмиюка',original['text'])
        self.api('queen-letter',localLetterId=m,read=True,favorite=True)
        self.api('connect',key=test_chat.KEY)
        import cloudru
        from uuid import uuid4
        with patch.object(cloudru,'complete',return_value=PERSONAL) as mock:
            res=self.api('send',text=ASK,model='test/model',confirmed=True,requestId=str(uuid4()))
            mock.assert_called_once(); wire=mock.call_args.args[-1]
            self.assertNotIn(original['text'],str(wire));self.assertEqual([x['role'] for x in wire],['system','user'])
        c=res['id'];i=res['turn']['assistant']['messageId']
        letters.tick(self.db,pc(1,17))
        one=self.api('queen-letters',includeScheduled=True,limit=1)
        two=self.api('queen-letters',includeScheduled=True,limit=1,beforeId=one['nextBeforeId'])
        three=self.api('queen-letters',includeScheduled=True,limit=1,beforeId=two['nextBeforeId'])
        self.assertEqual(one['entries'][0]['slot'],'evening'); self.assertEqual(two['entries'][0]['messageId'],i)
        self.assertEqual(three['entries'][0]['localLetterId'],m);self.assertFalse(three['more'])
        self.assertEqual(self.api('queen-letters',includeScheduled=True,favorites=True)['entries'],three['entries'])
        self.assertEqual(len(self.api('queen-letters',id=c,includeScheduled=True)['entries']),1)
        self.assertEqual(self.api('queen-letter',id=c,messageId=i,read=True,includeScheduled=True)['unreadCount'],1)
        self.assertEqual(len(self.api('queen-letters',includeScheduled=True,unread=True)['entries']),1)
        self.assertEqual(self.api('queen-letters')['entries'][0]['messageId'],i)
        self.api('delete',id=c)
        self.assertEqual(len(self.api('queen-letters',includeScheduled=True)['entries']),2)
        with self.assertRaises(HTTPError):self.api('queen-post-open',localLetterId=False)
        with self.assertRaises(HTTPError):self.api('queen-letter',localLetterId=m,id=c,messageId=i,read=True)
        self.assertEqual(self.api('queen-post-open',localLetterId=m)['text'],original['text'])
    def test_bad_settings_rejected_and_normal_letter_has_its_own_voice(self):
        for b in ({'enabled':'true'},{'morning':1},{'evening':None},{'timezone':'+10'}):
            with self.assertRaises(HTTPError) as e:self.api('queen-post-settings',**b)
            self.assertEqual(e.exception.code,400)
        self.assertTrue(self.api('queen-post-settings')['morning'])
        self.assertIn('не выдавай его за ваше воспоминание',letters.letter_hint(ASK))
        self.assertEqual(letters.letter_hint('Напиши деловое письмо директору'),'')
    def test_running_service_issues_without_any_browser_page_or_model(self):
        # Exercise the actual service loop (a second isolated process would use
        # the same SQLite watermark). No polling API is required to send a letter.
        import threading
        import main
        other=Database(self.root/'другая копия');other.initialize()
        letters.tick(other,pc(2,8));self.now.return_value=pc(2,9)
        seen=threading.Event()
        real=letters.tick
        def observed(db,*args,**kw):
            real(db,*args,**kw)
            if db is other:seen.set()
        with patch.object(main,'DB',other),patch.object(letters,'tick',side_effect=observed):
            with main.create_server() as second:
                thread=threading.Thread(target=second.serve_forever,args=(.01,),daemon=True);thread.start()
                try:self.assertTrue(seen.wait(3))
                finally:second.shutdown();thread.join(3)
        with other._connect() as con:self.assertEqual(con.execute("SELECT slot FROM queen_post").fetchall(),[('morning',)])
        self.assertEqual(self.calls,[])

    def test_shutdown_waits_for_active_mail_database_connection(self):
        import main
        import threading
        other=Database(self.root/'shutdown-race');other.initialize()
        entered,release,stopping,done=(threading.Event() for _ in range(4))
        real=letters.tick
        def held(db,*args,**kwargs):
            if db is not other:return real(db,*args,**kwargs)
            with db._connect() as con:
                con.execute('SELECT id FROM queen_post_schedule').fetchone()
                entered.set()
                if not release.wait(5):raise AssertionError('test did not release connection')
        with patch.object(main,'DB',other),patch.object(letters,'tick',side_effect=held):
            with main.create_server() as second:
                serving=threading.Thread(target=second.serve_forever,args=(.01,),daemon=True)
                def stop():
                    stopping.set();second.shutdown();done.set()
                shutting=threading.Thread(target=stop,daemon=True)
                serving.start()
                try:
                    self.assertTrue(entered.wait(3))
                    shutting.start();self.assertTrue(stopping.wait(3))
                    self.assertFalse(done.wait(.3),'shutdown returned while the mailbox still held SQLite')
                finally:
                    release.set()
                    if not shutting.ident:shutting.start()
                    shutting.join(6);serving.join(6)
                self.assertTrue(done.is_set())
                self.assertFalse(serving.is_alive())
        # Windows refuses this unlink when a connection has leaked.
        other.path.unlink()
        self.assertFalse(other.path.exists())
