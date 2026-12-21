import unittest
from datetime import datetime, timezone, timedelta
from legacy.radar_v46 import build_rows, exit_status, matches_filter
from sector_v46 import property_adjustment

class Test46(unittest.TestCase):
    def item(self):
        return dict(company='Stendörren Fastigheter',title='Förvärvar industrifastighet i Länna',
                    article_status='ok',article_text='Underliggande fastighetsvärde om 130 miljoner kronor. Driftnetto 8,6 miljoner kronor.',
                    direction='Positiv',news_score=80,analysis_signal='VAKTA',
                    company_profile=dict(marketCap=5686000000,currency='SEK',industry='Real Estate'))
    def test_routine(self):
        i=property_adjustment(self.item())
        self.assertEqual(i['news_score'],49)
        self.assertEqual(i['analysis_signal'],'AVVAKTA')
        self.assertEqual(i['sector_v46']['purchase_sek'],130000000)
    def test_exceptions(self):
        for changed in [dict(direction='Negativ'),dict(title='Förvärvar datacenterfastighet'),
                        dict(company_profile=dict(marketCap=1000000000,currency='SEK')),
                        dict(article_text='Driftnetto 8,6 miljoner kronor.'),dict(article_status='failed')]:
            i=self.item();i.update(changed)
            self.assertEqual(property_adjustment(i)['news_score'],80)
    def test_join(self):
        now=datetime(2026,12,15,12,tzinfo=timezone.utc)
        config=dict(companies=[dict(name='A',ticker='A B'),dict(name='B',ticker='B')])
        news=[dict(company='A',news_score=80,analysis_signal='VAKTA',published=now.isoformat())]
        trend=[dict(company='A',ticker='A-B.ST',score=82,confirmed=True)]
        exits=dict(generated_at=now.isoformat(),entries={'A-B.ST':dict(company='A',ticker='A-B.ST',
            assessment=dict(status='EXIT – OMPRÖVA',quote=dict(bar_end=(now-timedelta(minutes=20)).isoformat())))})
        rows=build_rows(config,news,trend,exits,{'B.ST'},now)
        self.assertEqual(len(rows),2)
        self.assertTrue(rows[0]['held'])
        self.assertEqual(rows[1]['status'],'Exitvarning')
        self.assertEqual(rows[1]['trend']['score'],82)
        self.assertTrue(matches_filter(rows[1],'Intradag'))
        self.assertFalse(exit_status(rows[1]['exit'],exits['generated_at'],now+timedelta(hours=1))[1])

if __name__=='__main__': unittest.main()
