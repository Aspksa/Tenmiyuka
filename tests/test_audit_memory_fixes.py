"""Reproduce the memory audit on temporary local databases; no provider dependencies."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from cloudru import ChatError
from conversation_recall import Recall
from experience import Experience
from growth_profile import growth_profile
from local_retrieval import repair_fiction_scope
from memory import Memory
from storage import Database


class MemoryAudit(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.db=Database(Path(t.name));self.db.initialize()
        self.exp=Experience(self.db);self.mem=Memory(self.db)
    def turn(self,q,a='Понятно.',cid='',model='one'):
        return self.db.append_turn(cid,q,a,model)
    def pending(self,c):
        return self.exp.handle('experience-list',{'conversationId':c})['entries']
    def accept(self,c):
        e,=self.pending(c)
        return self.exp.handle('experience-accept',{'experienceId':e['experienceId']})['entry']
    def test_retention_limits_disposable_queue_not_approved_archive(self):
        with patch('experience._MAX_ROWS',2):
            for _ in range(3):
                c=self.turn('Давай вернёмся к главе завтра.')
                self.accept(c)
            for _ in range(4):c=self.turn('Давай вернёмся к проекту завтра.')
            self.assertEqual(len(self.pending(c)),1)
            with self.db._connect() as con:
                self.assertEqual(dict(con.execute('SELECT status,COUNT(*) FROM experience_candidates GROUP BY status')),
                                 {'accepted':3,'pending':2})
            self.assertEqual(self.exp.handle('experience-list',{'offset':3,'status':'accepted'})['entries'],[])
    def test_biography_is_fiction_and_literal_quoted_scene_is_not(self):
        a=self.turn('Тэнмиюка в нашей истории мечтает увидеть цветущие горы.')
        b=self.turn('Вне сцены: как написать слово «в нашей сцене» в заголовке?', 'Это текст «в нашей сцене».')
        r=Recall(self.db)
        self.assertEqual(r.search_history('цветущие горы')['turns'][0]['sourceType'],'scene')
        self.assertFalse(r.preview('Вспомни наш разговор про цветущие горы')['turns'])
        self.assertEqual(r.search_history('заголовке')['turns'][0]['sourceType'],'conversation')
        with self.db._write() as con:
            con.execute('UPDATE history_pair_index SET fiction=1-fiction')
            repair_fiction_scope(con);repair_fiction_scope(con)
            self.assertEqual(dict(con.execute('SELECT cid,fiction FROM history_pair_index')),{a:1,b:0})
    def test_lost_source_not_a_replacement_or_silent_dedup(self):
        q='Я люблю короткие ответы.';c=self.turn(q);old=self.accept(c)
        with self.db._write() as con:con.execute("UPDATE messages SET content='Я передумал.' WHERE id=?",(old['messageId'],))
        self.turn(q,cid=c);fresh,=self.pending(c)
        self.assertTrue(fresh['sourceValid']);self.assertIsNone(fresh['replacement'])
        other=self.turn('Я люблю подробные ответы.');self.assertIsNone(self.pending(other)[0]['replacement'])
        self.accept(c)
    def test_unqualified_success_and_failure_do_not_jump_models(self):
        for report in ('Сработало.','Не сработало.'):
            with self.subTest(report=report):
                c=self.turn('Как открыть журнал?','Открой журнал.',model='first')
                self.turn(report,cid=c,model='second')
                self.assertFalse(self.pending(c))
                self.turn('Как открыть журнал?','Открой журнал.',c,'second')
                self.turn(report,cid=c,model='second')
                self.assertEqual(self.pending(c)[0]['detail'],'success' if report.startswith('С') else 'failure')
    def test_distinct_biographical_evidence_coexists(self):
        sets=[('в детстве рисовала карты','в детстве рисовала карты воображаемых островов'),
              ('в детстве наблюдала за звёздами','в детстве училась различать созвездия'),
              ('мечтает увидеть далёкое море','мечтает побывать у далёкого моря'),
              ('любит читать путевые дневники','любит книги о путешествиях')]
        for clauses in sets:
            for clause in clauses:
                c=self.turn('По замыслу Тэнмиюка '+clause+'.')
                self.assertIsNone(self.pending(c)[0]['replacement']);self.accept(c)
        self.assertEqual(len(self.mem.search()['entries']),8)
    def test_tree_shows_literal_pending_dynamic_or_curated_replacement(self):
        for old,new in [('считает своим главным символом компас','считает своим главным символом медное перо'),
                        ('считает в споре важнее всего быстроту решения','считает в споре важнее всего умение слушать'),
                        ('больше всего любит старый сад','больше всего любит отдыхать в липовой роще')]:
            c=self.turn('По замыслу Тэнмиюка '+old+'.');self.accept(c)
            self.turn('По замыслу Тэнмиюка '+new+'.',cid=c)
            self.assertTrue(self.pending(c)[0]['replacement']['valid'])
            with self.db._connect() as con:
                profile=growth_profile(con,c);conflict,=profile['conflicts']
            self.assertIn(old,conflict['current']['value']);self.assertIn(new,conflict['proposed']['value'])
            self.assertEqual(profile['facets'][1]['confirmed'],1)
    def test_all_26_identical_manual_notes_can_be_managed(self):
        ids={self.mem.save({'kind':'fact','text':'Черновик'})['entry']['memoryId'] for i in range(26)}
        for query in ('','Черновик'):
            a=self.mem.handle('memory-search',{'query':query})
            b=self.mem.handle('memory-search',{'query':query,'offset':a['nextOffset']})
            self.assertEqual((len(a['entries']),a['nextOffset'],len(b['entries']),b['nextOffset']), (25,25,1,None))
            self.assertEqual({e['memoryId'] for e in a['entries']+b['entries']},ids)
        for offset in (-1,True,'25'):
            with self.assertRaises(ChatError):self.mem.handle('memory-search',{'offset':offset})
