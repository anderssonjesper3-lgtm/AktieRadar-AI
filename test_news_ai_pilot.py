import unittest
from datetime import datetime, timezone, timedelta
from news_ai_pilot import run_news_pilot, score_news, explain_news, candidate_kind, news_candidate_kind, update_paper_journal, smart_exit, simulated_result

class NewsPilotTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_interesting_verified_issuer_fetches_quotes(self):
        now = datetime(2026, 1, 5, 12, tzinfo=timezone.utc)
        config = {'companies': [
            {'name':'Testbolag', 'aliases':['Testbolag'], 'segment':'Mid Cap',
             'segment_verified':True, 'feeds':['https://example.invalid/rss']},
            {'name':'Other', 'aliases':['Other'], 'segment':'Small Cap',
             'segment_verified':False, 'feeds':['https://example.invalid/other']}
        ]}
        rss = b"""<rss><channel>
        <item><title>Testbolag receives order</title><link>https://example.invalid/1</link><pubDate>Mon, 05 Jan 2026 11:00:00 GMT</pubDate></item>
        <item><title>Testbolag annual meeting</title><link>https://example.invalid/2</link><pubDate>Mon, 05 Jan 2026 11:00:00 GMT</pubDate></item>
        <item><title>Testbolag receives order</title><link>https://example.invalid/3</link><pubDate>Mon, 05 Jan 2026 11:00:00 GMT</pubDate></item>
        </channel></rss>"""
        calls = []
        async def quote(company, now):
            calls.append(company['name'])
            return {'candles':[], 'error':'test fixture: no quotes'}
        result = await run_news_pilot(config, now, fetch=lambda url:rss, quote=quote)
        async def broken_quote(company, now):
            raise TimeoutError('fixture')
        failed = await run_news_pilot(config, now, fetch=lambda url:rss, quote=broken_quote)
        self.assertEqual(len(failed['candidates']), 1)
        self.assertEqual(failed['candidates'][0]['kind'], 'NYHET-VAKTA')
        self.assertEqual(failed['candidates'][0]['quote']['error'], 'TimeoutError')
        self.assertEqual(result['eligible_count'], 1)
        self.assertEqual(len(result['candidates']), 1)
        self.assertEqual(calls, ['Testbolag'])
        self.assertEqual(result['candidates'][0]['kind'], 'NYHET-VAKTA')

    def test_economic_explanation(self):
        case, risk = explain_news({'title':'Testbolag receives order'}, 70)
        self.assertIn('intäkter', case)
        self.assertIn('ordervärde', risk)

    def test_exit_and_costs(self):
        self.assertEqual(smart_exit(100, 105, 105), 'BEHÅLL')
        self.assertEqual(smart_exit(100, 105, 103), 'SMART EXIT')
        self.assertEqual(smart_exit(100, 100, 98), 'STOPP')
        self.assertEqual(simulated_result(100, 105, 10, 5)['net_sek'], 40)

    def test_delayed_gate(self):
        q = {'candles':[{}], 'signal':{'kind':'KÖP-KANDIDAT'}, 'last_candle_age_minutes':15}
        self.assertEqual(candidate_kind(q), 'KÖP-KANDIDAT (FÖRDRÖJD)')
        q['last_candle_age_minutes'] = 30
        self.assertEqual(candidate_kind(q), 'NYHET-VAKTA')

    def test_no_pre_news_paper_entry(self):
        published = datetime(2026, 1, 5, 12, 2, tzinfo=timezone.utc)
        q = {'candles':[{'time':published-timedelta(minutes=2), 'close':100}],
             'signal':{'kind':'KÖP-KANDIDAT'}, 'last_candle_age_minutes':15}
        item = {'company':'Test', 'id':'test', 'published':published,
                'kind':'KÖP-KANDIDAT (FÖRDRÖJD)', 'quote':q}
        journal = {}
        self.assertEqual(news_candidate_kind(q, published), 'NYHET-VAKTA')
        self.assertEqual(update_paper_journal(journal, [item], {}), [])
        q['candles'][0]['time'] = published + timedelta(minutes=3)
        self.assertEqual(news_candidate_kind(q, published), item['kind'])
        self.assertEqual(len(update_paper_journal(journal, [item], {})), 1)

    def test_risk_overrides_positive(self):
        self.assertEqual(score_news({'title':'Receives order', 'description':'letter of intent'})[0],0)


class NewsOnlyTests(unittest.TestCase):
    def test_impact_directions(self):
        from news_ai_pilot import assess_impact
        for title, direction in [('Bolaget erhåller order', 'Positiv'),
                                 ('Bolaget sänker prognosen', 'Negativ'),
                                 ('Bolaget genomför nyemission', 'Blandad'),
                                 ('Bolaget tecknar avsiktsförklaring', 'Osäker'),
                                 ('Årsstämma', 'Oklar')]:
            self.assertEqual(assess_impact({'title': title})['direction'], direction)

    def test_no_price_requests(self):
        from news_ai_pilot import run_news_only
        from unittest.mock import patch
        with patch('news_ai_pilot.analyze_company', side_effect=AssertionError('Unexpected price request')):
            result = run_news_only({'companies': []})
        self.assertEqual(result['quote_count'], 0)
        self.assertEqual(result['items'], [])


if __name__ == '__main__':
    unittest.main()


class SharedNewsTests(unittest.TestCase):
    def test_shared_cision_single_fetch_and_impact(self):
        from news_ai_pilot import run_news_only
        url = 'https://news.cision.com/'
        html = '<html><a href="/ovzon/r/contract,c123">Ovzon awarded contract Wed, Nov 25, 2026 09:05 CET Contract value disclosed</a></html>'
        calls = []
        def fetch(link):
            calls.append(link)
            return html.encode()
        config = {'shared_feeds': [url], 'companies': [
            {'name': 'Ovzon', 'aliases': ['Ovzon'], 'segment': 'Mid Cap', 'segment_verified': True},
            {'name': 'MilDef', 'aliases': ['MilDef'], 'segment': 'Mid Cap', 'segment_verified': True}]}
        result = run_news_only(config, now=datetime(2026,11,25,10,tzinfo=timezone.utc), fetch=fetch)
        self.assertEqual(calls, [url])
        self.assertEqual(len(result['items']), 1)
        self.assertEqual(result['items'][0]['company'], 'Ovzon')
        # A fixture without full article text must not become a directional alert.
        self.assertEqual(result['items'][0]['direction'], 'Osäker')
        self.assertNotEqual(result['items'][0].get('analysis_signal'), 'VAKTA')
        self.assertEqual(result['quote_count'], 0)


class ScheduleTests(unittest.TestCase):
    def test_intervals(self):
        from news_monitor import interval_minutes, scheduled_due
        from zoneinfo import ZoneInfo
        tz = ZoneInfo('Europe/Stockholm')
        for month in (1, 7):
            for hour, minute, expected in [(6,59,5),(7,0,5),(9,29,5),(9,30,5),(16,29,5),(16,30,5),(18,0,5),(9,2,5)]:
                stamp = datetime(2026,month,15,hour,minute,tzinfo=tz).astimezone(timezone.utc)
                self.assertEqual(interval_minutes(stamp), expected)
                self.assertEqual(scheduled_due(stamp), minute % expected == 2)


class CompanyContextTests(unittest.TestCase):
    def test_order_comparison(self):
        from company_context import order_comparison
        item = {'title':'Bolaget får order på 100 MSEK'}
        profile = {'totalRevenue':250000000,'financialCurrency':'SEK'}
        self.assertEqual(order_comparison(item,profile)['revenue_ratio_pct'],40)
        self.assertIsNone(order_comparison(item,dict(profile,financialCurrency='USD')))
        self.assertIsNone(order_comparison(item,{}))



class CollectionRegressionTests(unittest.TestCase):
    def test_mfn_row_dates_and_issuer_links(self):
        from news_scanner import extract_items, classify_news
        html = """<html><body>
        <div><span>2026-12-04</span><span>16:50:00</span>
        <a href="/all/a/white-pearl">White Pearl Technology Group</a>
        <a href="/a/white-pearl/wptg-secures-contract">WPTG secures three-year contract valued at SEK 71 million</a></div>
        <div><span>2026-12-04 15:20:00</span>
        <a href="/all/a/ortivus">Ortivus</a>
        <a href="/a/ortivus/contract-dalarna">Ortivus awarded contract by Region Dalarna</a></div>
        <div><span>2026-12-04 16:00:00</span>
        <a href="/all/a/byggmastare-anders-j-ahlstrom-holding">Byggmästare Anders J Ahlström Holding</a>
        <a href="/a/byggmastare-anders-j-ahlstrom-holding/aterkop">Byggmästaren aktiverar nytt återköpsprogram</a></div>
        </body></html>"""
        items = extract_items(html, 'https://mfn.se/all')
        self.assertEqual(len(items), 3)
        self.assertEqual(items[0]['date'], datetime(2026,12,4,15,50,tzinfo=timezone.utc))
        self.assertEqual(items[1]['date'], datetime(2026,12,4,14,20,tzinfo=timezone.utc))
        self.assertTrue(all(i['publication_precision'] == 'exact' for i in items))
        now = datetime(2026,12,5,8,6,tzinfo=timezone.utc)
        self.assertIsNotNone(classify_news(items[0], {'name':'White Pearl Technology','aliases':['White Pearl Technology']}, now))
        self.assertIsNotNone(classify_news(items[2], {'name':'Byggmästare A J Ahlström','aliases':['Byggmästare Anders J Ahlström']}, now))

    def test_mfn_does_not_inherit_previous_row_time(self):
        from news_scanner import extract_items
        html = """<html><span>2026-12-04 15:20:00</span>
        <a href="/a/ortivus/contract">Ortivus awarded contract</a>
        <a href="/a/calviks/acquisition">Calviks completes acquisition</a></html>"""
        items = extract_items(html, 'https://mfn.se/all')
        self.assertIsNone(items[1]['date'])

    def test_swedish_cision_and_wrong_issuer(self):
        from news_scanner import extract_items, classify_news
        html = """<html><a href="/se/ovzon/r/order,c123">Ovzon får order fre, dec 04, 2026 15:20 CET</a>
        <a href="/se/other/r/traction,c456">Other gains traction fre, dec 04, 2026 15:22 CET</a>
        <a href="/se/ovzon/r/report,c789">Ovzon delårsrapport tor, okt 29, 2026 08:00 CET</a></html>"""
        items = extract_items(html, 'https://news.cision.com/se')
        self.assertEqual(len(items), 3)
        self.assertEqual(items[0]['date'], datetime(2026,12,4,14,20,tzinfo=timezone.utc))
        self.assertEqual(items[2]['date'], datetime(2026,10,29,7,0,tzinfo=timezone.utc))
        now = datetime(2026,12,4,15,0,tzinfo=timezone.utc)
        self.assertIsNotNone(classify_news(items[0], {'name':'Ovzon','aliases':['Ovzon']}, now))
        self.assertIsNone(classify_news(items[1], {'name':'Traction','aliases':['Traction']}, now))

    def test_empty_individual_feed_is_warning(self):
        from news_scanner import scan_detailed
        config = {'companies':[{'name':'Ovzon','aliases':['Ovzon'],'feeds':['https://example.invalid/press']}]}
        _, _, diagnostics = scan_detailed(config, fetch=lambda _: '<html></html>')
        self.assertEqual(diagnostics[0]['status'], 'VARNING')
        self.assertEqual(diagnostics[0]['raw_items'], 0)

    def test_empty_shared_feed_is_failure(self):
        from news_scanner import scan_detailed
        config = {'companies':[], 'shared_feeds':['https://mfn.se/all']}
        _, failures, diagnostics = scan_detailed(config, fetch=lambda _: '<html></html>')
        self.assertTrue(failures)
        self.assertEqual(diagnostics[0]['status'], 'FEL')
