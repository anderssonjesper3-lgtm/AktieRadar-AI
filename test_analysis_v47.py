import unittest,json
from pathlib import Path
from copy import deepcopy
from analysis_v47 import assess_v47
from news_ai_pilot import same_news_event
from news_monitor import concrete_trigger

FIXTURES=json.loads(Path(__file__).with_name('fixtures_v47.json').read_text())
class Test47(unittest.TestCase):
    def cases(self,name):
        return [deepcopy(i) for i in FIXTURES if i['company']==name]
    def test_real_cases(self):
        for name,side,minimum in [('Saniona','Positiv',60),('ChargePanel','Positiv',65),
                ('Vivesto','Positiv',55),('Garo','Positiv',60),('Avensia','Negativ',58),
                ('Enzymatica','Negativ',75),('Guldbrev','Negativ',75),('Elon','Negativ',50),
                ('InCoax Networks','Neutral',20),('Studentbostäder i Norden','Positiv',40),
                ('MEKO','Neutral',20),('FlexQube','Positiv',50)]:
            self.assertTrue(self.cases(name),name)
            for i in self.cases(name):
                with self.subTest(name=name,title=i['title']):
                    out=assess_v47(i)
                    self.assertEqual(out['direction'],side)
                    self.assertGreaterEqual(out['news_score'],minimum)
                    if name in ('InCoax Networks','Studentbostäder i Norden','MEKO'):
                        self.assertLess(out['news_score'],50)
                    if name=='Saniona': self.assertIn('särläkemedel',out['news_type'])
    def test_no_fake_score(self):
        i=dict(title='Bolaget presenterar framtiden',article_text='Bolaget presenterar framtiden. '+('Vi har en vision och arbetar med utveckling. '*5),article_status='ok',decision_basis='Hämtad artikeltext',news_score=None,news_type='Ej klassificerad')
        self.assertIsNone(assess_v47(i)['news_score'])
        self.assertIn('review_v47',i)
    def test_missing_body(self):
        i=self.cases('Saniona')[0]; i.update(article_status='failed',news_score=None)
        self.assertIsNone(assess_v47(i)['news_score'])
    def test_application_not_grant(self):
        i=self.cases('Saniona')[0];i.update(title='Saniona ansöker om särläkemedelsstatus',article_text='Saniona ansöker om särläkemedelsstatus. Bolaget har ansökt och hoppas på ett beslut. Inget beslut är ännu fattat.')
        self.assertLess(assess_v47(i)['news_score'],50)
    def test_dedup(self):
        for name in ('Saniona','Enzymatica','Garo','Vivesto'):
            a,b=self.cases(name)[:2]
            self.assertTrue(same_news_event(a,b),name)
            b['published']='2026-12-15T16:59:00+00:00'
            self.assertFalse(same_news_event(a,b),name)
    def test_concrete(self):
        for name in ('Saniona','Enzymatica','ChargePanel'):
            i=assess_v47(self.cases(name)[0])
            self.assertTrue(concrete_trigger(i))
        self.assertFalse(concrete_trigger(assess_v47(self.cases('Vivesto')[0])))
    def test_month_comparison(self):
        i=assess_v47(self.cases('ChargePanel')[0])
        self.assertTrue(any('100.3' in f for f in i['decision_facts']))
        self.assertFalse(any('19.1' in f for f in i['decision_facts']))
if __name__=='__main__': unittest.main()
