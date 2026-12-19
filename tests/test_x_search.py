"""Exercise both skills with in-memory HTTP responses and dummy keys."""

import io
import json
import os
import runpy
import sys
import tempfile
import unittest
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
MONITOR = ROOT / "twitter-monitor/scripts/twitter_monitor.py"
VIRAL = ROOT / "viral-topic/x-viral-topic/scripts/search_x_viral_topic.py"
KEYS = {"TWITTER_API_KEY": "legacy", "TWITTERAPI_IO_KEY": "old", "BLIPBIRD_API_KEY": "new"}


def response(**body):
    return io.BytesIO(json.dumps(body).encode())


class SearchTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.urlopen = stack.enter_context(patch("urllib.request.urlopen"))
        stack.enter_context(patch.dict(os.environ, KEYS, clear=True))
        self.output = Path(stack.enter_context(tempfile.TemporaryDirectory())) / "out.json"

    def cli(self, script, *args, code=0):
        stdout, stderr = io.StringIO(), io.StringIO()
        defaults = ["--accounts", "sam", "--output", str(self.output)] if script == MONITOR else ["--query", "AI"]
        with patch.object(sys, "argv", [str(script), *defaults, *args]), redirect_stdout(stdout), redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as stop:
                runpy.run_path(str(script), run_name="__main__")
        self.assertEqual(stop.exception.code, code, stderr.getvalue())
        return stderr.getvalue() if code else stdout.getvalue()

    def request(self, index, host, key):
        req = self.urlopen.call_args_list[index].args[0]
        url = urlsplit(req.full_url)
        self.assertEqual((url.scheme, url.netloc, url.path), ("https", host, "/twitter/tweet/advanced_search"))
        self.assertEqual(req.get_header("X-api-key"), key)
        return parse_qs(url.query)

    def test_monitor_paginates_and_deduplicates(self):
        self.urlopen.side_effect = [
            response(tweets=[{"id": "1"}], has_next_page=True, next_cursor="q+/="),
            response(tweets=[{"id": "1"}, {"id": "2"}]),
        ]
        self.cli(MONITOR, "--provider", "blipbird", "--pages", "2", "--page-delay", "0")
        params = {"query": ["from:sam"], "queryType": ["Latest"]}
        self.assertEqual(self.request(0, "api.blipbird.com", "new"), params)
        self.assertEqual(self.request(1, "api.blipbird.com", "new"), dict(params, cursor=["q+/="]))
        self.assertEqual([row["推文ID"] for row in json.loads(self.output.read_text())], ["1", "2"])

    def test_viral_labels_both_queries_and_reports_api_errors(self):
        self.urlopen.side_effect = [response(tweets=[]), response(status="error", message="no credits")]
        data = json.loads(self.cli(VIRAL, "--provider", "blipbird"))
        for index, kind in enumerate(("Top", "Latest")):
            params = self.request(index, "api.blipbird.com", "new")
            self.assertEqual(params, {"query": ["AI"], "queryType": [kind]})
            self.assertEqual(data["source_status"][index]["source"], "blipbird")
        self.assertEqual([s["ok"] for s in data["source_status"]], [True, False])

    def test_no_legacy_key_fallback(self):
        del os.environ["BLIPBIRD_API_KEY"]
        for script in (MONITOR, VIRAL):
            self.assertIn("BLIPBIRD_API_KEY", self.cli(script, "--provider", "blipbird", code=2))
        self.urlopen.assert_not_called()

    def test_explicit_legacy_key_cannot_switch_hosts(self):
        for script in (MONITOR, VIRAL):
            self.assertIn("--api-key", self.cli(script, "--api-key", "legacy", "--provider", "blipbird", code=2))
        self.urlopen.assert_not_called()

    def test_existing_commands_keep_their_host_and_precedence(self):
        self.urlopen.side_effect = [response(tweets=[]) for _ in range(3)]
        self.cli(MONITOR)
        self.cli(VIRAL)
        for index, key in enumerate(("legacy", "old", "old")):
            self.request(index, "api.twitterapi.io", key)

    def test_discontinued_service_does_not_retry_or_fallback(self):
        self.urlopen.side_effect = HTTPError("", 410, "Gone", {}, response(code="service_discontinued"))
        self.assertIn("410", self.cli(MONITOR, code=1))
        self.assertEqual(self.urlopen.call_count, 1)
        self.assertFalse(self.output.exists())

    def test_error_envelope_does_not_write_an_empty_report(self):
        self.urlopen.return_value = response(status="error", message="no credits")
        self.assertIn("blipbird", self.cli(MONITOR, "--provider", "blipbird", code=1))
        self.assertFalse(self.output.exists())

    def test_offline_modes_do_not_require_keys_or_reveal_them(self):
        os.environ["BLIPBIRD_API_KEY"] = "sensitive-value"
        self.assertNotIn("sensitive-value", self.cli(VIRAL, "--provider", "blipbird", "--dry-run"))
        os.environ.clear()
        self.output.write_text("[]")
        data = json.loads(self.cli(VIRAL, "--provider", "blipbird", "--input-json", str(self.output)))
        self.assertEqual(data["source_status"][0]["source"], "input_json")
        self.urlopen.assert_not_called()
