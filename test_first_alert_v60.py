from datetime import datetime,timedelta
from unittest.mock import patch
from forecast_v59 import forecast,TZ
from first_alert_v60 import attach,lines
from news_ai_pilot import deduplicate_news
from news_presentation import format_alert,decision_view
from learn_v59 import build_case,audit

pub=datetime(2026,12,17,8,0,tzinfo=TZ)
now=pub+timedelta(minutes=3)
item=dict(company='Example',ticker='EX',segment='Mid Cap',direction='Positiv',
          news_type='Order',news_score=65,published=pub.isoformat(),publication_precision='exact',
          title='Example får order',id='x',url='https://example.org/x')

def history():
    return [dict(company='Issuer'+str(i),segment='Mid Cap',phase='pre',score=65,
            published=(pub-timedelta(days=8)).isoformat(),available_at=(pub-timedelta(days=7)).isoformat(),
            direction='Positiv',kind='Order',checkpoints=[dict(elapsed=5,reaction=2,
            favorable=3,adverse=1,close=2)]) for i in range(6)]

def first(rows,x=item):
    f=forecast(x,now,[],{},[])
    with patch('first_alert_v60.read',return_value={}):
        attach(x,f,now,rows)
    return f

def test_freeze_and_both_first_messages():
    f=first(history())
    x=dict(item,forecast_v59=f)
    for pre in (True,False):
        msg=format_alert(x,pre_alert=pre)
        assert 'Historisk jämförelse 6.0' in msg[:450] and 'utan livekurs' in msg
        assert 'Entrépoäng' in msg and len(msg.encode('utf-16-le'))<=7800
    assert decision_view(x)['forecast_v59']==f
    assert f['first60']['wait']==5 and f['first60']['model']['early']==2

def test_exclude_unavailable_duplicate_and_wrong_direction():
    rows=history()[:4]
    for extra in [dict(history()[4],available_at=now.isoformat()),rows[0],
                  dict(history()[4],direction='Negativ'),dict(history()[4],phase='intraday')]:
        assert 'model' not in first(rows+[extra])['first60']

def test_risk_and_bear():
    assert 'model' not in first(history(),dict(item,risk_v49={'forecast_hold':True}))['first60']
    f=first([dict(row,direction='Negativ') for row in history()],dict(item,direction='Negativ'))
    assert 'bästa rörelse -3,0 %' in str(lines(f))

def test_two_languages_distinct_orders():
    a=dict(item,title='Example Wins Orders of 296 MSEK from existing European NATO customer')
    b=dict(item,id='b',url='https://example.org/b',title='Example får order om 296 MSEK från befintlig europeisk NATO-kund')
    assert len(deduplicate_news([a,b]))==1
    assert len(deduplicate_news([a,dict(b,title=b['title'].replace('296','300'))]))==2
    assert len(deduplicate_news([a,dict(b,published=now.isoformat())]))==2

def test_audit_uses_frozen_entry_and_valid_bars():
    row=dict(item,first_seen=now.isoformat(),first={},alert=dict(at=now.isoformat(),
             side='BULL',score=65,forecast_v59=first(history())))
    bars=[dict(t=pub.replace(hour=9)+timedelta(minutes=i*5),open=100,
               high=150 if i==0 else 104,low=99,close=102,volume=100) for i in range(102)]
    case=build_case(row,bars,pub.replace(hour=19))
    assert case['first60_review']['actual']==4
    assert audit([case])['first60']['historik']['reached']==1
