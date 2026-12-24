"""Internet 4.0: factual cards and PDF reading from the consented HTTP entry point."""
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError
import zlib
import test_chat
from cloudru import ChatError
from world_insight import analyze
from world_pdf import extract_pdf
import world_research as wr

def source(n,host,s):
    return dict(id=str(n),url='https://'+host+'/article',title='Atlas 32',excerpt=s,
                sourceDate='2026-03-01',dateKind='reported-publication',accessedAt='2026-03-02')

def make_pdf(text='Methods: we surveyed 100 participants. Results: we observed an increase.',compress=True,font=b'Helvetica',cyrillic=False):
    alphabet=list(dict.fromkeys(text))
    if cyrillic:
        codes=bytes(alphabet.index(c)+1 for c in text)
        stream=b'BT /F1 12 Tf <'+codes.hex().encode()+b'> Tj ET'
    else:stream=b'BT /F1 12 Tf ('+text.encode()+b') Tj ET'
    if compress:stream=zlib.compress(stream)
    ss=[b'<< /Type /Catalog /Pages 2 0 R >>',b'<< /Type /Pages /Count 1 /Kids [3 0 R] >>',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 400] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>',
        b'<< /Length '+str(len(stream)).encode()+(b' /Filter /FlateDecode' if compress else b'')+b' >>\nstream\n'+stream+b'\nendstream',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /'+font+b' /Encoding /WinAnsiEncoding >>',
        b'<< /Title (This is metadata, not visible source text.) >>']
    if cyrillic:
        ss[4]=b'<< /Type /Font /Subtype /TrueType /BaseFont /Example /ToUnicode 7 0 R >>'
        mapping=b'1 begincodespacerange\n<00> <FF>\nendcodespacerange\n'+str(len(alphabet)).encode()+b' beginbfchar\n'+b''.join(
            ('<%02X> <%s>\n'%(i,c.encode('utf-16-be').hex())).encode() for i,c in enumerate(alphabet,1))+b'endbfchar'
        ss.append(b'<< /Length '+str(len(mapping)).encode()+b' >>\nstream\n'+mapping+b'\nendstream')
    data=b'%PDF-1.4\n';offsets=[]
    for i,body in enumerate(ss,1):
        offsets.append(len(data));data+=str(i).encode()+b' 0 obj\n'+body+b'\nendobj\n'
    end=len(data);length=str(len(ss)+1).encode()
    return data+b'xref\n0 '+length+b'\n0000000000 65535 f \n'+b''.join(('%010d 00000 n \n'%n).encode() for n in offsets)+b'trailer\n<< /Size '+length+b' /Root 1 0 R /Info 6 0 R >>\nstartxref\n'+str(end).encode()+b'\n%%EOF\n'

class ExtractiveResearch(TestCase):
    def test_analysis_cards_are_literal_and_attributed_no_unearned_agreement(self):
        rows=[source(1,'doi.org','Methods: we surveyed 100 participants. Results: we observed a difference. Limitations: small sample.'),
              source(2,'forum.example.org','Я использую эту модель неделю. Батареи хватает до вечера.'),
              source(3,'example.net','Atlas 32: 990 RUB. Atlas 32 | вес: 3 кг.'),
              source(4,'example.com','Atlas 32: 1020 RUB. Atlas 32 — вес: 3,1 кг.'),
              source(5,'example.edu','Заголовок в индексе GDELT; текст статьи не получен.'),
              source(6,'example.us','Atlas 32 Pro: вес: 6 кг.')]
        got=analyze(rows,'Atlas 32');self.assertEqual({x['label'] for x in got['scienceNotes']},{'Метод или выборка','Сообщаемый результат','Оговорка авторов'})
        self.assertEqual(len(got['discussionNotes']),1);self.assertEqual(got['discussionNotes'][0]['sourceId'],'2')
        p,=got['priceComparisons'];self.assertEqual(p['amounts'],['990','1020'])
        g,=got['specComparisons'];self.assertEqual(g['product'],'Atlas 32');self.assertFalse(g['sameValue'])
        for key in ('claimEvidence','scienceNotes','discussionNotes','productSpecs'):
            for c in got[key]:
                row=next(r for r in rows if r['id']==c['sourceId'])
                self.assertEqual(row['url'],c['url']);self.assertIn(c['quote'],row['excerpt']);self.assertNotEqual(c['sourceId'],'5')
        self.assertEqual(analyze(rows,'Atlas 32',secret='Atlas')['claimEvidence'],[])

    def test_pdf_referenced_text_only_precise_limits(self):
        for compressed in (False,True):
            self.assertEqual(extract_pdf(make_pdf('Only the referenced page text should appear.',compressed)),'Only the referenced page text should appear.')
        phrase='Метод: мы опросили двести участников исследования.'
        self.assertEqual(extract_pdf(make_pdf(phrase,cyrillic=True)),phrase)
        for data in (make_pdf(font=b'CustomFont'),make_pdf().replace(b'/Info 6 0 R',b'/Encrypt 6 0 R'),b'%PDF-1.7\n%Scan'):
            with self.assertRaises(ChatError):extract_pdf(data)

class PdfEntry(TestCase):
    api=test_chat.ChatTests.api
    def setUp(self):test_chat.ChatTests.setUp(self)
    def test_pdf_entry_from_world_read_takes_exact_source_and_deep_approval(self):
        self.api('world-settings',provider='searxng',endpoint='https://search.example.org',confirmed=True)
        p=self.api('world-auto-preview',text='research study',query='research study',category='science',model='test/model',conversationId='')
        doc=dict(url='https://example.net/research.pdf',title='Open research',content='Open abstract only.')
        with patch.object(wr,'_fetch_json',return_value={'results':[doc]}):
            r=self.api('world-auto-search',plan=p['plan'],previewDigest=p['previewDigest'],confirmed=True)
        a=r['results'][0];body=dict(researchId=r['researchId'],sourceId=a['id'],url=a['url'],deep=True,confirmed=True)
        with patch.object(wr,'_page_bytes',return_value=make_pdf()) as page:
            for changed in ({'url':'https://example.com/other.pdf'},{'confirmed':False}):
                with self.assertRaises(HTTPError) as err:self.api('world-read',**dict(body,**changed))
                err.exception.close()
            page.assert_not_called();read=self.api('world-read',**body)
        self.assertEqual(page.call_args.args[0],doc['url']);self.assertIn('100 participants',read['results'][0]['excerpt']);self.assertEqual(read['results'][0]['kind'],'pdf-extract')
        self.assertEqual(read['insights']['scienceNotes'][0]['url'],doc['url']);self.assertFalse(self.calls)
