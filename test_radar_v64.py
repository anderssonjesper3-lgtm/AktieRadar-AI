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

    def test_followup_keeps_first_score_even_after_rescan(self):
        from news_monitor import followup_item,momentum_update_candidate
        from signal_data_v51 import panel_view
        from segment_v58 import policy
        from entry_v61 import reprice
        i=order(segment='Small Cap',news_score=65)
        self.assertFalse(policy(i)['allowed'])
        self.assertEqual(i['radar64']['route'],'Stark')
        view=decision_view(i)
        snap=dict(sent_at=now.isoformat(),view=view,policy='news-first-v43')
        obs=dict(status='OK',bar_end=(now+20*MIN).isoformat(),change_pct=3,
                 relative_volume=2,reaction='Positiv reaktion')
        e=dict(pre_alert_snapshot=snap,observations={'20':obs})
        later=dict(i,news_score=22,radar64={'route':'App','score':20},segment_policy_v58=policy(i))
        frozen=followup_item(later,e)
        self.assertEqual(momentum_update_candidate(frozen,e,now+25*MIN,set()),obs)
        self.assertIn('Poäng 80/100',format_alert(frozen,obs,followup=True))
        self.assertEqual(panel_view(dict(item=later,entry=e,sends=[(now,snap)]),now)['score'],80)
        self.assertIsNone(followup_item(dict(later,risk_v49={'level':'Hög'}),e))
        self.assertIsNone(followup_item(dict(later,direction='Negativ'),e))
        self.assertEqual(later['radar64']['score'],20)
        self.assertEqual(reprice(view,[],now)['original'],80)

    def test_single_deduction_and_entry(self):
        from entry_v61 import reprice
        i=order(title='Previously announced order worth SEK 55 million',news_score=99,
                company_profile={'currency':'SEK','marketCap':100000000},zone63={'reason':'För lite historik'})
        view=decision_view(i)
        self.assertEqual(i['radar64']['route'],'Explosiv')
        self.assertEqual(reprice(view,[],now)['original'],60)
        self.assertEqual(view['forecast_v59']['first60']['priority'],80)
        self.assertIn('Poäng 72/100',format_alert(i,pre_alert=True))
        self.assertIn('Poäng 72/100',format_alert(i,dict(change_pct=3,relative_volume=3),followup=True))
        j=dict(i,news_score=94,v43_news_only_score=99,
               market_context=dict(i['market_context'],applied_adjustment=-5,prior_deduction=5))
        self.assertEqual(assess(j,now)['score'],i['radar64']['score'])
        self.assertEqual(assess(j,now)['entry'],60)
        self.assertEqual(j['news_score'],94)

    def test_missing_entry_stays_missing(self):
        from entry_v61 import reprice
        view=decision_view(order())
        view['radar64']=dict(view['radar64'],route='Explosiv',entry=None)
        self.assertIsNone(reprice(view,[],now)['original'])

    def test_white_pearl(self):
        from news_ai_pilot import deduplicate_news
        sv=order(title='White Pearl Technology Group erhåller ny order om cirka 211 MSEK inom AI Factory',
                 company='White Pearl Technology',url='https://mfn.se/a/example/sv',zone63={'reason':'Ingen marginal'})
        en=dict(sv,id='en',title='White Pearl Technology Group receives new AI Factory order worth approximately SEK 211 million',url='https://mfn.se/a/example/en')
        merged,=deduplicate_news([en,sv])
        self.assertEqual(merged['title'],sv['title'])
        for word,new in [('211','212'),('Factory','Hardware')]:
            self.assertEqual(len(deduplicate_news([sv,dict(en,title=en['title'].replace(word,new))])),2)
        msg=format_alert(sv,pre_alert=True)
        self.assertIn('Potential kvar från aktuell kurs · Okänd',msg)
        self.assertNotIn('Historisk mediantopp',msg)
        follow=format_alert(sv,dict(bar_end=now.isoformat(),close=10.32,change_pct=13.16),followup=True)
        self.assertIn('Sedan nyhet +13,16 %',follow)
        self.assertIn('Potential kvar från fördröjd kurs · Okänd',follow)

    def test_minute_boundaries(self):
        from alert_minutes import trace
        path=trace(now,now+1.75*MIN,[bar(-1,90),bar(0,100),bar(1,110),bar(2,120),bar(3,130)])
        self.assertEqual([x['price'] for x in path.values()],[90,100,110,120])
        self.assertEqual(list(trace(now,now+MIN,[bar(0,100)])),['complete'])
        self.assertEqual(trace(now,now+MIN,[bar(-10,90),bar(0,100)])['before']['price'],90)

    def test_deferred_ted(self):
        from news_ai_pilot import run_news_only
        from unittest.mock import patch
        with patch('news_ai_pilot.scan_detailed',return_value=([],[],[])) as scan, patch('news_ai_pilot.ted_awards',return_value=[]) as ted:
            run_news_only({'companies':[]},scope='press')
            ted.assert_not_called()
            result=run_news_only({'companies':[]},scope='ted')
            scan.assert_called_once()
            ted.assert_called_once()
            self.assertEqual(result['diagnostics'][0]['feed'],'TED')

    def test_fetch_once(self):
        from news_ai_pilot import load_sources
        from unittest.mock import patch
        items=[dict(company='Test',url='one')]*2+[dict(company='Test',source='TED')]
        with patch('article_context.read_article',return_value={'text':'x'}) as fetch:
            articles,profiles=load_sources(items,{'Test':{}},None,lambda c:dict(id=1))
            self.assertEqual(articles['one']['text'],'x')
            self.assertEqual(profiles['Test']['id'],1)
            fetch.assert_called_once_with('one')
