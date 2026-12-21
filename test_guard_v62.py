import unittest
from analysis_v4 import assess_v42
from guard_v62 import blocked, limited, trade_risk
from risk_v49 import assess_risk


def assess(title, lead):
    text = title + ' ' + lead
    item = dict(title=title, article_text=text)
    item.update(assess_v42(item, dict(status='ok', text=text), {}, {}))
    return item


class GuardTests(unittest.TestCase):
    def test_credit(self):
        item = assess('Norion Bank ingår avtal om kreditfacilitet på 3,5 miljarder kronor med J.P. Morgan',
                      'Avtalet löper i fem år och ger banken ytterligare en finansieringskälla.')
        self.assertEqual(item['news_type'], 'Skuldfinansiering')
        self.assertEqual(item['news_score'], 40)
        self.assertEqual(item['analysis_signal'], 'AVVAKTA')
        self.assertFalse(item['decision_metrics'])
        self.assertEqual(assess_risk(item, [])['level'], 'Förhöjd')
        self.assertTrue(blocked(dict(item, direction='Positiv', news_type='Order')))

    def test_credit_headlines(self):
        for title in ['A signs a revolving credit facility', 'B tecknar nytt låneavtal',
                      'C secures a loan agreement', 'D säkrar ny finansiering']:
            self.assertTrue(blocked(dict(title=title)), title)

    def test_generic_deal(self):
        item = assess('A ingår avtal med B', 'Bolaget har tecknat en kreditfacilitet med banken för rörelsekapital.')
        self.assertTrue(blocked(item))
        self.assertNotEqual(item['news_type'], 'Order')

    def test_order(self):
        item = assess('A erhåller order på 30 MSEK', 'Ordervärdet är 30 MSEK. Leverans under året. Kunden har tecknat en kreditfacilitet.')
        self.assertFalse(blocked(item))
        self.assertEqual(item['news_type'], 'Order')

    def test_bear(self):
        item = assess('A vinstvarnar efter förlorad kreditfacilitet och drar tillbaka prognos',
                      'Bolaget kommer inte att nå sin tidigare helårsprognos.')
        self.assertEqual(item['direction'], 'Negativ')
        self.assertFalse(blocked(item))

    def test_priority(self):
        item = dict(direction='Positiv', news_score=77, radar62=dict(burst=46),
                    reaction_v57=dict(total=dict(potential=1.316)))
        self.assertTrue(limited(item))
        self.assertIn('Hög nyhetspoäng', trade_risk(item))
        for change in [dict(direction='Negativ'), dict(radar62={}), dict(radar62=dict(burst=75)),
                       dict(reaction_v57={}), dict(reaction_v57=dict(total=dict(potential=2)))]:
            self.assertFalse(limited(dict(item, **change)))
