from test_gemini import m, APP
import unittest

class RegionTests(unittest.TestCase):
    def classify(self, service, body, status=200, url=None):
        return m.classify(service, [dict(body=body,status=status,curl_code=0,url=url or ('https://gemini.google.com/' if service=='Gemini' else 'https://www.youtube.com/premium'))])

    def test_gemini_cn_does_not_claim_login_support(self):
        result=self.classify('Gemini', APP.replace('</html>', '<script>flags=[0,2,1,200,"CHN"]</script></html>'))
        self.assertIn('web entry only',result)
        self.assertIn('(Region: CN) [Suspected CN routing]',result)
        self.assertLessEqual(len(result),200)

    def test_gemini_non_cn(self):
        for code, expected in [('JPN','JP'),('HKG','HK'),('SGP','SG'),('TWN','TW')]:
            result=self.classify('Gemini',APP.replace('</html>','<script>[0,2,1,200,"'+code+'"]</script></html>'))
            self.assertIn('(Region: '+expected+') [Non-CN region signal]',result)

    def test_no_region_or_conflicting_regions(self):
        for extra in ['', '<script>[0,2,1,200,"CHN"];[0,2,1,200,"JPN"]</script>']:
            self.assertIn('CN check inconclusive',self.classify('Gemini',APP+extra))

    def test_challenge_and_external_region_not_trusted(self):
        body=APP+'<script>[0,2,1,200,"CHN"]</script>'
        self.assertIn('Region unknown',self.classify('Gemini',body,status=403))
        self.assertIn('Region unknown',self.classify('Gemini',body,url='https://consent.google.com/'))

    def test_youtube_cn_and_other_regions(self):
        for code in ['CN','HK','JP','US']:
            body='<html><body>ad-free</body><script>ytcfg.set({"INNERTUBE_CONTEXT_GL":"'+code+'"})</script></html>'
            result=self.classify('YouTube',body)
            self.assertTrue(result.startswith('No' if code=='CN' else 'Yes'))
            self.assertIn('(Region: '+code+')',result)
            self.assertIn('Suspected CN routing' if code=='CN' else 'Non-CN region signal',result)

    def test_youtube_denial_keeps_region(self):
        result=self.classify('YouTube','<html>Premium is not available in your country<script>ytcfg.set({"INNERTUBE_CONTEXT_GL":"HK"})</script></html>')
        self.assertTrue(result.startswith('No'))
        self.assertIn('(Region: HK)',result)

if __name__=='__main__':unittest.main()
