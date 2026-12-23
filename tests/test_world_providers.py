import unittest
from unittest.mock import Mock, patch

import world_providers as providers
from cloudru import ChatError
from world_research import _plain, _publisher, _safe_url, _source_date


class ProviderTest(unittest.TestCase):
    stamp = '2026-12-24T05:30:00+00:00'
    secret = 'fixtureprivatepassword1123'

    def run_search(self, provider, response, **kwargs):
        self.fetch = Mock(return_value=response)
        return providers.search(provider, kwargs.pop('query', 'astronomy'), self.stamp, self.secret,
                                fetch=self.fetch, clean_text=_plain, publisher=_publisher,
                                source_date=_source_date, safe_url=_safe_url, **kwargs)

    def test_github_repository_limit_privacy_and_no_extra_calls(self):
        def repo(i):
            name = 'owner/project' + str(i)
            return dict(html_url='https://github.com/'+name, full_name=name, private=False,
                        description='Public <b>description</b>', pushed_at='2025-02-11T00:00:00Z')
        rows = [dict(repo(5), private=True), dict(repo(5), html_url='https://notgithub.com/a/b'),
                dict(repo(5), full_name=self.secret + '/x', html_url='https://github.com/'+self.secret+'/x'),
                repo(1), repo(1)] + [repo(i) for i in range(2, 10)]
        found = self.run_search('github', {'items': rows}, time_range='month')
        self.assertEqual(len(found), 5)
        self.assertEqual(found[0]['title'], 'owner/project1')
        self.assertEqual(found[0]['excerpt'], 'Public description')
        self.assertEqual(found[0]['dateKind'], 'revision')
        self.fetch.assert_called_once_with(providers.PROVIDERS['github'], {'q':'astronomy pushed:>=2026-11-24','per_page':5})

    def test_crossref_date_and_metadata(self):
        row = dict(DOI='10.1000/example', title=['Optics'], publisher='Press', published={'date-parts':[[2026]]})
        out = self.run_search('crossref', {'status':'ok','message':{'items':[row,dict(row,DOI='10.1000/another',
                    abstract='<jats:p>An abstract.</jats:p>',published={'date-parts':[[2026,1,1]]})]}}, time_range='year')
        self.assertIsNone(out[0]['sourceDate'])
        self.assertEqual(out[0]['url'],'https://doi.org/10.1000/example')
        self.assertIn('Press',out[0]['excerpt'])
        self.assertEqual(out[1]['sourceDate'],'2026-01-01')
        self.assertEqual(out[1]['excerpt'],'An abstract.')
        self.assertEqual(self.fetch.call_args.args[1]['filter'],'from-pub-date:2025-12-24')

    def test_gdelt_no_false_article_or_publication_date(self):
        sample = dict(url='https://example.org/news/observation', title='Observation',
                      seendate='20261216T173000Z', domain='example.org',language='English')
        out = self.run_search('gdelt', {'articles':[dict(sample,url='https://127.0.0.1/x'),
                            dict(sample,title=self.secret),sample]}, language='en', time_range='day')
        self.assertEqual(len(out),1)
        self.assertIsNone(out[0]['sourceDate'])
        self.assertEqual(out[0]['dateKind'],'unknown')
        self.assertIn('текст статьи не получен',out[0]['excerpt'])
        self.assertEqual(self.fetch.call_args.args[1]['query'],'astronomy sourcelang:eng')
        self.assertEqual(self.fetch.call_args.args[1]['timespan'],'1d')

    def test_forum_no_unrequested_bodies_and_respect_backoff(self):
        sample = dict(title='Filters &amp; tags',link='https://ru.stackoverflow.com/questions/100/example',
                      tags=['python'],creation_date=1609459200, body='UNREQUESTED BODY')
        with patch.object(providers, '_stack_resume', 0):
            out = self.run_search('stackexchange',{'items':[sample], 'backoff':5},language='ru')
            self.assertEqual(out[0]['title'],'Filters & tags')
            self.assertNotIn('UNREQUESTED',str(out))
            self.assertTrue(out[0]['sourceDate'].startswith('2021-01-01'))
            self.assertEqual(self.fetch.call_args.args[1]['site'],'ru.stackoverflow')
            with self.assertRaises(ChatError): self.run_search('stackexchange', {'items':[]},language='en')
            self.fetch.assert_not_called()

    def test_image_metadata_and_unsupported_filters(self):
        row = dict(title='File:Example image.jpg', snippet='Shown <b>here</b>',ns=6,timestamp='2025-03-01T10:00:00Z')
        out = self.run_search('commons',{'query':{'search':[row,dict(row,title='File:Audio.ogg'),dict(row,ns=0)]}})
        self.assertEqual(len(out),1)
        self.assertEqual(out[0]['url'],'https://commons.wikimedia.org/wiki/File:Example_image.jpg')
        self.assertEqual(out[0]['excerpt'],'Shown here')
        self.assertEqual(out[0]['dateKind'],'revision')
        for provider, kwargs in [('commons',dict(time_range='year')), ('gdelt',dict(time_range='year')),
                                 ('stackexchange',dict(language='zh-CN')),('github',dict(query=self.secret))]:
            with self.assertRaises(ChatError):self.run_search(provider,{},**kwargs)
            self.fetch.assert_not_called()

    def test_video_uses_exact_visible_commons_operator_and_no_download(self):
        media = [dict(ns=6, title='File:Astronomy.webm'), dict(ns=6,title='File:Picture.jpg')]
        out = self.run_search('commons', {'query':{'search':media}}, query='astronomy filetype:video')
        self.assertEqual(self.fetch.call_args.args[1]['srsearch'], 'astronomy filetype:video')
        self.assertEqual([x['title'] for x in out], ['File:Astronomy.webm'])
        self.fetch.assert_called_once()

    def test_bad_wrappers_never_report_successful_empty(self):
        for provider, problematic in [('crossref',{'status':'failed','message':'oops'}),('gdelt',{}),
                                      ('github',{'items':[], 'incomplete_results':True}),('stackexchange',{'error_id':400})]:
            with self.assertRaises(ChatError): self.run_search(provider,problematic)
            self.fetch.assert_called_once()
