import json
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
from test_radar_v64 import day_cases, now, order, decision_view
from archive_v67 import MIN, checkpoint, create, collect, end, measure, due
from archive_ui_v67 import comparison, errors, chart, table
from day_v66 import initial
from persist_news_state import merge_file

class ArchiveTests(unittest.TestCase):
    def setUp(self):
        item=order(zone63={'ref':100,'ticker':'TEST.ST'})
        cases=[dict(c,total=dict(close=1,adverse=2,favorable=3)) for c in day_cases()]
        item['day66']=initial(item,now,(cases,{}))
        snap=dict(view=decision_view(item),sent_at=now.isoformat(),text='Telegram')
        self.row=dict(item=item,entry={},sends=[(now,snap)],first_sent=now)
        self.card=create(self.row)
        self.bars=[dict(t=now+i*MIN,high=110 if i==1 else 104,low=96,close=103,volume=1)
                   for i in (0,1,120,449,450)]

    def test_freeze_and_book(self):
        row=self.row
        state={'x':dict(item=row['item'],pre_alert_snapshot=row['sends'][0][1])}
        with TemporaryDirectory() as d:
            collect(state,now,Path(d),lambda _:[])
            book=next(Path(d).glob('*.json'))
            saved=json.loads(book.read_text())[self.card['id']]
            self.assertEqual(saved['first']['path'][-1][0],end(now).isoformat())
            row['sends'][0][1]['view']['day66']=None
            collect(state,end(now)+30*MIN,Path(d),lambda _:self.bars)
            final=json.loads(book.read_text())[self.card['id']]
            self.assertEqual(final['first'],saved['first'])
            self.assertTrue(final['complete'])
            self.assertNotIn('mid',final)

    def test_same_reference_and_cutoff(self):
        c=self.card
        t=checkpoint(c)
        self.assertEqual(t,now+120*MIN)
        def model(row,current,history,fetch):
            self.assertTrue(all(b['t']<t for b in fetch('TEST.ST')))
            return dict(at=t,base=99,price=102,close=[0,1,2],peak=2,down=-2,n=12,
                        path=[(end(t),[0,1,2])])
        with patch('day_ui_v65.calculate',model):
            measure(c,self.row,t,self.bars)
        self.assertFalse(due(c,t+MIN))
        measure(c,self.row,end(t)+30*MIN,self.bars)
        first,mid,y=comparison(c)
        self.assertEqual(y,[103,110,96])
        self.assertEqual(first,[101,103,98])
        self.assertEqual(mid,[103.02,110,96])
        self.assertAlmostEqual(errors(c)[1],.02)
        self.assertIn('Toppfel',table(c))
        self.assertEqual(len(chart(c).data),3)
        self.assertEqual(c['ref'],100)

    def test_replay_never_scored(self):
        c=self.card
        c['replay']=c['first']
        c['first']=None
        measure(c,self.row,end(now)+30*MIN,self.bars)
        self.assertEqual(errors(c),(None,None))

    def test_sparse_session(self):
        c=self.card
        measure(c,self.row,end(now)+30*MIN,self.bars[:3])
        self.assertFalse(c['complete'])
        self.assertIsNone(comparison(c)[2])
        self.assertEqual(checkpoint(dict(c,start=(end(now)-90*MIN).isoformat())),end(now)-45*MIN)
        self.assertIsNone(checkpoint(dict(c,start=(end(now)-50*MIN).isoformat())))

    def test_merge_preserves_both(self):
        local={'k':dict(series=[[1]],alerts=[],complete=True)}
        remote={'k':dict(mid={'price':10},alerts=[{}])}
        c=merge_file('signal_cards_2026-12.json',{},local,remote)['k']
        self.assertEqual(c['mid'],{'price':10})
        self.assertTrue(c['complete'])
