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

    def test_bilingual_order_swedish_customer(self):
        sv=self.item('Linjemontage','Linjemontage vinner en order om cirka 127 MSEK över två och ett halvt år från Karlstads Elnät','sv')
        en=self.item('Linjemontage','Linjemontage wins an order worth approximately SEK 127 million over two and a half years from Karlstads Elnät','en')
        for pair in ([sv,en],[en,sv]):
            merged,=deduplicate_news(pair)
            self.assertEqual(merged['title'],sv['title'])
        for old,new in [('127','128'),('Karlstads','Lunds'),('two','one')]:
            other=dict(en,title=en['title'].replace(old,new))
            self.assertEqual(len(deduplicate_news([sv,other])),2)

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



class AnalysisV4Tests(unittest.TestCase):
    def assess(self,title,body,profile=None,url='https://mfn.se/a/example/release',status='ok'):
        from analysis_v4 import assess_v4
        from news_ai_pilot import detailed_assessment
        from company_context import order_comparison
        item=dict(company='Example',title=title,url=url,published='2026-12-04T13:00:00+00:00')
        profile=profile or {}
        article=dict(status=status,text=body)
        item['order_comparison']=order_comparison(item,profile)
        legacy=detailed_assessment(item,article,profile)
        return assess_v4(item,article,profile,legacy)

    def test_white_pearl_three_years(self):
        title='WPTG erhåller treårigt avtal med avtalsvärde om 71 MSEK'
        body='White Pearl Technology Group AB har tilldelats ett treårigt avtal med en kommunal verksamhet i Sydafrika. Avtalsvärdet uppgår till 71 MSEK. Supporten avser befintliga system. Fakturering kommer att ske månadsvis över avtalsperioden.'
        p=dict(totalRevenue=629575232,marketCap=390055232,financialCurrency='SEK',currency='SEK')
        v=self.assess(title,body,p)
        self.assertEqual(v['news_type'],'Order')
        self.assertEqual(v['decision_metrics']['amount'],71000000)
        self.assertEqual(v['decision_metrics']['duration_years'],3)
        self.assertAlmostEqual(v['decision_metrics']['annual_amount'],23666666.67,places=2)
        self.assertAlmostEqual(v['decision_metrics']['annual_revenue_pct'],3.76,places=2)
        self.assertEqual(v['analysis_signal'],'AVVAKTA')
        self.assertGreaterEqual(v['news_score'],50)

    def test_white_pearl_calibrated_orders(self):
        p=dict(totalRevenue=629575232,marketCap=390055232,financialCurrency='SEK',currency='SEK')
        first=self.assess('WPTG receives order worth over SEK 21 million within AI-Factory',
            'WPTG has received an order from an existing customer. The order relates to infrastructure for AI servers. Delivery and invoicing are expected to take place during the first quarter of 2027. Standard payment terms apply.',p)
        second=self.assess('WPTG secures three-year contract valued at SEK 71 million',
            'WPTG has been awarded a three-year contract with a municipal entity. Invoicing will take place on a monthly basis throughout the contract term, with 30-day payment terms, commencing in December 2026.',p)
        self.assertEqual(first['news_score'],74)
        self.assertEqual(second['news_score'],75)
        self.assertEqual(second['analysis_signal'],'VAKTA')
        self.assertEqual(second['decision_metrics']['duration_years'],3)
        from news_ai_pilot import _apply_order_context_scores
        first.update(company='WPTG',event_key='one',title='AI order 21 MSEK',published='2026-12-04T11:30:00+00:00',publication_precision='exact')
        second.update(company='WPTG',event_key='two',title='Municipal contract 71 MSEK',published='2026-12-04T15:50:00+00:00',publication_precision='exact')
        _apply_order_context_scores([second,first])
        self.assertEqual(first['news_score'],74)
        self.assertEqual(second['news_score'],82)
        _apply_order_context_scores([first,second])
        self.assertEqual(second['news_score'],82)

    def test_ortivus_body_amount_and_base_term(self):
        title='Ortivus tilldelas kontrakt av Region Dalarna för nästa generations patientmonitorering samt MobiMed 5'
        body='Ortivus har tilldelats kontrakt av Region Dalarna avseende ny hårdvara. Region Dalarna har använt Ortivus MobiMed Monitor i flera år. Det beräknade ordervärdet uppgår till cirka 9,3 MSEK, baserat på en avtalstid om fyra år exklusive optioner, med möjlighet till förlängning upp till totalt åtta år.'
        v=self.assess(title,body,dict(totalRevenue=76401000,marketCap=115199416,financialCurrency='SEK',currency='SEK'))
        self.assertEqual(v['decision_metrics']['amount'],9300000)
        self.assertEqual(v['decision_metrics']['duration_years'],4)
        self.assertEqual(v['decision_metrics']['annual_amount'],2325000)
        self.assertEqual(v['analysis_signal'],'AVVAKTA')
        self.assertTrue(any('Tilldelningsbesked' in f for f in v['decision_facts']))

    def test_powercell_long_delivery(self):
        title='PowerCell signs SEK 73 million follow-on contract with LH2 Shipping for two additional hydrogen-powered vessels'
        body='PowerCell Group has signed a follow-on contract with Norwegian LH2 Shipping AS for fuel cell systems. The contract, valued at approximately SEK 73 million, covers 26 Marine System 225. Deliveries are expected to be completed during the first half of 2029. Together with the contract announced in June 2026, the agreements represent approximately SEK 123 million in contract value. The new contract supports broader fleet deployment.'
        p=dict(totalRevenue=212082000,marketCap=1154428160,financialCurrency='SEK',currency='SEK')
        v=self.assess(title,body,p)
        self.assertEqual(v['decision_metrics']['amount'],73000000)
        self.assertNotIn('annual_amount',v['decision_metrics'])
        self.assertEqual(v['analysis_signal'],'VAKTA')
        self.assertIn('längre fram',v['risk'])

    def test_norion_sale_capital_not_profit(self):
        title='Norion Bank har slutfört avyttringen av NPL-portfölj'
        body='Den 3 augusti 2026 offentliggjorde Norion Bank att avtal hade ingåtts om att avyttra en NPL-portfölj. Samtliga villkor för transaktionen har uppfyllts. Köpeskillingen uppgår till cirka 2,6 MDSEK. Avyttringen förväntas inte medföra några materiella resultatmässiga effekter för Norion Bank. Som tidigare kommunicerats stärker transaktionen Norion Banks kärnprimärkapitalrelation med cirka 1,5 procentenheter, vilket innebär att bankens överskottskapital ökar med cirka 900 MSEK.'
        v=self.assess(title,body,dict(marketCap=12233492480,currency='SEK'))
        self.assertEqual(v['decision_metrics']['amount'],2600000000)
        self.assertEqual(v['decision_metrics']['capital_release'],900000000)
        self.assertEqual(v['news_type'],'Slutförd avyttring')
        self.assertTrue(any('ingen materiell resultateffekt' in f for f in v['decision_facts']))
        self.assertEqual(v['analysis_signal'],'AVVAKTA')

    def test_no_currency_guess_or_false_duration(self):
        v=self.assess('Example receives USD 390,000 order from Xinyuan',
                      'The order relates to a sensor for mass production. Delivery will start immediately. The company was founded five years ago.',
                      dict(totalRevenue=80415000,marketCap=814714432,financialCurrency='SEK',currency='SEK'))
        self.assertEqual(v['decision_metrics']['amount'],390000)
        self.assertNotIn('revenue_pct',v['decision_metrics'])
        self.assertNotIn('duration_years',v['decision_metrics'])

    def test_prior_buyback_and_routine_calendar(self):
        v=self.assess('Norion Bank AB påbörjar ett nytt aktieåterköpsprogram om högst 500 MSEK',
                      'Styrelsen har i enlighet med tidigare kommunicerad avsikt beslutat att initiera ett nytt aktieåterköpsprogram. Syftet är att skifta tillbaka överskottskapital till aktieägarna.',
                      dict(marketCap=12561792000,currency='SEK'))
        self.assertEqual(v['news_type'],'Återköpsprogram')
        self.assertEqual(v['decision_metrics']['amount'],500000000)
        self.assertEqual(v['analysis_signal'],'AVVAKTA')
        v=self.assess('BioInvent informerar om årsstämma, valberedning och bokslutskommuniké 2027',
                      'Bolaget informerar om årsstämma och datum för bokslutskommuniké 2027. Årsstämman kommer att hållas den 29 april 2027.')
        self.assertEqual(v['direction'],'Neutral')
        self.assertEqual(v['news_score'],15)

    def test_mixed_emission_and_research_note(self):
        t='Xspray’s rights issue oversubscribed, raising a total of approximately SEK 151 million'
        b='The outcome shows that subscriptions corresponding to approximately 167 percent have been received. Through the Rights Issue and the Over-allotment Issue, Xspray will receive total issue proceeds of approximately SEK 151 million before deduction of transaction costs.'
        v=self.assess(t,b,dict(marketCap=497592160,currency='SEK'))
        self.assertEqual(v['news_score'],75)
        self.assertEqual(v['direction'],'Blandad')
        self.assertEqual(v['decision_metrics']['amount'],151000000)
        self.assertEqual(v['analysis_signal'],'AVVAKTA')
        v=self.assess('Xspray Pharma: Rights issue oversubscribed','Redeye’s analyst published a Research Note on Xspray Pharma.',url='https://mfn.se/a/redeye/xspray')
        self.assertEqual(v['news_type'],'Extern analys')
        self.assertEqual(v['news_score'],20)

    def test_product_and_expansion(self):
        v=self.assess('Tobii lanserar Tracker 6: nästa generations head- och eyetracking i 120 Hz för PC-spel',
                      'Tobii Tracker 6 finns tillgänglig från den 1 december på TobiiGaming.com, på Amazon och via auktoriserade partner och återförsäljare.')
        self.assertEqual(v['news_type'],'Produktlansering')
        self.assertEqual(v['news_score'],65)
        v=self.assess('Attendo opens new nursing home in Seinäjoki, Finland',
                      'Attendo is opening Metsätuuli in December 2026. The home will have room for 44 residents with different care and support needs.')
        self.assertEqual(v['news_type'],'Verksamhetsexpansion')
        self.assertTrue(any('44' in f for f in v['decision_facts']))

    def test_unknown_text_no_directional_alert(self):
        v=self.assess('Example issues profit warning','',status='unavailable')
        self.assertEqual(v['news_score'],90)
        self.assertEqual(v['direction'],'Osäker')
        self.assertEqual(v['analysis_signal'],'AVVAKTA')

    def test_control_meeting_restored_equity(self):
        title='Enorama Pharma: KOMMUNIKÉ FRÅN EXTRA BOLAGSSTÄMMA, TILLIKA ANDRA KONTROLLSTÄMMA'
        body='Stämman beslutade, i enlighet med styrelsens primära förslag, att Bolaget fortsatt ska bedriva verksamhet och inte gå i likvidation. Kontrollbalansräkningen utvisade att Bolagets eget kapital var helt återställt och uppgick till 24 006 297 SEK.'
        v=self.assess(title,body)
        self.assertEqual(v['direction'],'Blandad')
        self.assertEqual(v['analysis_signal'],'AVVAKTA')
        self.assertTrue(any('återställt' in x for x in v['decision_facts']))

    def test_debt_extension(self):
        v=self.assess('Gigasun extends the maturity of its SOLT4 bond',
                      'The resolution means that the final maturity date of the bond is extended to 8 November 2027, with an unchanged annual interest rate of 14.25 per cent. The outstanding nominal amount of the bond is approximately SEK 49.2 million.')
        self.assertEqual(v['decision_metrics']['amount'],49200000)
        self.assertTrue(any('14.25' in x for x in v['decision_facts']))
        self.assertEqual(v['direction'],'Blandad')

    def test_stale_news_guard(self):
        from datetime import datetime, timezone
        from news_monitor import fresh_for_alert
        now=datetime(2026,12,5,8,36,tzinfo=timezone.utc)
        self.assertFalse(fresh_for_alert(dict(publication_precision='exact',published='2026-12-04T09:30:00+00:00'),now,45))
        self.assertTrue(fresh_for_alert(dict(publication_precision='exact',published='2026-12-05T08:30:00+00:00'),now,45))

    def test_garbled_article_does_not_count_as_full_text(self):
        from article_context import extract_article
        body='Gigasun fÃ¶rlÃĊnger lÃ¶ptiden fÃ¶r obligationslÃċnet. ' * 6
        v=extract_article(('<html><article>'+body+'</article></html>').encode('utf-8'))
        self.assertNotEqual(v['status'],'ok')

    def test_utf8_nordic_article(self):
        from article_context import extract_article
        body='Gigasun förlänger löptiden för obligationslånet. Årlig ränta är oförändrad.'
        v=extract_article(('<html><article>'+body+'</article></html>').encode('utf-8'))
        self.assertEqual(v['text'],body)



class PresentationTests(unittest.TestCase):
    def item(self, direction='Positiv', score=80):
        return dict(company='Testbolag', title='Testbolag tecknar nytt avtal',
            direction=direction, news_score=score, news_type='Order',
            analysis_signal='VAKTA' if direction=='Positiv' else 'BEAR – VAKTA',
            confidence='Medel', published='2026-12-04T15:50:00+00:00',
            publication_precision='exact', url='https://mfn.se/a/example/order',
            decision_facts=['Avtal värt 71 MSEK.','Månadsvis fakturering.'],
            decision_evidence=['Avtalsvärdet uppgår till 71 MSEK.'],
            economic_case='Avtalet kan öka framtida intäkter.',
            risk='Marginalen är inte känd.',
            decision_missing=['Leveransplan behöver kontrolleras.'],
            decision_metrics=dict(amount=71000000,currency='SEK',amount_label='Avtalsvärde',
                duration_years=3,annual_amount=23666666.67,annual_revenue_pct=3.76))

    def test_missing_risk_is_not_an_entry(self):
        from news_presentation import format_alert
        from zone_v63 import build
        item=dict(self.item(),risk_v49={'level':'Otillräckligt underlag'},forecast_v59={'ticker':'TEST.ST'})
        item['zone63']=build(item,item['published'],[])
        self.assertNotIn('high',item['zone63'])
        msg=format_alert(item,pre_alert=True)
        self.assertIn('Ingen entrézon · Riskunderlag saknas',msg)
        self.assertNotIn('Testzon',msg)

    def test_bull_message_matches_view(self):
        from news_presentation import format_alert,decision_view
        item=self.item()
        v=decision_view(item);message=format_alert(item)
        self.assertIn('Testbolag · BULL · VAKTA',message)
        self.assertIn('80/100',message)
        self.assertIn('04/12 16:50',message)
        self.assertIn('Order 71 MSEK',message)
        self.assertIn(item['title'],message)
        self.assertNotIn(v['excerpts'][0],message)
        self.assertNotIn(v['impact'],message)
        self.assertNotIn(v['risk'],message)
        self.assertIn('Bolagsrisk Ej bedömd',message)

    def test_compact_telegram(self):
        import json
        from aktieradar_telegram import telegram_payload
        from news_presentation import format_alert
        item=dict(self.item(),news_score=53,radar62=dict(burst=42,entry=None),
                  title='Ny order '+'x'*2000,reaction_v57=dict(version='5.7',direction='Positiv'))
        payload=telegram_payload('test',format_alert(item,pre_alert=True))
        self.assertIn('Nyhet 53/100 · Explosivitet 42 · Entré –',payload['text'])
        self.assertIn('Potential idag –',payload['text'])
        self.assertLess(len(payload['text']),280)
        self.assertNotIn('https://',payload['text'])
        self.assertEqual(json.loads(payload['reply_markup'])['inline_keyboard'][0][0]['url'],item['url'])
        item['reaction_v57']['total']={'potential':1.3}
        self.assertIn('LÅG PRIORITET',format_alert(item))
        item['risk_v49']=dict(level='Hög',forecast_hold=True,flags=[dict(label='Finansiering')])
        text=format_alert(item)
        self.assertIn('⚠️ Finansiering',text)
        self.assertIn('Prognos spärrad',text)
        self.assertNotIn('+1,3',text)

    def test_bear_message_and_delayed_momentum(self):
        from news_presentation import format_alert
        item=self.item('Negativ',65)
        item['title']='Testbolag förlorar avtal'
        item['economic_case']='Risk för lägre intäkter.'
        obs=dict(change_pct=-2.2,relative_volume=2.1,bar_end='2026-12-04T15:55:00+00:00')
        message=format_alert(item,obs)
        self.assertIn('BEAR · MOMENTUM',message)
        self.assertIn('65/100',message)
        self.assertIn('-2,20 %',message)
        self.assertIn('Fördröjd kursdata',message)
        self.assertIn('Volym 2,1×',message)

    def test_momentum_candidates_symmetry_and_missing_values(self):
        from news_presentation import momentum_candidate
        from datetime import datetime,timezone
        now=datetime(2026,12,4,16,10,tzinfo=timezone.utc)
        base=dict(status='OK',bar_end='2026-12-04T15:55:00+00:00',relative_volume=1.6)
        bull=dict(base,change_pct=1.2,reaction='Positiv reaktion')
        bear=dict(base,change_pct=-1.2,reaction='Negativ reaktion')
        observations={'20':bull,'35':bear,'50':dict(base,change_pct=None)}
        self.assertEqual(momentum_candidate(self.item('Positiv',60),observations,now),bull)
        self.assertEqual(momentum_candidate(self.item('Negativ',60),observations,now),bear)
        self.assertIsNone(momentum_candidate(self.item('Blandad',60),observations,now))
        self.assertIsNone(momentum_candidate(self.item('Negativ',80),observations,now))
        self.assertIsNone(momentum_candidate(self.item('Negativ',60),{'20':dict(bear,relative_volume=None)},now))

    def test_message_length_and_unknown_time(self):
        from news_presentation import format_alert
        item=self.item()
        item['publication_precision']='day'
        item['decision_facts']=['å'*2000]*12
        item['decision_evidence']=['å'*2000]
        message=format_alert(item)
        self.assertLessEqual(len(message.encode('utf-16-le'))//2,4096)
        self.assertIn('tid okänd',message)
        self.assertIn(item['url'],message)

    def test_small_transaction_display_and_no_fake_metrics(self):
        from news_presentation import financial_rows
        self.assertEqual(financial_rows(dict(decision_metrics=dict(amount=112431,currency='SEK'))),[('Belopp','112 431 SEK')])
        self.assertEqual(financial_rows(dict(decision_metrics=dict(amount=None,revenue_pct=None))),[])

    def test_alert_snapshot_survives_language_merge(self):
        from news_followup import advance
        from datetime import datetime,timezone
        first='2026-12-04T14:22:00+00:00'
        old=dict(company='Norion Bank',title='Norion Bank completes sale of NPL portfolio',id='a',
            url='https://mfn.se/a/norion-bank/a',published='2026-12-04T14:20:00+00:00',publication_precision='exact',news_score=55)
        new=dict(old,id='b',title='Norion Bank har slutfört avyttringen av NPL-portfölj',url='https://mfn.se/a/norion-bank/b',news_score=60)
        snap=dict(sent_at=first,text='Originalmeddelande 55/100',mode='VAKTA')
        state={'a':dict(first_seen=first,item=old,observations={},directional_alert_sent=first,alert_snapshot=snap)}
        result=advance(state,[new],{'companies':[]},datetime(2026,12,4,14,30,tzinfo=timezone.utc),collect=False)
        self.assertEqual(result['a']['alert_snapshot'],snap)
        self.assertEqual(result['a']['item']['news_score'],60)



class AnalysisV41Tests(AnalysisV4Tests):
    # Existing v4 tests are inherited deliberately; these new tests exercise v4.1.
    def v41(self,title,body,profile=None,status='ok',truncated=False,url='https://mfn.se/a/example/release'):
        from analysis_v4 import assess_v41
        from news_ai_pilot import detailed_assessment
        from company_context import order_comparison
        item=dict(company='Example',title=title,url=url,published='2026-12-04T13:00:00+00:00')
        profile=profile or {}
        article=dict(status=status,text=body,truncated=truncated)
        item['order_comparison']=order_comparison(item,profile)
        return assess_v41(item,article,profile,detailed_assessment(item,article,profile))

    def test_report_turnaround(self):
        v=self.v41('Integrum publicerar delårsrapport för andra kvartalet',
            'ANDRA KVARTALET Nettoomsättningen ökade med 46,7 procent till 32,8 MSEK (22,3). EBITDA uppgick till 1,8 MSEK (-9,4). Rörelseresultatet uppgick till -1,0 MSEK (-11,1). Det operativa kassaflödet uppgick till 3,9 MSEK (-15,5).')
        self.assertEqual(v['analysis_version'],'4.1')
        self.assertEqual(v['news_score'],87)
        self.assertEqual(v['analysis_signal'],'VAKTA')

    def test_report_growth_without_turnaround(self):
        v=self.v41('Example publishes interim report',
            'Net sales increased by 46.7 percent. EBITDA amounted to SEK -1.8 million (-0.9). Operating cash flow amounted to SEK -3.9 million (-1.5).')
        self.assertNotEqual(v['analysis_signal'],'VAKTA')

    def test_report_calendar(self):
        v=self.v41('Example informerar om datum för delårsrapport',
            'The company announces the date of the upcoming publication. No results have been published.')
        self.assertEqual(v['news_score'],15)

    def test_commercial_launch(self):
        title='Tobii lanserar Tracker 6: nästa generations eyetracking'
        body='Tracker 6 finns tillgänglig från den 1 december på Amazon och via auktoriserade återförsäljare. Den nya produkten kan köpas av konsumenter.'
        v=self.v41(title,body)
        self.assertEqual(v['news_score'],75)
        self.assertEqual(v['analysis_signal'],'VAKTA')
        self.assertNotEqual(self.v41(title,body,truncated=True)['analysis_signal'],'VAKTA')
        self.assertNotEqual(self.v41(title,body,status='unavailable')['analysis_signal'],'VAKTA')
        self.assertNotEqual(self.v41('Example lanserar demo: nästa generation',body)['analysis_signal'],'VAKTA')
        self.assertNotEqual(self.v41(title,body,url='https://mfn.se/a/redeye/example')['analysis_signal'],'VAKTA')

    def test_commercial_milestone(self):
        title='Hela får positivt mottagande från internationella spelmedier och spelare'
        body='Bolagets flaggskepp lanserades globalt den 1 december. Spelet har nått framträdande placeringar på internationella försäljningslistor. 30 professionella recensioner har sammanställts, med ett genomsnittligt kritikerbetyg om 78 av 100.'
        v=self.v41(title,body)
        self.assertEqual(v['news_score'],70)
        self.assertEqual(v['analysis_signal'],'VAKTA')
        self.assertNotEqual(self.v41(title,'Bolagets flaggskepp lanserades globalt. Spelarna tycker om spelet, men inga försäljningsdata har rapporterats.')['analysis_signal'],'VAKTA')

    def test_clinical_and_order_rules_preserved(self):
        from analysis_v4 import assess_v4,assess_v41
        item=dict(company='Example',title='Example Announces Positive Results from Phase III Study',url='https://mfn.se/a/example/study')
        article=dict(status='ok',text='The pivotal study met its primary endpoint with a statistically significant result. Additional safety evaluation is ongoing.')
        legacy=dict(news_type='Fas III-resultat',direction='Positiv',news_score=90,summary_sv='Nyhetstyp: Fas III-resultat')
        for k in ('news_score','direction','analysis_signal'):
            self.assertEqual(assess_v4(item,article,{},legacy)[k],assess_v41(item,article,{},legacy)[k])
        item.update(title='Example signs SEK 73 million follow-on contract',published='2026-12-02T12:00:00+00:00')
        article=dict(status='ok',text='Deliveries are expected to be completed during the first half of 2029. The agreement represents a binding order for marine systems.')
        profile=dict(totalRevenue=212082000,financialCurrency='SEK')
        for k in ('news_score','direction','analysis_signal','decision_metrics'):
            self.assertEqual(assess_v4(item,article,profile,{})[k],assess_v41(item,article,profile,{})[k])



class YellowAlertTests(unittest.TestCase):
    def setUp(self):
        from datetime import datetime, timezone
        self.now=datetime(2026,12,7,7,32,7,tzinfo=timezone.utc)
        self.item=dict(company='PowerCell',id='a',title='PowerCell secures SEK 15 million engineering contract',
            url='https://mfn.se/a/powercell-sweden/example',published='2026-12-07T07:30:00+00:00',
            publication_precision='exact',news_score=68,direction='Positiv',confidence='Medel',
            article_status='ok',article_text='PowerCell has secured an engineering contract worth SEK 15 million.')
        self.entry=dict(first_seen=self.now.isoformat(),item=self.item,observations={})

    def test_yellow_threshold_and_direction(self):
        from news_monitor import yellow_candidate
        for score in (60,64,65,68,69):
            for side in ('Positiv','Negativ'):
                self.assertTrue(yellow_candidate(dict(self.item,news_score=score,direction=side),self.entry,self.now,set()))
        for score in (None,0,49,50,52,55,59,70,90):
            self.assertFalse(yellow_candidate(dict(self.item,news_score=score),self.entry,self.now,set()))
        for side in ('Blandad','Neutral','Osäker','Oklar'):
            self.assertFalse(yellow_candidate(dict(self.item,direction=side),self.entry,self.now,set()))

    def test_news_first_concrete_low_scores(self):
        from news_monitor import yellow_candidate
        cases=[
            ('Order','Biovica receives USD 155,000 order','Biovica received an order worth USD 155,000.',True),
            ('Order','BlincVision får följdorder från etablerad aktör','Den nya ordern omfattar en systemleverans.',True),
            ('Order','Heba tecknar avtal om lån','Bolaget har tecknat ett avtal om lån.',False),
            ('Order','Bolaget erhåller order','A non-binding letter of intent was signed.',False),
            ('Produktlansering','Fractal launches Torrent 2','Fractal today announces the release of Torrent 2.',True),
            ('Produktlansering','FSport lanserar nytt verktyg','Bolaget lanserar i dag ett nytt verktyg.',True),
            ('Produktlansering','BioGaia med planerad lansering 2027','Bolaget presenterar en produkt.',False),
            ('Patent / immaterialrätt','Cinclus Pharma stärker patentskyddet','Patentverket har utfärdat ett förhandsbesked om godkännande.',True),
            ('Samarbete','Bolaget ingår samarbete','Parterna diskuterar en framtida möjlighet.',False)]
        for kind,title,body,expected in cases:
            with self.subTest(title=title):
                item=dict(self.item,news_type=kind,title=title,article_text=body,news_score=52)
                self.assertEqual(yellow_candidate(item,self.entry,self.now,set()),expected)

    def test_momentum_only_after_news_notification(self):
        from datetime import timedelta
        from news_monitor import momentum_update_candidate
        from news_ai_pilot import news_event_key
        from news_presentation import format_alert
        now=self.now+timedelta(minutes=30)
        obs=dict(status='OK',change_pct=3.0,relative_volume=2.0,reaction='Positiv reaktion',bar_end=(now-timedelta(minutes=2)).isoformat())
        entry=dict(self.entry,observations={'20':obs})
        self.assertIsNone(momentum_update_candidate(self.item,entry,now,set()))
        entry['pre_alert_snapshot']=dict(sent_at=self.now.isoformat(),mode='FÖRHANDSVAKTA')
        self.assertIsNone(momentum_update_candidate(self.item,entry,now,set()))
        entry['pre_alert_snapshot']['policy']='news-first-v43'
        self.assertEqual(momentum_update_candidate(self.item,entry,now,set()),obs)
        self.assertEqual(momentum_update_candidate(dict(self.item,news_score=80),entry,now,set()),obs)
        self.assertIsNone(momentum_update_candidate(self.item,entry,now,{'momentum-update:'+news_event_key(self.item)}))
        self.assertIsNone(momentum_update_candidate(self.item,dict(entry,momentum_update_sent=now.isoformat()),now,set()))
        before=dict(obs,bar_end=(self.now-timedelta(minutes=1)).isoformat())
        self.assertIsNone(momentum_update_candidate(self.item,dict(entry,observations={'20':before}),now,set()))
        message=format_alert(self.item,obs,followup=True)
        self.assertTrue(message.startswith('📊 PowerCell · BULL · UPPFÖLJNING'))
        self.assertNotIn('VAKTA',message)

    def test_no_stale_or_incomplete_alerts(self):
        from datetime import timedelta
        from news_monitor import yellow_candidate
        self.assertFalse(yellow_candidate(self.item,self.entry,self.now+timedelta(minutes=46),set()))
        self.assertFalse(yellow_candidate(dict(self.item,publication_precision='day'),self.entry,self.now,set()))
        self.assertFalse(yellow_candidate(dict(self.item,article_text=''),self.entry,self.now,set()))
        self.assertFalse(yellow_candidate(dict(self.item,confidence='Låg'),self.entry,self.now,set()))
        self.assertFalse(yellow_candidate(self.item,dict(self.entry,superseded_by='b'),self.now,set()))

    def test_dedup_and_upgrade_are_independent(self):
        from news_monitor import yellow_candidate
        from news_ai_pilot import news_event_key
        from news_presentation import format_alert,momentum_candidate
        from datetime import timedelta
        event=news_event_key(self.item)
        self.assertFalse(yellow_candidate(self.item,self.entry,self.now,{'yellow:'+event}))
        self.assertFalse(yellow_candidate(self.item,self.entry,self.now,{'direction:'+event}))
        self.assertFalse(yellow_candidate(self.item,dict(self.entry,pre_alert_sent=self.now.isoformat()),self.now,set()))
        self.assertFalse(yellow_candidate(self.item,dict(self.entry,directional_alert_sent=self.now.isoformat()),self.now,set()))
        self.assertTrue(format_alert(self.item,pre_alert=True).startswith('🟡 PowerCell · BULL · BEVAKA'))
        self.assertTrue(format_alert(dict(self.item,direction='Negativ'),pre_alert=True).startswith('🟡 PowerCell · BEAR · BEVAKA'))
        obs=dict(status='OK',change_pct=6.22,relative_volume=1.63,reaction='Positiv reaktion',bar_end=(self.now+timedelta(minutes=33)).isoformat())
        self.assertIsNotNone(momentum_candidate(self.item,{'35':obs},self.now+timedelta(minutes=40)))
        self.assertIsNotNone(momentum_candidate(dict(self.item,news_score=52),{'35':obs},self.now+timedelta(minutes=40)))
        self.assertTrue(format_alert(self.item,obs).startswith('🟢 PowerCell · BULL · MOMENTUM'))
        self.assertTrue(format_alert(dict(self.item,news_score=72)).startswith('🟢 PowerCell · BULL · VAKTA'))

    def test_preserve_both_alert_snapshots_during_merge(self):
        from news_followup import advance
        from datetime import timedelta
        pre=dict(sent_at=self.now.isoformat(),mode='FÖRHANDSVAKTA',text='yellow')
        later=(self.now+timedelta(minutes=35)).isoformat()
        green=dict(sent_at=later,mode='MOMENTUM VAKTA',text='green')
        entry=dict(self.entry,pre_alert_sent=self.now.isoformat(),pre_alert_snapshot=pre,
            directional_alert_sent=later,alert_snapshot=green)
        new=dict(self.item,news_score=69)
        result=advance({'a':entry},[new],{'companies':[]},self.now+timedelta(minutes=40),collect=False)
        self.assertEqual(result['a']['pre_alert_snapshot'],pre)
        self.assertEqual(result['a']['alert_snapshot'],green)



class AnalysisV42Tests(unittest.TestCase):
    def assess(self,title,body,profile=None,status='ok',truncated=False):
        from analysis_v4 import assess_v42
        from news_ai_pilot import detailed_assessment
        item=dict(company='Example',title=title,url='https://mfn.se/a/example/release',published='2026-12-09T09:00:00+00:00')
        profile=profile or {}
        article=dict(status=status,text=body,truncated=truncated)
        return assess_v42(item,article,profile,detailed_assessment(item,article,profile))

    def test_december_commercial_examples(self):
        cases=[
            ('Physitrack wins contract with a large U.S. public healthcare provider',
             'The company has entered into an agreement with a large public healthcare provider, one of the largest municipal health systems in the country. The agreement has an annual value of approximately US$67,000. It will initially support the prescription and delivery of home exercise programmes to patients. Physitrack and the health system are also exploring remote therapeutic monitoring.',
             dict(marketCap=192941008,currency='SEK',totalRevenue=14298542,financialCurrency='EUR'),52,65),
            ('FSport lanserar nytt tävlingsverktyg för Tippa.se och livesändningarna',
             'FSport lanserar i dag ett nytt tävlingsverktyg som gör det möjligt att arrangera tipstävlingar inom helt olika sporter. Verktyget är integrerat med Bolagets livesändningssida, så att besökare kan delta direkt på Tippa.se/live medan de tittar, och har stöd för säsongsspel.',
             dict(marketCap=3745361,currency='SEK'),55,69),
            ('Arctic Blue Beverages Signs Gin Portfolio Importer Agreement with Newly Established Importer Amica Wines & Delights in Texas, USA',
             "Arctic Blue Beverages is pleased to announce that it has entered into a gin portfolio import agreement with Amica Wines & Delights, a newly established Texas-based import company, marking an important step in expanding its presence in the United States with gin portfolio. Under the agreement, Amica Wines & Delights will import Arctic Blue Beverages's gin portfolio in the Texas market.",
             dict(marketCap=12575082,currency='SEK'),52,69)]
        for title,body,profile,old,new in cases:
            with self.subTest(title=title):
                v=self.assess(title,body,profile)
                self.assertEqual(v['analysis_version'],'4.2')
                self.assertEqual(v['base_news_score'],old)
                self.assertEqual(v['news_score'],new)
                self.assertEqual(v['catalyst_bonus'],new-old)
                self.assertEqual(v['analysis_signal'],'AVVAKTA')
                self.assertEqual(v['direction'],'Positiv')

    def test_no_bonus_for_size_alone_or_incomplete_or_conditional_news(self):
        p=dict(marketCap=4000000,currency='SEK')
        title='Example signs contract'
        body='The company has signed an agreement with a customer. The commercial terms are confidential and the parties will review the results later.'
        self.assertEqual(self.assess(title,body,p)['catalyst_bonus'],0)
        title='Example launches a new product'
        body='The company launches today a new product integrated with its website. Customers can participate directly. The product is described as a demo and no commercial outcome is established.'
        self.assertEqual(self.assess(title,body,p)['catalyst_bonus'],0)
        self.assertEqual(self.assess(title,body,p,truncated=True)['catalyst_bonus'],0)
        self.assertEqual(self.assess(title,body,p,status='unavailable')['catalyst_bonus'],0)
        title='Example signs distribution agreement'
        body='The company has signed a distribution agreement subject to approval. It will distribute products in a new territory, expanding its presence internationally.'
        self.assertEqual(self.assess(title,body,p)['catalyst_bonus'],0)



class PersistenceTests(unittest.TestCase):
    def test_conflicting_state_keeps_alerts_and_good_observations(self):
        from persist_news_state import merge_followup
        first='2026-12-11T06:00:00+00:00'
        early='2026-12-11T06:01:00+00:00'
        late='2026-12-11T06:25:00+00:00'
        entry=dict(first_seen=first,item={'id':'a'},observations={})
        local=dict(entry,pre_alert_sent=early,pre_alert_snapshot=dict(sent_at=early,text='yellow'),
                   observations={'20':dict(status='OK',checked_at=late)})
        remote=dict(entry,directional_alert_sent=late,alert_snapshot=dict(sent_at=late,text='green'),
                    observations={'20':dict(status='missing',checked_at=late),'35':dict(status='OK')})
        merged=merge_followup({'a':entry},{'a':local},{'a':remote,'b':entry})
        self.assertEqual(merged['a']['pre_alert_snapshot']['text'],'yellow')
        self.assertEqual(merged['a']['alert_snapshot']['text'],'green')
        local.update(momentum_update_sent=late,momentum_update_snapshot=dict(sent_at=late,text='update'))
        merged=merge_followup({'a':entry},{'a':local},{'a':remote,'b':entry})
        self.assertEqual(merged['a']['momentum_update_snapshot']['text'],'update')
        self.assertEqual(merged['a']['observations']['20']['status'],'OK')
        self.assertIn('35',merged['a']['observations'])
        self.assertIn('b',merged)

    def test_seen_union_and_latency_dedup(self):
        from persist_news_state import merge_file
        self.assertEqual(merge_file('news_seen.json',['a'],['a','b'],['a','c']),['a','b','c'])
        old={'event':'scan_started','scan_started':'2026-12-11T06:00:00+00:00'}
        a={'event':'scan_started','scan_started':'2026-12-11T06:05:00+00:00'}
        b={'event':'scan_started','scan_started':'2026-12-11T06:10:00+00:00'}
        self.assertEqual(merge_file('news_latency.json',[old],[old,b],[old,a]),[old,a,b])

    def test_expired_entries_not_resurrected(self):
        from persist_news_state import merge_followup
        old={'first_seen':'2026-12-01T06:00:00+00:00','item':{},'observations':{}}
        self.assertEqual(merge_followup({'old':old},{},{'old':old}),{})


if __name__ == '__main__':
    unittest.main()
