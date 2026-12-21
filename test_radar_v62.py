import unittest
from datetime import datetime,timedelta,timezone
from news_monitor import concrete_trigger
from legacy.watch62 import extra_watch
from news_ai_pilot import deduplicate_news
from catalyst_v62 import enrich,evaluate
from news_presentation import format_alert,decision_view
from segment_v58 import policy
from forecast_v59 import TZ
from review_v62 import review
from evaluation_journal import snapshot

now=datetime(2026,12,17,8,2,tzinfo=TZ)

def example(**kw):
    item=dict(company='Example',id='x',url='https://mfn.se/a/example/order',
        published=(now-timedelta(minutes=2)).isoformat(),publication_precision='exact',
        article_status='ok',confidence='Medel',segment_verified=True,segment='First North',
        direction='Positiv',news_score=57,news_type='Order',analysis_signal='AVVAKTA',
        title='Example erhåller uppföljningsorder värd 770 000 euro',
        article_text='Bolaget har erhållit en uppföljningsorder från en återkommande kund som ökar sina inköp.',
        risk_v49=dict(level='Förhöjd',forecast_hold=False))
    item.update(kw)
    enrich(item)
    item['segment_policy_v58']=policy(item)
    item['radar62']=evaluate(item,now,concrete_trigger(item),[])
    return item

class Radar62(unittest.TestCase):
    def test_followup(self):
        item=example()
        self.assertEqual(item['decision_metrics']['amount'],770000)
        self.assertFalse(item['segment_policy_v58']['allowed'])
        entry={'first_seen':now.isoformat()}
        self.assertTrue(extra_watch(item,entry,now,set()))
        self.assertFalse(extra_watch(item,dict(entry,pre_alert_sent=now.isoformat()),now,set()))
        self.assertFalse(extra_watch(item,entry,now+timedelta(minutes=46),set()))
        msg=format_alert(dict(item,watch62=True),pre_alert=True)
        self.assertIn('EXPLOSIV NYHET',msg[:100])
        self.assertIn('770 000 EUR',msg)
        self.assertEqual(decision_view(item)['radar62'],item['radar62'])

    def test_protections(self):
        for args in [dict(article_status='failed'),dict(url='https://fake-mfn.se/a'),
                dict(direction='Negativ'),dict(publication_precision='day'),dict(news_score=49),
                dict(segment_verified=False),dict(confidence='Låg'),dict(risk_v49={'level':'Hög'}),
                dict(article_text='Har erhållit order från befintlig kund utan garanterad volym'),
                dict(title='Example får uppföljningsorder'),dict(risk_v49={})]:
            self.assertFalse(example(**args)['radar62']['live'],args)

    def test_clinical(self):
        opts=dict(news_score=None,news_type='Ej klassificerad',direction='Oklar',confidence='Låg',
                  company_profile=dict(currency='SEK',marketCap=250e6))
        x=example(**opts,title='Example rapporterar positiva ABC-XYZ-studiedata och meddelar samarbete med Partner',
             article_text='Patienter visade respons. Vi har inlett ett forskningssamarbete med Partner.')
        y=example(**opts,title='Example reports positive ABC-XYZ trial data and announces collaboration with Partner',
             article_text='Patients showed clinical response. We have entered a research collaboration with Partner.',
             id='y',url='https://mfn.se/a/example/other')
        self.assertTrue(x['radar62']['live'] and y['radar62']['live'])
        self.assertEqual(len(deduplicate_news([x,y])),1)
        self.assertEqual(len(deduplicate_news([x,dict(y,title=y['title'].replace('Partner','Other'))])),2)
        bad=example(**opts,title=x['title'],article_text=x['article_text']+' Uppnådde inte primärt effektmått.')
        self.assertFalse(bad['radar62']['live'])

    def test_shadow(self):
        item=example(title='Nytt avtal',news_score=70,forecast_v59={'first60':{'priority':70}})
        r=item['radar62']
        self.assertFalse(r['live'])
        self.assertTrue(r['shadow'])
        self.assertIn('Stark nyhet',r['routes'])
        self.assertIn('Entrémöjlighet',r['routes'])
        self.assertFalse(extra_watch(item,{'first_seen':now.isoformat()},now,set()))

    def test_review(self):
        item=example(title='Nytt avtal',news_score=70)
        first=snapshot(item,now.isoformat())
        row=dict(first=first,id='x',company='Example',ticker='EX.ST',first_seen=now.isoformat())
        bars=[dict(t=now.replace(hour=h,minute=m),open=10,close=9,high=12,low=8) for h,m in [(9,0),(17,29)]]
        report=review([row],{},now.replace(hour=19),lambda _:bars)
        self.assertEqual(report['x']['group'],'Parallelltest')
        self.assertEqual(len(report['x']['fills']),3)
        self.assertEqual(report['x']['fills']['2']['ret'],-10)
        self.assertEqual(report['x']['fills']['3']['high'],20)
        self.assertEqual(report['x']['fills']['1']['low'],-20)
        self.assertEqual(review([row],report,now.replace(hour=20),lambda _:1/0),report)
