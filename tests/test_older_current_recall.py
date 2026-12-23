"""Explicitly recalled archives are local quotations, never ordinary context."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from cloudru import ChatError
from conversation_recall import Recall
from experience import Experience
from memory import Memory
from storage import Database


class OlderCurrentTests(unittest.TestCase):
    query='Вспомни в этом диалоге про ремонт автомобиля'
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name);self.db=Database(self.root);self.db.initialize()
        self.r=Recall(self.db);self.m=Memory(self.db)
    def turn(self,q,a='Ответ записан.',cid='',model='one'):
        return self.db.append_turn(cid,q,a,model)
    def age(self,c,n=10,model='one'):
        for i in range(n):self.turn('Новая заметка номер '+str(i),'Принято.',c,model)
    def preview(self,c,q=None,**kw):
        return self.r.preview(q or self.query,c,600,model=kw.pop('model','one'),**kw)['turns']
    def context(self,c,ref,**kw):
        return self.r.context([ref],c,kw.pop('confirmed',True),query=kw.pop('query',self.query),
                              model=kw.pop('model','one'),offsetMinutes=kw.pop('offset',600),**kw)

    def test_explicit_scope_both_models_cutoff_and_exact_consent(self):
        c=self.turn('Посторонняя первая реплика для названия','Ответ.',model='third')
        self.turn('Обсудим ремонт автомобиля','Нужна новая прокладка.',c)
        self.turn('Ремонт автомобиля','Другая модель.',c,'two')
        self.turn('Ремонт автомобиля','Вообще другой диалог.')
        self.age(c,9)
        self.assertFalse(self.preview(c))
        self.age(c,1)
        turn,=self.preview(c)
        self.assertEqual(turn['scope'],'older-current')
        self.assertIn('Нужна новая прокладка',turn['text'])
        self.assertNotIn('Другая модель',turn['text'])
        self.assertNotIn('Посторонняя',turn['text'])
        ref={k:turn[k] for k in ('conversationId','userId','assistantId','digest')}
        self.r=Recall(Database(self.root))
        self.assertEqual(self.context(c,ref),turn['text'])
        self.assertEqual(self.r.context([],c,False,query=self.query,model='one'), '')
        for kw in ({'confirmed':False},{'model':'two'},{'offset':0},{'query':'Дальше'},
                   {'query':'Найди в этом диалоге ремонт автомобиля'},{'secret':'прокладка'}):
            with self.subTest(kw=kw),self.assertRaises(ChatError):self.context(c,ref,**kw)
        # Ordinary cross-thread browsing is unchanged, but never substitutes for
        # an explicit this-thread request or accepts its source in this scope.
        (other,)=self.r.preview('Вспомни наш разговор про ремонт автомобиля',c)['turns']
        self.assertNotEqual(other['conversationId'],c)
        with self.assertRaises(ChatError):self.context(c,other)
        self.assertFalse(self.preview(c,model='two'))
        with self.db._write() as con:con.execute("UPDATE messages SET model='two' WHERE id=?",(ref['userId'],))
        with self.assertRaises(ChatError):self.context(c,ref)
        self.assertFalse(self.preview(c))

    def test_changed_deleted_or_ambiguous_never_silently_substitute(self):
        c=self.turn('Ремонт автомобиля','Важна прокладка.')
        self.age(c)
        ref,=self.preview(c)
        with self.db._write() as con:con.execute("UPDATE messages SET content='Теперь нужна другая деталь.' WHERE id=?",(ref['assistantId'],))
        with self.assertRaises(ChatError):self.context(c,ref)
        self.turn('Ремонт автомобиля','Смотрели реле.',c)
        self.age(c)
        self.turn('Ремонт автомобиля','В другой раз проверяли насос.',c)
        self.age(c)
        self.assertFalse(self.preview(c))
        for q in ('Дальше','Привет','Если попрошу: найди в этом диалоге ремонт автомобиля',
                  'Найди в этом диалоге «ремонт автомобиля»','Найди в этом диалоге ранее',
                  'Поищи в этом чате аэропорт','Поищи в этом чате ремонт или насос'):
            self.assertFalse(self.preview(c,q))
        self.db.delete_conversation(c)
        with self.assertRaises(ChatError):self.context(c,ref)

    def test_thread_archive_respects_literary_source_and_no_unscoped_embeddings(self):
        c=self.turn('В нашей сцене запомнилась серебряная арка.','Арка у замка.')
        self.age(c)
        with patch('semantic_embeddings.rank',side_effect=AssertionError('unexpected network or semantic search')):
            self.assertFalse(self.preview(c,'Вспомни в этом диалоге про серебряную арку'))
            q='Найди в этом чате сцену про серебряную арку'
            ref,=self.preview(c,q)
            self.assertEqual(ref['sourceType'],'scene')
            self.assertIn('Цитата вымышленной сцены',self.context(c,ref,query=q))
            self.assertFalse(self.preview(c,q,secret='серебряная'))

    def test_explicit_conflict_blocks_attachment_without_mutating_current_note(self):
        c=self.turn('Я предпочитаю короткие ответы.')
        exp=Experience(self.db)
        (candidate,)=exp.handle('experience-list',{'conversationId':c})['entries']
        exp.handle('experience-accept',{'experienceId':candidate['experienceId']})
        old,=self.m.search()['entries'];ref={k:old[k] for k in ('memoryId','version')}
        q='Теперь я предпочитаю подробные ответы.'
        result=self.r.preview(q,c,model='one')
        self.assertEqual(result['conflicts'][0]['text'],old['text'])
        self.assertEqual(result['conflicts'][0]['sourceId'],c)
        self.assertNotIn(old['memoryId'],[r['memoryId'] for r in result['memories']])
        with self.assertRaises(ChatError) as err:self.m.context([ref],confirmed=True,current_text=q)
        self.assertEqual(err.exception.status,409)
        for not_a_correction in ('Она сказала: «Я предпочитаю подробные ответы».','Если я предпочитаю подробные ответы?',
                                 'Я предпочитаю короткие ответы.','По замыслу Тэнмиюка любит длинные ответы.'):
            self.assertNotIn('conflicts',self.r.preview(not_a_correction,c,model='one'))
            self.assertIn(old['text'],self.m.context([ref],confirmed=True,current_text=not_a_correction))
        self.assertEqual(self.m.search()['entries'],[old])
        self.assertNotIn('conflicts',self.r.preview(q,c,secret='короткие'))
        manual=self.m.save(dict(text='В проекте Tenmiyuka файл запуска: run.bat.',kind='fact'))['entry']
        with self.assertRaises(ChatError):self.m.context([manual],confirmed=True,current_text='Поправка: в проекте Tenmiyuka файл запуска: start.bat.')
        self.assertIn('run.bat',self.m.context([manual],confirmed=True,current_text='В проекте Mizuyori файл запуска: start.bat.'))

if __name__=='__main__':unittest.main()
