import unittest
from datetime import datetime,timedelta,timezone
from potential_v48 import forecast,view,excursion,lines

class PotentialTests(unittest.TestCase):
    def setUp(self):
        self.pub=datetime(2026,12,16,7,tzinfo=timezone.utc)
        self.item=dict(company='Test',published=self.pub.isoformat(),publication_precision='exact',news_type='Order',direction='Positiv')
    def test_sparse(self):
        self.assertFalse(forecast(self.item,'T.ST',[],{})['scenarios'])
        self.item['market_context']={'research':{'daily_risk':{'atr14_pct':4}}}
        f=forecast(self.item,'T.ST',[],{})
        self.assertEqual(f['method'],'atr_sensitivity')
        self.assertEqual(f['scenarios']['mid'],4)
    def test_remaining(self):
        item={'potential_v48':{'side':'Positiv','scenarios':{'low':20,'mid':30,'high':40},'reference':.462}}
        v=view(item,manual_price=.55)
        self.assertAlmostEqual(v['remaining']['mid'],9.2,places=1)
        self.assertAlmostEqual(v['targets']['mid'],.6006)
        self.assertEqual(v['threshold_2pct'],.588824)
        self.assertNotIn('remaining',view(item))
    def test_bear(self):
        item={'potential_v48':{'side':'Negativ','scenarios':{'low':5,'mid':10,'high':15},'reference':100}}
        self.assertAlmostEqual(view(item,manual_price=95)['remaining']['mid'],5.26)
    def test_history_includes_negative_and_excludes_future(self):
        history=[]
        for i in range(1,9):
            pub=self.pub-timedelta(days=i)
            obs=[dict(bar_end=(pub+timedelta(minutes=m)).isoformat(),checked_at=(pub+timedelta(minutes=m+15)).isoformat(),baseline_type='publication',relative_volume=1,change_pct=-3 if i<=4 else 6) for m in (20,35,50,80)]
            history.append(dict(company='Test',published=pub.isoformat(),first_seen=pub.isoformat(),kind='Order',direction='Positiv',observations=obs))
        history.append(dict(history[0],published=(self.pub+timedelta(days=1)).isoformat()))
        f=forecast(self.item,'T.ST',history,{})
        self.assertEqual(f['n'],8)
        self.assertEqual(f['scenarios'],{'low':-3,'mid':1.5,'high':6})
    def test_observation_raw_reference(self):
        item={'potential_v48':{'side':'Positiv','scenarios':{'low':20,'mid':30,'high':40},'reference':.4}}
        obs=dict(status='OK',baseline_type='publication',baseline_close=.462,close=.55,opening_price=.55,bar_end='2026-12-16T08:20:00+00:00')
        self.assertAlmostEqual(view(item,obs)['opening_gap_pct'],19.05)
        self.assertAlmostEqual(view(item,obs)['remaining']['mid'],9.2)
        self.assertTrue(any('Fördröjd' in x for x in lines(item,obs)))

    def test_compact_filter(self):
        from news_presentation import select_visible_news
        items=[{'news_score':55},{'news_score':None},{'news_score':15},{'news_score':80}]
        self.assertEqual(select_visible_news(items,[items[-1]],'50+ / granskning'),[items[0],items[1],items[3]])
        self.assertEqual(select_visible_news(items,[items[-1]],'Telegram / starka'),[items[-1]])
        self.assertEqual(select_visible_news(items,[],'Alla nyheter'),items)
