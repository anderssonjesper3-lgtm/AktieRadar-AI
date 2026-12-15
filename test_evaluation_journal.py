import unittest
from datetime import datetime,timezone
from evaluation_journal import ingest,evaluate,snapshot,summarize

class EvaluationTests(unittest.TestCase):
    def setUp(self):
        self.data={'schema':1,'records':{}}
        self.config={'companies':[{'name':'Test','ticker':'T'}]}
        self.now=datetime(2026,12,15,12,tzinfo=timezone.utc)
        self.market={'daily_ohlcv':{'T.ST':[[d,p,p,p,10] for d,p in [('2026-12-10',10),('2026-12-11',11),('2026-12-14',12),('2026-12-15',99)]]}}
    def state(self,score=None,at='2026-12-11T08:00:00+00:00'):
        i={'company':'Test','title':'Example','news_score':score,'direction':'Positiv','analysis_version':'4.7'}
        return {'x':{'first_seen':at,'item':i,'evaluation_first':snapshot(i,at)}}
    def test_preserve_first_and_no_lookahead(self):
        s=self.state();ingest(self.data,s,self.config)
        s['x']['item']['news_score']=80
        ingest(self.data,s,self.config)
        evaluate(self.data,self.market,self.now)
        r=self.data['records']['x']
        self.assertIsNone(r['first']['news_score'])
        self.assertEqual(r['latest']['news_score'],80)
        self.assertEqual(r['outcome']['D0']['return_pct'],10)
        self.assertEqual(r['outcome']['D1']['return_pct'],20)
        self.assertNotIn('D3',r['outcome'])
        self.assertEqual(r['review'],'Möjlig missad uppgång')
    def test_after_hours_and_weekend(self):
        ingest(self.data,self.state(60,'2026-12-11T17:00:00+00:00'),self.config)
        evaluate(self.data,self.market,self.now)
        o=self.data['records']['x']['outcome']
        self.assertEqual(o['detection_day']['date'],'2026-12-11')
        self.assertEqual(o['D0']['date'],'2026-12-14')
    def test_same_day_dedup_and_missing_prices(self):
        s=self.state();s['y']=dict(s['x'])
        ingest(self.data,s,self.config);evaluate(self.data,self.market,self.now)
        self.assertEqual(summarize(self.data,14,self.now)['missed'],1)
        self.assertEqual(summarize(self.data,14,self.now)['groups'],1)
        self.assertEqual(summarize(self.data,14,self.now)['scored'],0)
    def test_old_anchor_not_reassigned(self):
        ingest(self.data,self.state(55),self.config);evaluate(self.data,self.market,self.now)
        old=self.data['records']['x']['outcome']['D0'].copy()
        evaluate(self.data,{'daily_ohlcv':{'T.ST':[['2027-03-01',99,99,99,10]]}},datetime(2027,3,2,tzinfo=timezone.utc))
        self.assertEqual(self.data['records']['x']['outcome']['D0'],old)
    def test_no_alert_no_proxy(self):
        ingest(self.data,self.state(55),self.config);evaluate(self.data,self.market,self.now)
        self.assertNotIn('post_alert_proxy',self.data['records']['x']['outcome'])
    def test_unavailable_price_no_zero(self):
        ingest(self.data,self.state(),self.config);evaluate(self.data,{},self.now)
        self.assertNotIn('D0',self.data['records']['x']['outcome'])
        self.assertIsNone(self.data['records']['x']['review'])
if __name__=='__main__':unittest.main()
