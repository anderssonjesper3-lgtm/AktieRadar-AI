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

    def test_routine(self):
        item = {'company':'Example','title':'Kallelse till extra bolagsstämma'}
        result = detailed_assessment(item,{'status':'ok','text':item['title']},{})
        self.assertEqual(result['analysis_signal'],'AVVAKTA')

    def test_framework(self):
        item = {'company':'Example','title':'Example tecknar ramavtal värt 73 MSEK'}
        result = detailed_assessment(item,{'status':'ok','text':'Ramavtal utan garanterad volym.'},{})
        self.assertEqual(result['analysis_signal'],'AVVAKTA')

if __name__ == '__main__':
    unittest.main()
