import unittest
from radar_v64 import assess,second_pass,candidate,stamp
from catalyst_v62 import enrich,evaluate
from audit_v64 import collect,simulate,MIN
from news_presentation import format_alert,decision_view
from evaluation_journal import snapshot

now=stamp('2026-12-21T10:00:00+01:00')

def order(**kwargs):
    data=dict(id='x',company='Exempel',title='Exempel får order på 55 MSEK',article_status='ok',
        article_text='En ny kund har lagt en order för leverans i april.',source='MFN',url='https://mfn.se/a/example/order',
        news_type='Order',direction='Positiv',confidence='Hög',news_score=85,publication_precision='exact',
        segment_verified=True,segment='Mid Cap',published=now.isoformat(),risk_v49={'level':'Låg identifierad'},
        decision_metrics={'revenue_pct':12},reaction_v57={'total':{'potential':5,'sustained_rate':.83}},
        forecast_v59={'first60':{'priority':80,'model':{'max':4,'reversal':10}}},
        market_context={'research':{'daily_risk':{'median_turnover_sek':8e6}}})
    data.update(kwargs)
    enrich(data)
    second_pass(data)
    data['radar62']=evaluate(data,now,True,[])
    data['radar64']=assess(data,now,True)
    return data

def bar(n,p=100):
    return dict(t=now+n*MIN,volume=100,open=p,close=p,high=p,low=p)

class RadarTests(unittest.TestCase):
    def test_strong(self):
        i=order()
        r=i['radar64']
        self.assertEqual(r['route'],'Stark')
        self.assertEqual(snapshot(i,now.isoformat())['radar64'],r)
        self.assertEqual(decision_view(i)['radar64'],r)
        e={'first_seen':now.isoformat()}
        self.assertTrue(candidate(i,e,now,set(),'key'))
        self.assertFalse(candidate(i,e,now,{'direction:key'},'key'))
        self.assertFalse(candidate(i,e,now+46*MIN,set(),'key'))
        self.assertFalse(candidate(i,dict(e,pre_alert_sent='x'),now,set(),'key'))
        msg=format_alert(dict(i,zone63={'reason':'För lite historik'}),pre_alert=True)
        self.assertIn('STARK',msg)
        self.assertIn('Poäng '+str(r['score']),msg)
        self.assertIn('Entré 80',msg)
    def test_protections(self):
        for change in (dict(risk_v49={'level':'Hög'}),dict(risk_v49={}),dict(segment_verified=False),
                       dict(title='Exempel ingår kreditfacilitet om 500 MSEK'),dict(direction='Negativ'),
                       dict(url='https://mfn.se.example.org/press'),dict(source='TED'),dict(publication_precision='day'),
                       dict(title='Exempel receives non-binding order'),dict(article_text='')):
            self.assertEqual(order(**change)['radar64']['route'],'App',change)
        self.assertIn('Redan kommunicerad',order(title='Tidigare kommunicerad order')['radar64']['penalties'])
    def test_second_pass(self):
        base=dict(news_type='Ej klassificerad',direction='Oklar',news_score=None,forecast_v59={},
                  title='Platform moves from pilot to production',article_text='Already handling 200000 calls in production.',
                  company_profile={'marketCap':500000000,'currency':'SEK'})
        good=order(**base)
        self.assertEqual(good['radar64']['route'],'Explosiv')
        self.assertIsNone(good['radar64']['entry'])
        self.assertIn('EXPLOSIV',format_alert(dict(good,zone63={'reason':'Historik saknas'})))
        for title in ['Plans to move from pilot to production','Pilot to production cancelled']:
            self.assertIsNone(order(**dict(base,title=title))['news_score'])
        risk=order(**base,risk_v49={'level':'Mycket hög','forecast_hold':True})
        self.assertEqual(risk['radar64']['route'],'App')
        self.assertTrue(risk['radar64']['evidence'])
        self.assertLess(risk['radar64']['score'],50)
        self.assertIsNone(risk['radar64']['entry'])
    def test_forward(self):
        bars=[bar(j) for j in range(450)]
        bars[2].update(high=110)
        bars[3]=bar(3,96)
        self.assertFalse(simulate(now,bars,now))
        fills=simulate(now,bars,now+500*MIN)
        self.assertEqual(set(fills),{'1','2','3','5'})
        self.assertEqual(fills['1']['stop']['2'],-4.3)
        self.assertEqual(fills['1']['net']['5'],-.3)
        self.assertEqual(fills['3']['price'],96)
        self.assertEqual(fills['1']['minutes'],1)
        self.assertNotIn('60',simulate(now,bars[:60]+bars[62:],now+500*MIN)['1']['net'])
        r=dict(id='x',ticker='ABC.ST',company='ABC',first_seen=now.isoformat(),
               first=snapshot(order(),now.isoformat()),alert={'side':'BULL','at':(now+2*MIN).isoformat()})
        ledger=collect([r],{},now+500*MIN,lambda _:bars)
        self.assertEqual(ledger['x']['actual']['1']['price'],96)
        self.assertEqual(ledger['x']['fills']['1']['price'],100)
        self.assertFalse(collect([dict(r,superseded_by='y')],ledger,now+500*MIN,lambda _:bars))
