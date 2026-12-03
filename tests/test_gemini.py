import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('media', Path(__file__).resolve().parents[1] / 'tools/media_unlock.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
APP = '''<!doctype html><html><title>‎Google Gemini</title><script>WIZ_global_data={"45631641":false}</script><chat-app-orchestrator id="app-root"></chat-app-orchestrator><script src="https://gemini.gstatic.com/_/mss/boq-gemini-web-uiserver/_/js/test"></script></html>'''

class GeminiTests(unittest.TestCase):
    def result(self, body=APP, status=200, url='https://gemini.google.com/', code=0):
        return m.classify('Gemini', [dict(body=body, status=status, url=url, curl_code=code)])

    def test_current_app_without_legacy_flags(self):
        self.assertTrue(self.result().startswith('Yes (Gemini web entry only;'))

    def test_no_numeric_flag_dependency(self):
        self.assertTrue(self.result(APP.replace('"45631641":false', '')).startswith('Yes'))

    def test_explicit_region_denial_wins(self):
        self.assertTrue(self.result(APP.replace('</html>', '<p>Gemini is not available in your country</p></html>')).startswith('No'))

    def test_challenge_wins(self):
        self.assertTrue(self.result(APP + '<div>verify you are human</div>').startswith('Failed'))

    def test_http_and_network_errors(self):
        for status, code in [(403, 0), (429, 0), (500, 0), (0, 28)]:
            self.assertTrue(self.result(status=status, code=code).startswith('Failed'))

    def test_incomplete_or_generic_pages(self):
        for body in ['<html><title>Gemini</title></html>', APP.replace('<chat-app-orchestrator', '<div').replace('</chat-app-orchestrator>', '</div>'), APP.replace('https://gemini.gstatic.com/', 'https://example.org/'), '<html><title>Maintenance</title></html>', '{"error":"invalid_key"}']:
            self.assertTrue(self.result(body).startswith('Unknown'))

    def test_consent_redirect(self):
        self.assertTrue(self.result(url='https://consent.google.com/').startswith('Unknown'))

if __name__ == '__main__':
    unittest.main()
