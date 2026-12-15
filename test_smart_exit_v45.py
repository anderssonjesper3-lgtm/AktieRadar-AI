from datetime import datetime,timedelta,timezone
import unittest
import pandas as pd
from smart_exit_v45 import candidates,clean_bars,quote_metrics,assessment,negative_news,run

NOW=datetime(2026,12,15,12,tzinfo=timezone.utc)
ENTRY=dict(company="Test",ticker="TEST.ST",started="2026-12-14T09:00:00+00:00",news_score=80)
TREND=dict(score=80,relative5=4,relative20=8,metrics=dict(date="2026-12-14",atr=2.,close=100.,ema9=98.,ema21=95.,turnover=1000000,overheated=False))
QUOTE=dict(close=103.,age_minutes=20.,bar_end="2026-12-15T11:40:00+00:00",ema9=102.,ema21=101.,support=99.,resistance=102.,volume_ratio=2.,change=1.,post_peak=103.,first_post_close=100.)
CFG={"companies":[{"name":"Test","ticker":"TEST","segment_verified":True}]}

def state_entry(sent,side="BULL",score=70):
    return dict(item={"company":"Test","title":"Test"},alert_snapshot={"sent_at":sent,"view":{"side":side,"score":score}})

class TestSmartExit(unittest.TestCase):
    def test_only_confirmed_bull_and_deduplicate(self):
        state={"a":state_entry("2026-12-14T09:00:00+00:00"),"b":state_entry("2026-12-15T09:00:00+00:00"),
            "c":state_entry("2026-12-15T10:00:00+00:00","BEAR"),"d":{"item":{"company":"Test","news_score":100}}}
        x=candidates(CFG,state,{},NOW)
        self.assertEqual(len(x),1)
        self.assertEqual(x["TEST.ST"]["started"],"2026-12-14T09:00:00+00:00")
        self.assertEqual(x["TEST.ST"]["latest_signal"],"2026-12-15T09:00:00+00:00")
        self.assertEqual(candidates(CFG,{"c":state["c"],"d":state["d"]},{},NOW),{})
    def test_delayed_bars(self):
        idx=pd.date_range("2026-12-15T05:00:00Z",periods=29,freq="15min")
        f=pd.DataFrame({"Close":100.,"High":101.,"Low":99.,"Volume":1000},index=idx)
        q=quote_metrics(f,NOW-timedelta(days=1),NOW)
        self.assertEqual(q["age_minutes"],15.)
        self.assertEqual(len(clean_bars(f,NOW)),27)
    def test_stale_data_has_no_hold_or_exit(self):
        a=assessment(ENTRY,TREND,dict(QUOTE,age_minutes=46),False,NOW,"2026-12-14")
        self.assertEqual(a["status"],"DATA SAKNAS / FÖRDRÖJD")
        self.assertNotIn("score",a)
    def test_stale_daily(self):
        self.assertNotIn("score",assessment(ENTRY,TREND,QUOTE,False,NOW,"2026-12-15"))
    def test_no_fixed_profit_target(self):
        a=assessment(ENTRY,TREND,QUOTE,False,NOW,"2026-12-14")
        self.assertEqual(a["status"],"BEHÅLL")
        self.assertEqual(a["reference_change_pct"],3.)
        self.assertLessEqual(a["score"],100)
    def test_never_lower_stop(self):
        a=assessment(dict(ENTRY,reference_stop=102.5,observed_peak=105.),TREND,QUOTE,False,NOW,"2026-12-14")
        self.assertGreaterEqual(a["reference_stop"],102.5)
        b=assessment(dict(ENTRY,reference_stop=104.,observed_peak=105.),TREND,QUOTE,False,NOW,"2026-12-14")
        self.assertEqual(b["status"],"EXIT – OMPRÖVA")
    def test_negative_news_overrides(self):
        a=assessment(ENTRY,TREND,QUOTE,True,NOW,"2026-12-14")
        self.assertEqual(a["status"],"EXIT – OMPRÖVA")
    def test_simultaneous_negative_and_future_excluded(self):
        e={"item":{"company":"Test","direction":"Negativ","published":"2026-12-14T08:55:00+00:00"},"first_seen":"2026-12-14T09:01:00+00:00"}
        self.assertTrue(negative_news(ENTRY,{"a":e},NOW))
        self.assertFalse(negative_news(ENTRY,{"a":dict(e,first_seen="2026-12-16T00:00:00+00:00")},NOW))
    def test_empty_run(self):
        self.assertEqual(run(CFG,{}, {},{},NOW,lambda _: {})["tracked"],0)
