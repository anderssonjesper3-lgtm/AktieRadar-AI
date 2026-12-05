import unittest
from news_ai_pilot import detailed_assessment, deduplicate_news
from company_context import order_comparison

class AnalysisV3Tests(unittest.TestCase):
    def test_powercell_bilingual(self):
        profile = {'totalRevenue':212082000,'financialCurrency':'SEK'}
        titles = [
            'PowerCell tecknar uppföljande avtal med LH2 Shipping värt 73 MSEK avseende ytterligare två vätgasdrivna fartyg',
            'PowerCell signs SEK 73 million follow-on contract with LH2 Shipping for two additional hydrogen-powered vessels',
        ]
        for title in titles:
            item = {'company':'PowerCell','title':title}
            item['order_comparison'] = order_comparison(item,profile)
            result = detailed_assessment(item,{'status':'ok','text':title+'. Deliveries are expected to be completed during the first half of 2029. Maritime applications and type approval.'},profile)
            self.assertEqual(result['news_type'],'Order')
            self.assertEqual(result['news_score'],85)
            self.assertEqual(result['analysis_signal'],'VAKTA')

    def test_vertiseit_duplicate(self):
        base = {'company':'Vertiseit','published':'2026-12-03','news_score':75}
        items = [dict(base,title='Vertiseit erhåller villkorat godkännande för notering på Nasdaq Stockholm'),
                 dict(base,title='Vertiseit receives conditional approval for listing on Nasdaq Stockholm')]
        self.assertEqual(len(deduplicate_news(items)),1)

    def test_sensys_duration(self):
        profile = {'totalRevenue':704000000,'financialCurrency':'SEK'}
        item = {'company':'Sensys Gatso','title':'Sensys Gatso receives SEK 27 million contract'}
        item['order_comparison'] = order_comparison(item,profile)
        result = detailed_assessment(item,{'status':'ok','text':item['title']+'. The contract has a five-year duration.'},profile)
        self.assertEqual(result['news_score'],50)
        self.assertEqual(result['analysis_signal'],'AVVAKTA')

    def test_routine(self):
        item = {'company':'Example','title':'Kallelse till extra bolagsstämma'}
        result = detailed_assessment(item,{'status':'ok','text':item['title']},{})
        self.assertEqual(result['analysis_signal'],'AVVAKTA')

    def test_framework(self):
        item = {'company':'Example','title':'Example tecknar ramavtal värt 73 MSEK'}
        result = detailed_assessment(item,{'status':'ok','text':'Ramavtal utan garanterad volym.'},{})
        self.assertEqual(result['analysis_signal'],'AVVAKTA')



class DedupRegressionTests(unittest.TestCase):
    def item(self, company, title, ident, minute='14:20', **extra):
        return dict(company=company,title=title,id=ident,
                    url='https://mfn.se/a/example/'+ident,
                    published='2026-12-04T'+minute+':00+00:00',
                    publication_precision='exact', **extra)

    def test_friday_bilingual_pairs(self):
        cases = [
            ('Norion Bank','Norion Bank completes sale of NPL portfolio','Norion Bank har slutfört avyttringen av NPL-portfölj'),
            ('Norion Bank','Norion Bank AB initiates a new share buyback program of up to SEK 500 million','Norion Bank AB påbörjar ett nytt aktieåterköpsprogram om högst 500 MSEK'),
            ('White Pearl Technology','WPTG secures three-year contract valued at SEK 71 million','WPTG erhåller treårigt avtal med avtalsvärde om 71 MSEK'),
            ('Ortivus','Ortivus awarded contract by Region Dalarna for next-generation patient monitoring, MobiMed 5','Ortivus tilldelas kontrakt av Region Dalarna för nästa generations patientmonitorering samt MobiMed 5'),
            ('Calviks','Calviks completes the acquisition of Safe Bemanning AS','Calviks slutför förvärvet av Safe Bemanning AS'),
            ('PowerCell','PowerCell signs SEK 73 million follow-on contract with LH2 Shipping for two additional hydrogen-powered vessels','PowerCell tecknar uppföljande avtal med LH2 Shipping värt 73 MSEK avseende ytterligare två vätgasdrivna fartyg'),
            ('InCoax Networks','InCoax Networks AB announces the outcome of the Rights Issue','InCoax Networks AB offentliggör utfall av företrädesemissionen'),
            ('Gigasun','Gigasun extends the maturity of its SOLT4 bond','Gigasun förlänger löptiden för obligationslånet SOLT4'),
            ('BioInvent','BioInvent provides information on the Annual General Meeting, Nomination Committee and Year-end Report 2027','BioInvent informerar om årsstämma, valberedning och bokslutskommuniké 2027'),
            ('Prostatype Genomics','Prostatype Genomics AB announces the determined subscription price for shares subscribed for through the exercise of TO7','Prostatype Genomics AB meddelar fastställd teckningskurs för teckning av aktier med stöd av TO7'),
            ('Enorama Pharma','Enorama Pharma: BULLETIN FROM THE EXTRAORDINARY GENERAL MEETING, AND SECOND MEETING FOR LIQUIDATION PURPOSES, IN ENORAMA PHARMA AB (PUBL)','Enorama Pharma: KOMMUNIKÉ FRÅN EXTRA BOLAGSSTÄMMA, TILLIKA ANDRA KONTROLLSTÄMMA, I ENORAMA PHARMA AB (PUBL)'),
            ('Attendo','Attendo opens new nursing home in Seinäjoki, Finland','Attendo öppnar nytt äldreboende i Seinäjoki, Finland'),
        ]
        for n,(company,en,sv) in enumerate(cases):
            with self.subTest(company=company,title=sv):
                a=self.item(company,en,'en'+str(n))
                b=self.item(company,sv,'sv'+str(n))
                merged=deduplicate_news([a,b])
                self.assertEqual(len(merged),1)
                self.assertEqual(merged[0]['title'],sv)
                self.assertEqual(merged[0]['variant_count'],2)
                self.assertEqual(deduplicate_news([b,a])[0]['event_key'],merged[0]['event_key'])

    def test_gentoo_distinct_notices_even_same_minute(self):
        from news_ai_pilot import news_event_key
        a=self.item('Gentoo Media','Gentoo Media - Notification of trade','c4433156','14:49')
        b=self.item('Gentoo Media','Gentoo Media - Notification of trade','c4433161','14:52')
        c=self.item('Gentoo Media','Gentoo Media - Notification of trade','c4433162','14:49')
        self.assertEqual(len(deduplicate_news([a,b,c,dict(a)])),3)
        self.assertNotEqual(news_event_key(a),news_event_key(b))
        self.assertNotEqual(news_event_key(a),news_event_key(c))

    def test_different_contracts_not_merged(self):
        a=self.item('PowerCell','PowerCell signs SEK 73 million contract with customer X','a')
        b=self.item('PowerCell','PowerCell tecknar avtal värt 74 MSEK med customer X','b')
        c=self.item('PowerCell','PowerCell tecknar avtal värt 73 MSEK med customer Y','c')
        d=self.item('PowerCell','PowerCell tecknar avtal värt 73 MSEK med customer X','d','14:21')
        self.assertEqual(len(deduplicate_news([a,b,c,d])),4)

    def test_decimal_values_are_distinct(self):
        a=self.item('Example','Example signs SEK 1.2 million contract','a')
        b=self.item('Example','Example tecknar avtal värt 2,1 MSEK','b')
        self.assertEqual(len(deduplicate_news([a,b])),2)

    def test_cross_source_same_event(self):
        a=self.item('Ortivus','Ortivus awarded contract by Region Dalarna','a')
        b=dict(a,id='b',url='https://news.cision.com/ortivus/r/contract,c123')
        self.assertEqual(len(deduplicate_news([a,b])),1)

    def test_late_translation_keeps_first_seen_alert_and_observations(self):
        from news_followup import advance
        from datetime import datetime, timezone
        a=self.item('Norion Bank','Norion Bank completes sale of NPL portfolio','a',news_score=55)
        b=self.item('Norion Bank','Norion Bank har slutfört avyttringen av NPL-portfölj','b',news_score=60)
        first='2026-12-04T14:22:00+00:00'
        old={'first_seen':first,'item':a,'observations':{'20':{'status':'OK'}},'directional_alert_sent':first}
        state=advance({'a':old},[b],{'companies':[]},datetime(2026,12,4,14,30,tzinfo=timezone.utc),collect=False)
        self.assertEqual(list(state),['a'])
        self.assertEqual(b['id'],'a')
        self.assertEqual(state['a']['first_seen'],first)
        self.assertEqual(state['a']['directional_alert_sent'],first)
        self.assertEqual(state['a']['observations']['20']['status'],'OK')
        self.assertEqual(state['a']['item']['variant_count'],2)

    def test_existing_duplicates_are_archived_not_deleted(self):
        from news_followup import advance
        from datetime import datetime, timezone
        a=self.item('Calviks','Calviks completes the acquisition of Safe Bemanning AS','a',news_score=55)
        b=self.item('Calviks','Calviks slutför förvärvet av Safe Bemanning AS','b',news_score=60)
        state={'a':{'first_seen':'2026-12-04T14:22:00+00:00','item':a,'observations':{}},
               'b':{'first_seen':'2026-12-04T14:23:00+00:00','item':b,'observations':{'20':{'status':'OK'}},'directional_alert_sent':'2026-12-04T14:23:00+00:00'}}
        result=advance(state,[dict(b)],{'companies':[]},datetime(2026,12,4,14,30,tzinfo=timezone.utc),collect=False)
        self.assertEqual(result['b']['superseded_by'],'a')
        self.assertEqual(result['a']['directional_alert_sent'],'2026-12-04T14:23:00+00:00')
        self.assertEqual(result['b']['observations']['20']['status'],'OK')

if __name__ == '__main__':
    unittest.main()
