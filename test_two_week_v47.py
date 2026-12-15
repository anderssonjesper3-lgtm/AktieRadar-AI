import unittest,json
from pathlib import Path
from analysis_v47 import assess_v47

class TwoWeekCases(unittest.TestCase):
    def test_real_cases_without_outcomes(self):
        cases=json.loads(Path(__file__).with_name('fixtures_two_week_v47.json').read_text())
        expected={'Integrum':('Rapport – flera finansiella förbättringar',70),'Rusta':('Rapport – flera finansiella förbättringar',70),'Calviks':('Nya finansiella mål',50),'Realfiction':('Teknisk milstolpe',50),'Stendörren Fastigheter':('Fastighetsförvärv',40),'Elicera Therapeutics':('Klinisk milstolpe – första patient',50)}
        for i in cases:
            with self.subTest(company=i['company'],title=i['title']):
                kind,minimum=expected[i['company']]
                # Legacy archive lacks the decision-basis field; the live full-text pipeline sets it.
                if i.get('decision_basis') is None and i.get('article_status')=='ok' and i.get('article_text'):
                    i['decision_basis']='Hämtad artikeltext'
                o=assess_v47(i)
                self.assertEqual(o['news_type'],kind)
                self.assertGreaterEqual(o['news_score'],minimum)
                if i['company']=='Stendörren Fastigheter':self.assertLess(o['news_score'],70)
if __name__=='__main__':unittest.main()
