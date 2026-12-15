from datetime import datetime, timedelta, timezone
import pandas as pd
from trend_radar import rows_until,events_asof,metrics,ranking,outcome,intraday,update_journal,VERSION

NOW=datetime(2026,12,15,12,tzinfo=timezone.utc)

def bar_rows():
    return [[(NOW.date()-timedelta(days=70-i)).isoformat(),10+i*.1+.2,10+i*.1-.2,10+i*.1,100000 if i<64 else 400000] for i in range(65)]

def event(i, direction="Positiv", **kwargs):
    e=dict(id=str(i),company="Test",published="2026-12-10T09:00:00+00:00",
        first_seen="2026-12-10T09:02:00+00:00",kind="Order",direction=direction,
        features={"recurring":True},title="Order")
    e.update(kwargs)
    return e

def test_same_minute_translations_and_availability():
    cache={"events":[event(1),event(2),event(3,first_seen="2026-12-16T00:00:00+00:00",published="2026-12-12T09:00:00+00:00")]}
    assert len(events_asof(cache,{},NOW)["Test"])==1

def test_negative_wins_conflict():
    assert events_asof({"events":[event(1),event(2,"Negativ")]},{},NOW)["Test"][0]["direction"]=="Negativ"

def test_no_current_day_before_close():
    rows=bar_rows()+[["2026-12-15",99,90,95,100000]]
    assert rows_until(rows,NOW)[-1][0]<"2026-12-15"
    assert rows_until(rows,NOW.replace(hour=17))[-1][0]=="2026-12-15"

def test_metrics_and_missing():
    m=metrics(bar_rows())
    assert m["ema9"]>m["ema21"] and m["relative_volume"]==4
    assert m["rsi"]==100 and m["overheated"]
    assert metrics(bar_rows()[:50]) is None

def test_ranking_caps_and_risk():
    cfg={"companies":[{"name":"Test","ticker":"TEST","segment_verified":True}]}
    cache={"daily_ohlcv":{"TEST.ST":bar_rows()},"events":[event(1),event(2,"Negativ",published="2026-12-11T09:00:00+00:00")]}
    r=ranking(cfg,cache,{},NOW)[0]
    assert 0<=r["score"]<=100
    assert r["stage"]=="Försvagad / risk" and not r["confirmed"]
    assert r["relative5"] is None

def test_outcome_enters_next_session_and_waits_for_horizon():
    rows=[["2026-12-10",12,8,10,100],["2026-12-11",22,19,20,100],["2026-12-14",23,18,22,100]]
    o=outcome(rows,"2026-12-10")
    assert o["1"]=={"return_pct":10.0,"max_up_pct":15.0,"max_down_pct":-10.0}
    assert "3" not in o

def test_intraday_delayed_bar_cutoff():
    f=pd.DataFrame({"Close":[10.,11.,12.],"Volume":[100,100,100]},
        index=pd.date_range("2026-12-15T11:15:00Z",periods=3,freq="15min"))
    assert intraday("TEST.ST",NOW,lambda _:f)["close"]==11.

def test_empty_journal_valid():
    cache=update_journal({}, {}, {"companies":[]}, {}, NOW)
    assert cache["trend_journal"]==[]
    assert cache["trend_scan"]["version"]==VERSION

import unittest

class TestTrendRadar(unittest.TestCase):
    def test_same_minute_translations_and_availability(self):
        test_same_minute_translations_and_availability()

    def test_negative_wins_conflict(self):
        test_negative_wins_conflict()

    def test_no_current_day_before_close(self):
        test_no_current_day_before_close()

    def test_metrics_and_missing(self):
        test_metrics_and_missing()

    def test_ranking_caps_and_risk(self):
        test_ranking_caps_and_risk()

    def test_outcome_enters_next_session_and_waits_for_horizon(self):
        test_outcome_enters_next_session_and_waits_for_horizon()

    def test_intraday_delayed_bar_cutoff(self):
        test_intraday_delayed_bar_cutoff()

    def test_empty_journal_valid(self):
        test_empty_journal_valid()
