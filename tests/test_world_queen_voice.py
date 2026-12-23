"""Local fictional journal + opted-in milestone post; no external model or external search."""
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import queen_letters as mail
import storage
from experience import Experience
from memory import Memory
from persona_reply import review_reply
from soul_development import development
import test_chat

Q="Важный момент: я дописал первую главу."
CHOICE="В нашей сцене королева решила действовать без плана, потому что она не хотела торопиться."
AFTER="В этой сцене после её решения действовать без плана они пропустили деталь; поэтому она решила пересмотреть свой подход."
SHIFT="По замыслу Тэнмиюка теперь предпочитает чёткий план, потому что в прошлой сцене они пропустили деталь."

class Reflections(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.db=storage.Database(Path(tmp.name));self.db.initialize();self.x=Experience(self.db);self.m=Memory(self.db)
    def write(self,q,cid=""):return self.db.append_turn(cid,q,"Хорошо.","mock")
    def review(self,cid,q,**p):
        e=next(x for x in self.x.handle("experience-list",{"conversationId":cid})["entries"] if x['quote']==q)
        return self.x.handle("experience-accept",dict(experienceId=e['experienceId'],**p))["entry"]
    def page(self,cid,secret=None):
        with self.db._connect() as con:
            con.execute('PRAGMA query_only=ON')
            return development(con,cid,secret)['reflections']
    def inbox(self):return mail.route(self.db,'queen-letters',{'includeScheduled':True},False,None)['entries']
    def test_exact_choice_outcome_opinion_no_inferred_reason_or_stale_dependency(self):
        c=self.write(CHOICE);self.review(c,CHOICE);self.assertFalse(self.page(c))
        self.write(AFTER,c);self.assertFalse(self.page(c));self.review(c,AFTER)
        diary,=self.page(c)
        self.assertIn("Я решила действовать без плана.",diary['text']);self.assertIn("Они пропустили деталь.",diary['text'])
        self.assertIn("Я решила пересмотреть свой подход.",diary['text'])
        self.assertEqual(diary['reason'],"она не хотела торопиться");self.assertEqual(len(diary['sources']),2)
        self.write(SHIFT,c);updated=self.review(c,SHIFT)
        position=self.page(c)[0]
        self.assertEqual(position['label'],"Личная позиция");self.assertEqual(len(position['sources']),3)
        self.assertEqual(position['sources'][-1]['memoryId'],updated['memoryId'])
        self.assertFalse(self.page(c,'деталь'));self.assertFalse(self.page(self.write('Привет.')))
        before=diary['sources'][0];self.m.revoke({k:before[k] for k in ('memoryId','version')})
        self.assertFalse(self.page(c))
    def test_journal_is_literary_source_not_guessed_position(self):
        q="По замыслу Тэнмиюка предпочитает чай, потому что ей нравится аромат."
        c=self.write(q);self.assertFalse(self.page(c));e=self.review(c,q)
        one,=self.page(c);self.assertEqual(one['text'],"Я предпочитаю чай, потому что мне нравится аромат.")
        self.assertEqual(one['sources'][0]['messageId'],e['messageId'])
        other="По замыслу Тэнмиюка теперь предпочитает кофе."
        self.write(other,c);self.review(c,other,replace=dict(memoryId=e['memoryId'],version=1))
        self.assertEqual(self.page(c),[]) # version without a reason cannot inherit an old one
    def test_special_only_on_confirmed_milestone_and_exact_source_once_per_day(self):
        c=self.write("Сегодня я дописал первую главу.")
        self.assertFalse(self.inbox())
        q="Важный момент: я гулял с собакой.";self.write(q,c);self.review(c,q)
        self.assertFalse(self.inbox())
        self.write(Q,c);self.assertFalse(self.inbox())
        with patch.object(mail,'local_now',return_value=datetime(2031,2,5,12,tzinfo=timezone.utc)):
            e=self.review(c,Q)
            q2="Важный момент: я завершил проект.";self.write(q2,c);self.review(c,q2)
        row,=self.inbox();self.assertEqual(row['kind'],'special');self.assertEqual(row['slot'],'special')
        self.assertNotIn('главу',str(row));self.assertNotIn('conversationId',row);self.assertNotIn('memoryId',row)
        id=row['localLetterId']
        opened=mail.route(self.db,'queen-post-open',dict(localLetterId=id),False,None)
        self.assertNotIn(Q,opened['text']);self.assertIn("Тэнмиюка",opened['text'])
        mail.route(self.db,'queen-letter',dict(localLetterId=id,read=True,favorite=True),False,None)
        self.assertTrue(self.inbox()[0]['favorite'])
        self.m.revoke(dict(memoryId=e['memoryId'],version=1));self.assertFalse(self.inbox())
        with self.assertRaises(mail.ChatError):mail.route(self.db,'queen-post-open',dict(localLetterId=id),False,None)
        self.x.handle('experience-restore',dict(experienceId=e['experienceId']))
        with patch.object(mail,'local_now',return_value=datetime(2031,2,6,12,tzinfo=timezone.utc)):
            self.review(c,Q)
            self.assertFalse(self.inbox()) # restoring original source another day doesn't reissue the letter
            q3="Важный момент: мы сдали проект.";self.write(q3,c);last=self.review(c,q3)
            self.assertEqual(len(self.inbox()),1)
        with self.db._write() as con:con.execute("UPDATE messages SET content='Другая запись' WHERE id=?",(last['messageId'],))
        self.assertFalse(self.inbox())
    def test_opt_out_is_independent_and_no_backfill(self):
        self.assertTrue(mail.route(self.db,'queen-post-settings',dict(special=False),False,None)['morning'])
        c=self.write(Q);e=self.review(c,Q)
        self.assertFalse(self.inbox())
        mail.route(self.db,'queen-post-settings',dict(special=True),False,None)
        self.x.handle('experience-accept',dict(experienceId=e['experienceId']))
        self.assertFalse(self.inbox())
    def test_wit_only_on_requested_topic_empty_boilerplate_and_existing_reply_stands(self):
        ask="Пошути по-королевски про совет."
        joke=review_reply(ask,"Конечно.")
        self.assertIn('Совет решил',joke);self.assertNotEqual(review_reply(ask,'Конечно.',[
            {'role':'user','content':ask},{'role':'assistant','content':joke}]),joke)
        for text,answer in ((ask,"Сегодня не хочу шутить."),("Вычитай: «Пошути по-королевски про совет».","Конечно."),
                            ("Посоветуй что-нибудь.","Конечно."),(ask,"Ничто так не удлиняет краткое заседание, как речь о краткости.")):
            self.assertEqual(review_reply(text,answer),answer)

class Upgrade(unittest.TestCase):
    def test_retains_old_ids_read_state_cursor_and_watermark(self):
        with TemporaryDirectory() as work:
            db=storage.Database(Path(work));old=storage.MIGRATIONS[:storage.MIGRATIONS.index(mail.SPECIAL_POST_MIGRATION)]
            with patch.object(storage,'MIGRATIONS',old),patch.object(storage,'VERSION',len(old)),patch.object(db,'_state',return_value={}):
                db.initialize()
                with db._write() as con:
                    con.execute("INSERT INTO queen_post(id,slot,local_day,body,subject,created_utc,seen,favorite) VALUES(9,'morning','2030-07-01','Сохранённое письмо','Утро','2030-07-01',1,1)")
                    con.execute("INSERT INTO queen_post(id,slot,local_day,body,subject,created_utc) VALUES(19,'morning','2030-07-02','Другое','Утро','2030-07-02')")
                    con.execute('DELETE FROM queen_post WHERE id=19')
                    con.execute("UPDATE queen_post_schedule SET slot_watermark=202")
                    old_cursor=con.execute('SELECT seq FROM queen_mail_order').fetchone()[0]
            db.initialize()
            with db._connect() as con:
                self.assertEqual(con.execute('SELECT seq,post_id FROM queen_mail_order').fetchall(),[(old_cursor,9)])
                self.assertEqual(con.execute("SELECT seq FROM sqlite_sequence WHERE name='queen_post'").fetchone()[0],19)
                self.assertEqual(con.execute('SELECT seen,favorite,body FROM queen_post WHERE id=9').fetchone(),(1,1,'Сохранённое письмо'))
                self.assertEqual(con.execute('SELECT slot_watermark FROM queen_post_schedule').fetchone()[0],202)
                self.assertFalse(con.execute('PRAGMA foreign_key_check').fetchall())

class MilestoneHTTP(unittest.TestCase):
    api=test_chat.ChatTests.api
    setUp=test_chat.ChatTests.setUp
    def test_explicit_local_review_archive_undo_needs_no_connected_model(self):
        c=self.db.append_turn('',Q,'Хорошо.','fixture/model')
        e,=self.api('experience-list',conversationId=c)['entries']
        self.assertFalse(self.api('queen-letters',includeScheduled=True)['entries'])
        e=self.api('experience-accept',experienceId=e['experienceId'])['entry']
        row,=self.api('queen-letters',includeScheduled=True)['entries']
        self.assertEqual(row,self.api('queen-schedule-status')['latest'])
        self.assertTrue(self.api('queen-post-open',localLetterId=row['localLetterId'])['text'])
        self.api('memory-revoke',memoryId=e['memoryId'],version=1)
        self.assertFalse(self.api('queen-schedule-status')['latest'])
        self.assertFalse(self.calls)
