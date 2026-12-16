import unittest
from datetime import datetime,timezone
from knowledge_bank_v52 import daily_outcome,build
class KnowledgeTests(unittest.TestCase):
    def setUp(self):
        self.at=datetime(2026,12,10,12,tzinfo=timezone.utc)
        self.now=datetime(2026,12,16,12,tzinfo=timezone.utc)
        self.days=['2026-12-10','2026-12-11','2026-12-14','2026-12-15','2026-12-16']
        self.bars={d:[d,100,105,98,103,1000] for d in self.days}
        self.bars[self.days[0]]=[self.days[0],100,200,50,100,1000]
    def test_no_pre_entry_extrema(self):
        o=daily_outcome(self.bars,self.days,self.at,3,self.now)
        self.assertAlmostEqual(o['max_up_pct'],5)
        self.assertAlmostEqual(o['max_down_pct'],-2)
        self.assertEqual(o['entry_date'],'2026-12-11')
    def test_missing_session_and_unfinished(self):
        self.assertIsNone(daily_outcome(self.bars,self.days,self.at,5,self.now))
        del self.bars['2026-12-14']
        self.assertIsNone(daily_outcome(self.bars,self.days,self.at,3,self.now))
    def test_unverified_not_training(self):
        e=dict(id='a',company='A',published=self.at.isoformat(),publication_precision='exact')
        b=build({'records':{}},[e],{'^OMX':list(self.bars.values()),'A.ST':list(self.bars.values())},[],{'companies':[dict(name='A',ticker='A',segment_verified=True)]},self.now)
        self.assertEqual(b['coverage']['outcomes']['3d'],1)
        self.assertEqual(b['coverage']['training_candidates']['3d'],0)
if __name__=='__main__':unittest.main()
