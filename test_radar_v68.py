import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from radar_v68 import assess, preview, scenario
from shadow_v68 import MIN, stamp, collect, end, merge, outcomes, groups
from shadow_ui_v68 import match, move, graph
from test_radar_v64 import day_cases

T=stamp('2026-12-21T10:00:00+01:00')
CASES=[dict(x,total=dict(close=1,adverse=2,favorable=3)) for x in day_cases()]

def event(title='Test utlicensierar medicin med upfront 30 miljoner USD',risk='Förhöjd'):
    return dict(first_seen=T.isoformat(),item=dict(id=title,company='Test',ticker='TEST',
        url='https://mfn.se/test',title=title,article_status='ok',segment_verified=True,
        published=T.isoformat(),publication_precision='exact',
        article_text='Kunden erhåller patent och betalar royalty, lånets villkor och maturity, avtal contract. '*3),
        evaluation_first=dict(source='first_scan',segment='Mid Cap',news_score=None,article_status='ok',
            risk_v49=dict(level=risk),confidence='Låg',direction='Oklar',
            features_v50={'atr':11,'market_cap_log':8},radar64={'entry':80,'score':25}))

def bars():
    return [dict(t=T+n*MIN,volume=100,open=100,low=96,high=110 if n==1 else 104,close=103)
            for n in (0,1,3,7,10,449)]

class ShadowTests(TestCase):
    def test_license(self):
        c=assess([event()],T,CASES)
        self.assertEqual((c['kind'],c['route']),('Utlicensiering','Explosiv'))
        self.assertIn('Låg säkerhet',c['diagnostics'][0])
        self.assertIsNone(c['entry'])
        self.assertIn('EXPLOSIV',preview(c))
        self.assertEqual(c['first']['n'],7)
        json.dumps(c,allow_nan=False)

    def test_high_risk(self):
        for title in ['Klaria ansöker om utökat patentskydd','OptiCept förlänger lån']:
            c=assess([event(title,'Hög')],T,CASES)
            self.assertIsNone(c['entry'])
            self.assertTrue(c['restricted'])
            self.assertEqual(c['route'],'Explosiv')
            self.assertIn('ingen entrésignal',preview(c))

    def test_invalid(self):
        for title in ['Test announces share issue and extends loans','Test nekas patent','Test avser teckna avtal',
                      'Test emission under låneavtal','Test failed primary endpoint']:
            c=assess([event(title)],T,CASES)
            self.assertNotEqual(c['route'],'Explosiv')
            self.assertIsNone(c['first'])
        for key,val in [('url','https://mfn.se.example.org/'),('article_text',''),('segment_verified',False)]:
            e=event();e['item'][key]=val
            self.assertFalse(assess([e],T,CASES)['verified'])

    def test_bilingual(self):
        sv=event('Bolag erhåller order på 200 miljoner kronor')
        en=event('Company receives EUR 18m order for production')
        self.assertEqual(len(list(groups({'a':sv,'b':en},T))),1)
        self.assertEqual(len(list(groups({'a':sv,'b':event('Bolag får order på 10 miljoner')},T))),2)

    def test_no_future(self):
        future=[dict(x,available_at=(T+MIN).isoformat()) for x in CASES]
        self.assertIsNone(assess([event()],T,future)['first'])
        self.assertTrue(assess([event()],T+60*MIN,CASES)['replay'])

    def test_outcome(self):
        c=assess([event()],T,CASES);c['ref']=100
        outcomes(c,bars(),end(T))
        self.assertNotIn('out',c)
        outcomes(c,bars(),end(T)+30*MIN)
        self.assertEqual(move(c),10)
        self.assertTrue(match(c,'Missade uppgångar',10))
        self.assertEqual(c['out']['new']['high'],104)
        self.assertEqual(len(graph(c).data),2)
        c['phase']='pre'
        self.assertIsNone(move(c))

    def test_persistence(self):
        with TemporaryDirectory() as d,patch('shadow_v68.inputs',return_value=(CASES,{})):
            e=event();s={'a':e}
            self.assertEqual(collect(s,T,Path(d),limit=0)['errors'],0)
            path=next(Path(d).glob('*.json'))
            saved=json.loads(path.read_text())
            e['evaluation_first']['news_score']=100
            e['pre_alert_sent']=T.isoformat()
            e['observations']={'20':dict(bar_end=(T+20*MIN).isoformat(),checked_at=(T+21*MIN).isoformat(),
                baseline_type='publication',status='OK',baseline_close=100,close=101)}
            self.assertEqual(collect(s,end(T)+30*MIN,Path(d),lambda _:bars())['errors'],0)
            new=json.loads(path.read_text())
            r=next(iter(merge(new,saved).values()))
            self.assertEqual(r['base'],0)
            self.assertTrue(r['sent'])
            self.assertTrue(r['out'])
            self.assertNotIn('later',r)
            self.assertFalse(match(r,'Missade uppgångar',2))

    def test_followup(self):
        from shadow_v68 import update
        e=event();c=assess([e],T,CASES)
        e['observations']={'30':dict(bar_end=(T+30*MIN).isoformat(),checked_at=(T+31*MIN).isoformat(),
                baseline_type='publication',status='OK',baseline_close=100,close=101)}
        update(c,[e],T+30*MIN,CASES)
        self.assertNotIn('quote',c)
        update(c,[e],T+32*MIN,CASES)
        self.assertEqual(c['later']['price'],101)
        json.dumps(c,allow_nan=False)

    def test_trend_excludes_future(self):
        from shadow_v68 import next_session
        bs=[['2026-10-%02d'%day,100,102,98,100,1234] for day in range(1,30)]
        trend=[dict(day='2026-12-21',strength=50,close=100,base=100)]
        self.assertIsNone(next_session(trend,bs[:7]))
        self.assertEqual(next_session(trend,bs+[["2026-12-22",100,170,99,150,345]]),
                         dict(n=27,median=0,low=0,high=0))

    def test_late_move_does_not_change_decision(self):
        from shadow_v68 import update
        e=event('Notice of shareholder meeting')
        c=assess([e],T,CASES)
        e['observations']={'20':dict(bar_end=(T+20*MIN).isoformat(),checked_at=(T+23*MIN).isoformat(),
                baseline_type='publication',status='OK',baseline_close=100,close=107)}
        update(c,[e],T+21*MIN,CASES)
        self.assertNotIn('observed_rise',c)
        update(c,[e],T+23*MIN,CASES)
        self.assertEqual(c['observed_rise']['move'],7)
        self.assertEqual(c['route'],'Övrig')
        self.assertIsNone(c['first'])
