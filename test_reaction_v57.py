import unittest
# Include app-curve regression cases in the existing configured CI suite.
from test_reaction_curve_v57 import ReactionCurveTests
from datetime import datetime,timedelta
from reaction_v57 import TZ,anchor,build_case,forecast,view,stamp
from news_presentation import reaction_details,format_alert
from persist_news_state import merge_entry

class ReactionTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,17,10,5,tzinfo=TZ)
        self.pub=datetime(2026,12,17,9,30,tzinfo=TZ)
        self.item=dict(company='Target',segment='Mid Cap',direction='Positiv',news_score=65,news_type='Order',
                       publication_precision='exact',published=self.pub.isoformat(),title='Order')
    def case(self,i,segment='Mid Cap',value=3,direction='Positiv',phase='intraday',future=False):
        a=datetime(2026,12,10 if not future else 17,9,30,tzinfo=TZ)
        return dict(company=f'{segment}{i}',segment=segment,direction=direction,score=65,kind='Order',
                    published=a.isoformat(),anchor=a.isoformat(),available_at=(a+timedelta(hours=8)).isoformat(),phase=phase,
                    total=dict(favorable=value,adverse=2,close=2,peak_minutes=20,sustained=True,hit_first=True),
                    checkpoints=[dict(elapsed=20,reaction=1,favorable=value/2,adverse=1,close=.5,sustained=False,hit_first=False)])
    def data(self):
        return ([self.case(i,'Mid Cap',3) for i in range(6)]+[self.case(i,'First North',8) for i in range(6)]+[self.case(99,value=100,future=True)],{})
    def test_segment_and_cutoff(self):
        mid=forecast(self.item,self.now,data=self.data())
        small=forecast(dict(self.item,segment='First North'),self.now,data=self.data())
        self.assertEqual(mid['total']['potential'],3)
        self.assertEqual(small['total']['potential'],8)
        self.assertEqual(mid['total']['n'],6)
        self.assertEqual(mid['total']['same_segment_n'],6)
        self.assertEqual(mid['total']['sustained_rate'],1)
        self.assertEqual(mid['total']['adverse_p90'],-2)
    def test_remaining_is_conditioned_on_observation(self):
        t=self.pub+timedelta(minutes=20)
        obs=dict(status='OK',baseline_type='publication',bar_end=t.isoformat(),checked_at=(t+timedelta(minutes=10)).isoformat(),change_pct=1.,close=101.)
        result=forecast(self.item,self.now,obs,data=self.data())
        self.assertEqual(result['remaining']['potential'],1.5)
        self.assertEqual(result['remaining']['hit_first_rate'],0)
        self.assertIsNone(forecast(self.item,self.now+timedelta(hours=1),obs,data=self.data())['remaining'])
        self.assertIsNone(forecast(self.item,self.now,dict(obs,baseline_type='detection'),data=self.data())['remaining'])
        self.assertIsNone(forecast(self.item,self.now,dict(obs,checked_at=(self.now+timedelta(minutes=1)).isoformat()),data=self.data())['remaining'])
        i=dict(self.item,reaction_v57=forecast(self.item,self.now,data=self.data()),reaction_update_v57=result)
        self.assertIsNone(view(i,self.now+timedelta(hours=1))['remaining'])
        self.assertIsNotNone(view(i,self.now)['remaining'])
    def test_falls_back_but_does_not_invent_bear(self):
        r=forecast(dict(self.item,segment='Small Cap'),self.now,data=self.data())
        self.assertEqual(r['total']['scope'],'Segmentviktad bred referens')
        self.assertIsNone(forecast(dict(self.item,direction='Negativ'),self.now,data=self.data())['total'])
        bear=forecast(dict(self.item,direction='Negativ'),self.now,data=([self.case(i,direction='Negativ') for i in range(6)],{}))
        self.assertEqual(bear['total']['potential'],-3)
        self.assertEqual(bear['total']['adverse_p90'],2)
    def test_pre_anchor_separate_and_high_risk_reference(self):
        p=datetime(2026,12,12,15,tzinfo=TZ)
        self.assertEqual(anchor(p),datetime(2026,12,14,9,tzinfo=TZ))
        i=dict(self.item,published=(self.pub-timedelta(hours=2)).isoformat())
        self.assertIsNone(forecast(i,self.now,data=self.data())['total'])
        high=dict(self.item,risk_v49={'forecast_hold':True})
        r=forecast(high,self.now,data=self.data())
        self.assertEqual(r['total']['potential'],3)
        self.assertTrue(r['risk_reference'])
        self.assertIsNone(r['remaining'])
        self.assertIn('Hög risk',r['status'])
        legacy=dict(high,reaction_v57=dict(version='5.7',direction='Positiv',total=None))
        from unittest.mock import patch
        with patch('reaction_v57.inputs',return_value=self.data()):
            restored=view(legacy,self.now)
            self.assertTrue(restored['retrospective'])
            self.assertEqual(restored['total']['potential'],3)
            self.assertTrue(reaction_details(legacy,self.now)['risk_reference'])
        stale_update=dict(version='5.7',direction='Positiv',remaining={'potential':99},quote_asof=self.now.isoformat())
        self.assertIsNone(view(dict(high,reaction_v57=r,reaction_update_v57=stale_update),self.now)['remaining'])
        self.assertIsNone(forecast(high,self.now,data=([],{}))['total'])
    def test_case_completed_only_and_checkpoint(self):
        a=datetime(2026,12,10,9,30,tzinfo=TZ)
        event=dict(company='Test',ticker='TEST.ST',segment='Mid Cap',direction='Positiv',score=60,pub=a.isoformat())
        def b(t,p,hi=None,lo=None):
            return dict(t=t,open=p,close=p,high=hi or p,low=lo or p,volume=100)
        bars=[b(a-timedelta(minutes=1),100),b(a,101,103),b(a+timedelta(minutes=4),102),
              b(a+timedelta(minutes=5),103,104,101),b(a.replace(hour=17,minute=25),103)]
        c=build_case(event,bars,self.now)
        self.assertAlmostEqual(c['total']['favorable'],4)
        self.assertEqual(c['total']['peak_minutes'],5)
        self.assertTrue(c['total']['sustained'])
        point=next(x for x in c['checkpoints'] if x['elapsed']==5)
        self.assertAlmostEqual(point['favorable'],100*(104/102-1))
        self.assertIsNone(build_case(event,bars,a+timedelta(hours=1)))
    def test_shared_presentation_and_existing_layout_contract(self):
        i=dict(self.item,reaction_v57=forecast(self.item,self.now,data=self.data()))
        self.assertIn('+3,0',reaction_details(i,self.now)['total'])
        message=format_alert(i)
        self.assertIn('KURSPROGNOS 5.7',message)
        self.assertIn('Total kurspotential: +3,0',message)
        self.assertIn('Uthållighet',message)
        self.assertIn('KURSPROGNOS 5.6',message)
        self.assertLessEqual(len(message.encode('utf-16-le'))//2,3900)
    def test_merge_and_preserve(self):
        from news_followup import preserve_forecast
        initial=forecast(self.item,self.now,data=self.data())
        a={'first_seen':self.pub.isoformat(),'item':dict(self.item,reaction_v57=initial),'observations':{}}
        b=dict(a,item=dict(self.item,reaction_v57=dict(initial,at=(self.now+timedelta(minutes=5)).isoformat())))
        self.assertEqual(merge_entry(a,b)['item']['reaction_v57']['at'],initial['at'])
        item=dict(self.item,engine_version='5.0');preserve_forecast(item,a)
        self.assertEqual(item['reaction_v57'],initial)
if __name__=='__main__':unittest.main()
