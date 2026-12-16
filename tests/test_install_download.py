"""The install smoke's download: a 5xx from GitHub's release downloads is retried, anything else fails at once.

Owns: the retry rule of install_smoke.download.
Fails if: a GitHub 504 fails the install run again, or a 404 is retried and hides a wrong URL.
"""
import io
from pathlib import Path
import sys
import unittest
from unittest import mock
import urllib.error

sys.path.insert(0, str(Path(__file__).resolve().parent))
import install_smoke  # noqa: E402


class DownloadTests(unittest.TestCase):
    def http_error(self, code):
        error = urllib.error.HTTPError('https://example.invalid/f', code, 'x', {}, io.BytesIO())
        self.addCleanup(error.close)
        return error

    def run_download(self, effects):
        with mock.patch.object(install_smoke.urllib.request, 'urlretrieve', side_effect=effects) as fetch, \
                mock.patch.object(install_smoke, 'notice'), mock.patch.object(install_smoke.time, 'sleep'):
            try:
                install_smoke.download('https://example.invalid/f', 'f')
            finally:
                self.calls = fetch.call_count

    def test_a_gateway_timeout_is_retried_until_the_download_comes(self):
        self.run_download([self.http_error(504), self.http_error(500), ('f', None)])
        self.assertEqual(self.calls, 3)

    def test_a_dropped_connection_is_retried(self):
        self.run_download([urllib.error.URLError('reset'), ('f', None)])
        self.assertEqual(self.calls, 2)

    def test_three_server_errors_fail_the_smoke(self):
        with self.assertRaises(urllib.error.HTTPError):
            self.run_download([self.http_error(504)] * 3)
        self.assertEqual(self.calls, 3)

    def test_a_missing_file_fails_at_once(self):
        with self.assertRaises(urllib.error.HTTPError):
            self.run_download([self.http_error(404)])
        self.assertEqual(self.calls, 1)


if __name__ == '__main__':
    unittest.main()
