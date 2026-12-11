import unittest
from unittest.mock import patch
from datetime import datetime, timezone
from market_context import evaluate_context, fx_snapshot
from analysis_v4 import ratio
from news_ai_pilot import deduplicate_news, same_news_event
from news_followup import advance

class MarketContextTests(unittest.TestCase):
    def item(self,sv=True):
        title='Acconeer får order värd 3,5 miljoner SEK för leverans till fordonsindustrin' if sv else 'Acconeer receives order worth USD 340,000 for delivery to the automotive industry'
        text='Ordern avser A121 från en japansk distributör. Leverans första halvåret 2027.' if sv else 'Order relates to A121 from a Japanese distributor. Delivery first half of 2027.'
        return dict(company='Acconeer',title=title,id='sv' if sv else 'en',url='https://mfn.se/a/acconeer/'+('sv' if sv else 'en'),published='2026-12-11T09:45:00+00:00',publication_precision='exact',article_text=title+' '+text,article_status='ok',news_score=71 if sv else 59,direction='Positiv',news_type='Order')

    def test_acconeer_currency_and_duplicate(self):
        cache={'fx':{'USD':[['2026-12-10',10.29],['2026-12-11',99]]}}
        rates=fx_snapshot(self.item()['published'],cache)
        self.assertAlmostEqual(ratio(dict(amount=340000,currency='USD'),dict(totalRevenue=80415000,financialCurrency='SEK',_fx_rates=rates),'totalRevenue','financialCurrency'),4.35)
        with patch('market_context.load_cache',return_value=cache):
            merged=deduplicate_news([self.item(False),self.item()])
            self.assertEqual(len(merged),1)
            self.assertEqual(merged[0]['news_score'],71)
            self.assertEqual(merged[0]['variant_count'],2)
            unrelated=dict(self.item(False),title='Acconeer receives order worth USD 800,000 for delivery to the automotive industry')
            self.assertFalse(same_news_event(self.item(),unrelated))
            different=dict(self.item(False),published='2026-12-11T09:46:00+00:00')
            self.assertFalse(same_news_event(self.item(),different))

    def test_no_fx_fulltext_and_late_duplicate(self):
        with patch('market_context.load_cache',return_value={}):
            self.assertTrue(same_news_event(self.item(),self.item(False)))
            self.assertFalse(same_news_event(self.item(),dict(self.item(False),article_text='')))
            a=self.item()
            old={'item':a,'first_seen':'2026-12-11T09:47:00+00:00','directional_alert_sent':'2026-12-11T09:47:01+00:00','observations':{}}
            state=advance({'sv':old},[self.item(False)],{'companies':[]},datetime(2026,12,11,10,tzinfo=timezone.utc),collect=False)
            self.assertEqual(list(state),['sv'])
            self.assertEqual(state['sv']['item']['news_score'],71)
            self.assertEqual(state['sv']['directional_alert_sent'],old['directional_alert_sent'])

    def test_point_in_time_context(self):
        i=self.item()
        prices=[[f'2026-12-{n:02d}',float(10+n)] for n in range(1,11)]+[['2026-12-11',999]]
        past=dict(company='Acconeer',kind='Order',direction='Positiv',terms=['fordon'],title='Earlier order',published='2026-12-01T10:00:00+00:00',first_seen='2026-12-01T10:01:00+00:00')
        future=dict(past,published='2026-12-12T10:00:00+00:00')
        delayed=dict(past,first_seen='2026-12-12T10:00:00+00:00')
        c=evaluate_context(i,'ACCON.ST',[past,future,delayed],{'prices':{'ACCON.ST':prices}})
        self.assertEqual(c['price_asof'],'2026-12-10')
        self.assertEqual(c['returns']['1'],5.26)
        self.assertEqual(c['prior_count_90d'],1)
        self.assertEqual(c['adjustment'],-8)
        self.assertEqual(i['news_score'],71)
        self.assertEqual(c['candidate_score'],63)

    def test_missing_data_neutral(self):
        c=evaluate_context(self.item(),'ACCON.ST',[],{})
        self.assertIsNone(c['adjustment'])
        self.assertEqual(c['returns'],{})
        self.assertIsNone(ratio(dict(amount=1,currency='USD'),dict(totalRevenue=100,financialCurrency='SEK'),'totalRevenue','financialCurrency'))
