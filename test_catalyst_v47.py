import json
import unittest
from pathlib import Path
from catalyst_v47 import apply_v47

class Test47(unittest.TestCase):
    def test_real_news(self):
        items=json.loads(Path('fixtures_catalyst_v47.json').read_text(encoding='utf-8'))
        apply_v47(items)
        expected={'Saniona':'Positiv','ChargePanel':'Positiv','Vivesto':'Positiv','Garo':'Positiv','Avensia':'Negativ','Enzymatica':'Negativ','Guldbrev':'Negativ','Elon':'Negativ'}
        for name,side in expected.items():
            matches=[i for i in items if i['company']==name and i.get('v47')]
            self.assertTrue(matches,name)
            self.assertTrue(all(i['direction']==side for i in matches),name)
        self.assertTrue(all(not i.get('v47') for i in items if i['company'] in ('MEKO','InCoax Networks')))
    def test_missing_and_no_price_leak(self):
        i=dict(title='Orphan drug designation',article_status='failed',news_score=None,change_pct=99)
        apply_v47([i])
        self.assertIsNone(i['news_score'])
