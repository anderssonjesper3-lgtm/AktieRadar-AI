import unittest
from datetime import datetime, timezone
from context_v43 import features, analyze, reaction_profile, daily_risk
from news_ai_pilot import same_news_event
from news_followup import trading_anchor

PUB=datetime(2026,12,11,12,tzinfo=timezone.utc)
def event(title,id='x'):
    return dict(id=id,company='W5 Solutions',title=title,published=PUB.isoformat(),publication_precision='exact',url='https://mfn.se/a/w5/'+id)

class Context43Tests(unittest.TestCase):
    def test_followon_expansion(self):
        i={'title':'PowerCell signs follow-on contract','article_text':'Two additional vessels. Broader fleet deployment.','decision_metrics':{'amount':73000000,'currency':'SEK'},'direction':'Positiv'}
        old=dict(title='Earlier order',published='2026-11-01T10:00:00+00:00',kind='Order',amount=50000000,currency='SEK')
        c=analyze(i,[],[old],'PCELL.ST',{},PUB)
        self.assertEqual(c['acceleration']['change_pct'],46.0)
        self.assertEqual(c['novelty'],'Tecken på affärsacceleration')
        self.assertTrue(c['features']['recurring'])
    def test_smaller_and_record_order(self):
        i={'title':'Acconeer får order','article_text':'Ordern kommer veckor efter tidigare order.','decision_metrics':{'amount':340000,'currency':'USD'},'direction':'Positiv'}
        old=dict(title='Earlier order',published='2026-11-06T10:00:00+00:00',kind='Order',amount=520000,currency='USD')
        c=analyze(i,[],[old],'ACCON.ST',{'fx':{'USD':[['2026-12-10',10.3]]}},PUB)
        self.assertEqual(c['acceleration']['change_pct'],-34.6)
        self.assertEqual(c['novelty'],'Mindre än föregående jämförbara order')
        self.assertTrue(features({'article_text':'Det här är den största enskilda ordern i W5 Solutions historia'})['record_order'])
    def test_reaction_excludes_future_and_zero_volume(self):
        def row(day):
            return dict(direction='Positiv',observations=[dict(bar_end=f'2026-12-{day}T10:{minute}:00+00:00',checked_at=f'2026-12-{day}T11:00:00+00:00',change_pct=value,relative_volume=vol,baseline_type='publication') for minute,value,vol in [('00',10,1),('15',5,1),('30',3,1),('45',80,0)]])
        r=reaction_profile([row('07'),row('08'),row('09'),row('12')],PUB,'Positiv')
        self.assertEqual(r['n'],3)
        self.assertEqual(r['median_retention_pct'],30)
        self.assertEqual(r['label'],'Ofta avtagande')
    def test_daily_risk_no_current_day(self):
        rows=[[f'2026-12-{n:02d}',11,9,10,100] for n in range(1,21)]
        r=daily_risk(rows,datetime(2026,12,20,12,tzinfo=timezone.utc))
        self.assertEqual(r['asof'],'2026-12-19')
        self.assertEqual(r['atr14_pct'],20)
        self.assertEqual(r['median_turnover_sek'],1000)
    def test_w5_duplicate_not_other_order(self):
        a=event('W5 Solutions erhåller betydande order på cirka 200 MSEK från europeisk försvarskund avseende nytt shelterkoncept','sv')
        b=event('W5 Solutions Receives Significant Order of Approximately SEK 200 m from European Defence Customer for New Shelter Concept','en')
        self.assertTrue(same_news_event(a,b))
        self.assertFalse(same_news_event(a,dict(b,title=b['title'].replace('200','210'))))
        self.assertFalse(same_news_event(a,dict(b,title=b['title'].replace('European','Asian'))))
    def test_after_hours_anchor(self):
        self.assertEqual(trading_anchor(datetime(2026,12,11,18,tzinfo=timezone.utc)),datetime(2026,12,14,8,tzinfo=timezone.utc))
        self.assertEqual(trading_anchor(datetime(2026,12,10,18,tzinfo=timezone.utc)),datetime(2026,12,11,8,tzinfo=timezone.utc))
