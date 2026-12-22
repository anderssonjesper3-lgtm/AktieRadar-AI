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


def day_cases():
    cases=[]
    for j in range(7):
        a=now-(j+1)*7*1440*MIN
        cases.append(dict(company='Peer'+str(j),direction='Positiv',kind='Order',segment='Mid Cap',
                          phase='intraday',published=a.isoformat(),anchor=a.isoformat(),
                          available_at=(a+480*MIN).isoformat(),score=85,
                          checkpoints=[dict(elapsed=30,reaction=1,favorable=3,adverse=2,close=-1),
                                       dict(elapsed=60,reaction=2,favorable=1,adverse=1,close=-2)]))
    return cases


def day_demo():
    from test_radar_v64 import now,MIN,order,day_cases,decision_view
    from manual_v62 import render_manual
    from unittest.mock import patch
    i=order(zone63={'ref':100})
    row=dict(item=i,first_sent=now,sends=[(now,dict(view=decision_view(i)))])
    with patch('day_v65.inputs',return_value=(day_cases(),{})):
        render_manual(row,now+30*MIN)


class DayTests(unittest.TestCase):
    def predict(self,cases,**changes):
        from day_v65 import forecast
        args=dict(item=order(),now=now+30*MIN,at=now+30*MIN,price=101,base=100,data=(cases,{}))
        args.update(changes)
        return forecast(**args)

    def test_outcomes(self):
        from day_ui_v65 import svg
        from xml.etree import ElementTree
        m=self.predict(day_cases())
        self.assertEqual((m['close'][1],m['peak'],m['down']),(-1,3,-2))
        self.assertAlmostEqual(m['path'][0][1][1],100/101)
        ElementTree.fromstring(svg(dict(m,actual=[(now,100)])))
        self.assertIn('reason',self.predict(day_cases(),price=115))

    def test_leakage_and_duplicates(self):
        cases=day_cases()[:4]
        self.assertIn('reason',self.predict(cases+cases))
        self.assertIn('reason',self.predict(cases+[dict(day_cases()[5],available_at=now.isoformat())]))
        self.assertIn('reason',self.predict([dict(c,phase='pre') for c in day_cases()]))

    def test_guards(self):
        for args in [dict(at=now+31*MIN),dict(at=now+27*MIN,manual=True),dict(price=0),dict(base=None),
                     dict(item=order(risk_v49={'level':'Hög'})),dict(at=now+9*MIN),
                     dict(now=now+61*MIN),dict(now=now+450*MIN)]:
            self.assertIn('reason',self.predict(day_cases(),**args))

    def test_manual_expiry(self):
        from day_ui_v65 import calculate
        from unittest.mock import patch
        i=order(zone63={'ref':100},ticker='A')
        row=dict(item=i,sends=[(now,dict(view=decision_view(i)))])
        at=now+30*MIN
        with patch('day_v65.inputs',return_value=(day_cases(),{})):
            def calc(n):
                return calculate(row,at+n*MIN,[(at,dict(ask=101),{})],lambda _: [bar(27,102),bar(34,150)])
            self.assertEqual(calc(0)['price'],101)
            self.assertTrue(calc(2)['manual'])
            self.assertEqual(calc(3)['price'],102)
            self.assertFalse(calc(3)['manual'])

    def test_followup(self):
        from day_v65 import telegram
        from unittest.mock import patch
        at=now+30*MIN
        obs=dict(bar_end=at.isoformat(),checked_at=at.isoformat(),close=101,baseline_close=100,
                 status='OK',baseline_type='publication')
        with patch('day_v65.inputs',return_value=(day_cases(),{})):
            lines=telegram(order(),obs,at)
            self.assertIn('Stängning 99,99 kr',lines[1])
            self.assertEqual(telegram(order(),dict(obs,baseline_type='detection'),at),[])

    def test_streamlit_day(self):
        from streamlit.testing.v1 import AppTest
        app=AppTest.from_function(day_demo,default_timeout=15).run()
        app.text_input[1].set_value('101')
        app.button[0].click().run()
        self.assertFalse(app.exception)
        self.assertIn('99,99 kr',str([m.value for m in app.markdown]))

    def test_broad_reference(self):
        from day_v65 import forecast
        from day_ui_v65 import summary_html
        at=now+30*MIN
        cases=day_cases()
        def predict(data):
            return forecast(order(),at,at,113,100,data=(data,{}),allow_broad=True)
        m=predict(cases+cases)
        self.assertTrue(m['broad'])
        self.assertEqual(m['n'],7)
        self.assertEqual(m['close'][1],-1)
        self.assertIn('Grov uppskattning',summary_html(m))
        self.assertIn('111,87 kr',summary_html(m))
        self.assertIn('reason',predict([dict(c,available_at=now.isoformat()) for c in cases]))
        self.assertIn('reason',predict([dict(c,direction='Negativ') for c in cases]))
        self.assertIn('reason',predict([]))
        self.assertIn('reason',forecast(order(),at+31*MIN,at,113,100,data=(cases,{}),allow_broad=True))
        self.assertFalse(self.predict(cases)['broad'])

    def test_broad_replay(self):
        from day_v65 import replay
        self.assertEqual(replay(day_cases(),30)['n'],6)
        self.assertEqual(replay(day_cases(),30)['broad'],4)

    def test_66_always_broad_and_unique(self):
        from day_v66 import peers,target
        t=target(order(),now,{})
        cs=day_cases()
        cs[0]['company']=t['company']
        cs.append(dict(cs[1],company='Other',segment='Small Cap',kind='Rapport'))
        pool,info=peers(t,cs+cs,now+30*MIN,1)
        self.assertEqual((info['n'],info['near'],info['own']),(8,7,1))
        self.assertAlmostEqual(sum(w for c,y,w in pool),1)
        self.assertLessEqual(max(w for c,y,w in pool),.200001)
        self.assertGreater(min(w for c,y,w in pool),0)
        self.assertFalse(peers(t,[dict(c,available_at=now.isoformat()) for c in cs],now+30*MIN,1)[0])

    def test_66_path_cutoff(self):
        from day_v66 import peers,target
        t=dict(target(order(),now,{}),size66=12)
        cs=[dict(c,minutes66=[[5,1],[15,2],[60,8]],size66=12) for c in day_cases()]
        def weights():
            pool,m=peers(t,cs,now+30*MIN,1,[(5,1),(15,2),(60,7)])
            self.assertEqual((m['size_n'],m['shape_n']),(7,7))
            return {c['company']:w for c,y,w in pool}
        first=weights()
        cs[1]['minutes66'][-1][1]=999
        self.assertEqual(first,weights())
        cs[1]['minutes66'][0][1]=15
        self.assertLess(weights()['Peer1'],first['Peer1'])

    def test_66_pullback_sequence(self):
        from day_v66 import episode,pullbacks
        path=[[1,1],[3,4],[12,10],[45,3],[120,6],[150,10]]
        self.assertIsNone(episode(path[:4]))
        e=episode(path)
        self.assertEqual((e['peak'][0],e['low'][0],e['reclaim']),(12,45,150))
        self.assertAlmostEqual(e['draw'],100*(103/110-1))
        cs=day_cases()
        pool=[(dict(c,minutes66=path if j<2 else path[:-1]),{'close':5},1) for j,c in enumerate(cs)]
        d=pullbacks(pool)
        self.assertEqual((d['n'],d['sample'],d['recovered']),(7,7,2))

    def test_66_freeze_and_guard(self):
        from day_v66 import initial
        cs=[dict(c,total=dict(close=1,adverse=2,favorable=3)) for c in day_cases()]
        item=order(zone63={'ref':100,'reason':'Ingen marginal'})
        item['day66']=initial(item,now,(cs,{}))
        self.assertEqual(decision_view(item)['day66']['n'],7)
        self.assertIn('Stängning +1,0 %',format_alert(item,pre_alert=True))
        self.assertIsNone(initial(dict(item,risk_v49={'level':'Hög'}),now,(cs,{})))

    def test_66_minute_capture(self):
        from reaction_collect_v57 import collect
        first=dict(news_score=80,direction='Positiv',news_type='Order',features_v50={'amount_revenue':8})
        record=dict(company='A',publication_precision='exact',published=now.isoformat(),first=first)
        config=dict(companies=[dict(name='A',ticker='A',segment_verified=True,segment='Mid Cap')])
        def source(*args):return [bar(-1),bar(0,101),bar(4,110),bar(15,107),bar(448,103)]
        def run(history=None):
            return collect({'records':{'a':record}},config,now+500*MIN,source,history)
        h=run()
        c=h['cases'][0]
        self.assertEqual(c['size66'],8)
        self.assertEqual(c['minutes66'],[[1,1],[5,10],[16,7],[449,3]])
        c.pop('minutes66')
        self.assertEqual(len(run(h)['cases'][0]['minutes66']),4)
