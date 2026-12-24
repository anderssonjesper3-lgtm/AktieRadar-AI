import unittest
from unittest.mock import patch,Mock
from tempfile import TemporaryDirectory
from pathlib import Path
from monitor_v71 import *
from future_v71 import dates

NOW=stamp('2026-12-09T18:08:00+01:00')
DAY=stamp('2026-12-23T10:35:00+01:00')
TEXT='Göteborgs tingsrätt kommer den 23 december 2026 kl. 11.00 att meddela beslut i frågor om rekonstruktionens fortsättning.'
def article(body=TEXT,title='Uppdatering efter plansammanträde',pub=NOW):
    return dict(company='Test',published=pub.isoformat(),title=title,article_text=body,url='https://mfn.se/a/test')

class Calendar(unittest.TestCase):
    def setUp(self):
        self.book={'events':{},'seen':{}}
        self.c=list(extract(article()))[0]
    def test_enviro(self):
        self.assertEqual((self.c['start'],self.c['time'],authority(self.c)),('2026-12-23','11:00',COURT))
        self.assertEqual(due(self.c,DAY),'Snart')
        self.assertIsNone(due(self.c,DAY+25*MIN))
    def test_seen(self):
        ingest(self.book,[article(),article()],NOW)
        self.assertEqual(len(self.book['events']),1)
        ingest(self.book,[article('','Företagsrekonstruktion upphör efter att tingsrätten inte beviljat förlängning',DAY)],DAY)
        self.assertEqual(self.book['events'][key(self.c)]['status'],'Möjligt utfall publicerat')
    def test_cancel(self):
        ingest(self.book,[article(),article('','Plansammanträde ställs in',DAY)],DAY)
        self.assertIsNone(due(self.book['events'][key(self.c)],DAY))
    def test_move(self):
        ingest(self.book,[article(),article(TEXT.replace('23 december','28 december'),'Nytt datum för beslut från tingsrätten',DAY)],DAY)
        self.assertEqual(len([c for c in self.book['events'].values() if c['status']=='Planerad']),1)
        self.assertIsNone(due(self.book['events'][key(self.c)],DAY))
    def test_window(self):
        c=list(extract(article('Studieresultat väntas under första kvartalet 2027.')))[0]
        self.assertEqual(c['end'],'2027-03-31')
        self.assertIsNone(due(c,DAY))
        self.assertEqual(str(dates('H2 2027')[0]),'2027-07-01')
    def test_review(self):
        for body in ['The EMA plans to begin the review on January 1, 2027.','Granskningen av EMA planeras inledas den 1 januari 2027.']:
            c=list(extract(article(body)))[0]
            self.assertEqual(c['kind'],'Granskningsstart')
            self.assertEqual(c['certainty'],'Preliminärt')
    def test_date_only(self):
        c=list(extract(article('The interim report will be published on December 23, 2026.')))[0]
        self.assertIsNone(c['time'])
        self.assertEqual(due(c,DAY-timedelta(days=1)),'Förhandsbesked')
        self.assertIsNone(due(c,DAY))
    def test_reject(self):
        for body in ['Anmälan till bolagsstämma senast 20 december 2026','Årsstämma den 31 februari 2027','Delårsrapport för tredje kvartalet 2027','Bolagsstämma den 1 januari 2025']:
            self.assertFalse(list(extract(article(body))))
    def test_conflict(self):
        ingest(self.book,[article(),article(TEXT.replace('11.00','12.00'))],NOW)
        self.assertIsNone(due(self.book['events'][key(self.c)],DAY))
    def test_send_once(self):
        notify=Mock()
        with TemporaryDirectory() as d,patch('monitor_v71.refresh'):
            for i in range(2):
                run({'a':dict(item=article())},{'companies':[]},notify,DAY,Path(d))
            notify.assert_called_once()
            self.assertIn('ingen handelssignal',notify.call_args.args[0])
    def test_failure(self):
        with TemporaryDirectory() as d,patch('monitor_v71.refresh'):
            result=run({'a':dict(item=article())},{'companies':[]},Mock(side_effect=RuntimeError()),DAY,Path(d))
            self.assertEqual(result['failed'],1)
            self.assertFalse(read(Path(d)/FILE)['events'][key(self.c)]['alerts'])
    def test_pre_price(self):
        bars=[dict(t=DAY+i*MIN,volume=1,close=i+1) for i in (0,24,25,26)]
        with patch('article_context.read_article',return_value={}):
            refresh(self.c,DAY+60*MIN,lambda u:[],lambda t:bars,{'Test':'TEST'})
        self.assertEqual(self.c['prices'][0][1],25)
    def test_merge(self):
        ingest(self.book,[article()],NOW)
        c=dict(self.c,alerts={'Snart':'x'})
        out=merge(self.book,dict(events={key(c):c},seen={}))
        self.assertTrue(out['events'][key(c)]['alerts'])
