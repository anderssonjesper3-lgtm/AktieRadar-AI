import unittest
from datetime import datetime,timezone
from segment_v58 import policy,reference,augment_config,rows,adjust_largecap,visible_alert
from report_v58 import assess,apply
from news_scanner import load_config, classify_news
class TestSegment58(unittest.TestCase):
    def item(self,**kwargs):
        return dict({'title':'Q3 delårsrapport','article_status':'ok','article_text':'Net sales amounted to SEK 120 million (100). Operating profit amounted to SEK 30 million (20).','news_type':'Rapport','decision_basis':'Hämtad artikeltext','segment':'Large Cap','segment_verified':True,'direction':'Positiv','confidence':'Medel','news_score':75,'published':'2026-12-17T07:00:00+01:00','publication_precision':'exact','risk_v49':{'level':'Låg identifierad'}},**kwargs)
    def test_universe(self):
        c=load_config(); large=[x for x in c['companies'] if x['segment']=='Large Cap']
        self.assertEqual(len(large),139);self.assertEqual(sum(bool(x.get('omxs30')) for x in large),30)
        self.assertEqual(len(c['companies']),len({x['name'] for x in c['companies']}))
        abb=next(x for x in large if x['name']=='ABB')
        now=datetime(2026,12,17,8,tzinfo=timezone.utc)
        hit=classify_news({'issuer':'ABB','title':'ABB Q3 report','date':now,'link':'https://mfn.se/a/abb/test','publication_precision':'exact'},abb,now)
        self.assertTrue(hit['omxs30']);self.assertEqual(hit['segment'],'Large Cap')
    def test_growth_not_consensus(self):
        r=assess(self.item());self.assertEqual(r['score'],67);self.assertIn('saknas',r['expectation'])
    def test_guidance(self):
        x=self.item();x['article_text']+=' The company raises its guidance.'
        apply(x);self.assertEqual(x['direction'],'Positiv');self.assertEqual(x['news_score'],77)
    def test_guidance_negative(self):
        x=self.item();x['article_text']+=' The company lowers its guidance.'
        apply(x);self.assertEqual(x['direction'],'Negativ')
    def test_mixed(self):
        x=self.item(article_text='Net sales amounted to SEK 120 million (100). Operating profit amounted to SEK 10 million (20). The company raises its guidance.')
        self.assertEqual(assess(x)['direction'],'Blandad')
    def test_small_selection(self):
        x=self.item(segment='Small Cap',news_score=80)
        self.assertFalse(policy(x)['allowed'])
        total=dict(scope='Samma segment',effective_n=8,same_segment_n=8,profile='Gradvis reaktion',sustained_rate=.6,expected_close=2,potential=4,adverse=-.8)
        x['reaction_v57']={'total':total};self.assertTrue(policy(x)['allowed'])
        total['profile']='Snabb reaktion';self.assertFalse(policy(x)['allowed'])
        total['profile']='Gradvis reaktion';x['segment']='First North';x['news_score']=79;self.assertFalse(policy(x)['allowed'])
        x['news_score']=82;self.assertTrue(policy(x)['allowed']);x['risk_v49']['forecast_hold']=True;self.assertFalse(policy(x)['allowed'])
    def test_reference_no_lookahead(self):
        r=reference(self.item());self.assertGreater(r['n'],8);self.assertIn('10',r['windows'])
        self.assertLess(reference(self.item(published='2026-10-01T07:00:00+01:00')).get('n',0),8)
    def test_order(self):
        x=self.item(news_type='Order',title='Order',news_score=85,decision_metrics={'revenue_pct':.1})
        adjust_largecap(x);self.assertEqual(x['news_score'],64);self.assertFalse(policy(x)['allowed'])
    def test_midcap_unchanged(self):
        self.assertTrue(policy(self.item(segment='Mid Cap',news_score=55))['allowed'])
    def test_largecap_threshold(self):
        for seg in ('Large Cap','OMXS30','Mid Cap'):
            self.assertTrue(policy(self.item(segment=seg,news_score=50))['allowed'])
            self.assertFalse(policy(self.item(segment=seg,news_score=49))['allowed'])
    def test_confirmed_only(self):
        self.assertFalse(visible_alert({}))
        self.assertFalse(visible_alert({'item':self.item(news_score=95)}))
        self.assertTrue(visible_alert({'directional_alert_sent':'2026-12-17T08:01:00+01:00'}))
        self.assertTrue(visible_alert({'pre_alert_sent':'2026-12-17T08:01:00+01:00'}))
    def test_same_score_yellow_rules(self):
        from news_monitor import yellow_candidate
        now=datetime(2026,12,17,6,5,tzinfo=timezone.utc)
        entry={'first_seen':now.isoformat()}
        for seg in ('Large Cap','OMXS30','Mid Cap'):
            x=self.item(segment=seg,news_score=60)
            self.assertTrue(yellow_candidate(x,entry,now,set()))
            x['news_score']=55
            self.assertFalse(yellow_candidate(x,entry,now,set()))
            x['classifier_v47']={'concrete':True}
            self.assertTrue(yellow_candidate(x,entry,now,set()))
if __name__=='__main__':unittest.main()
