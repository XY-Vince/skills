"""Offline contract tests for the macro client; never contact the service."""

import importlib.util
import io
import json
import os
import socket
import ssl
import sys
import unittest
import urllib.error
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path
from unittest import mock


SCRIPT = Path(__file__).resolve().parents[1] / "macro_latest.py"
SPEC = importlib.util.spec_from_file_location("macro_latest_tested", SCRIPT)
macro = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(macro)

PRICE = "att_00000042"
CREDIT = "att_00000045"
REFERENCE_DATE = date(2026, 11, 22)


class Response:
    def __init__(self, data, status=200):
        self.data = data
        self.status = status

    def read(self):
        return self.data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def indicator(sec_id, trade_date="2026-11-20"):
    return {
        "secId": sec_id,
        "tradeDate": trade_date,
        "value": 0.25,
        "state": "上升",
        "stateChange": "维持",
    }


class MacroQueryTests(unittest.TestCase):
    def setUp(self):
        # Any accidental real socket connection fails even if a mock is omitted.
        self.socket_guard = mock.patch.object(
            socket.socket, "connect", side_effect=AssertionError("network disabled")
        )
        self.socket_guard.start()
        self.addCleanup(self.socket_guard.stop)

    def query(self, payload=None, ids=None, raw=None, error=None):
        if raw is None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        with mock.patch.object(
            macro.urllib.request, "urlopen",
            return_value=Response(raw), side_effect=error,
        ) as urlopen, redirect_stdout(io.StringIO()) as out:
            code = macro.do_query(
                "https://example.invalid", "test-key", ids or [PRICE],
                query_date=REFERENCE_DATE,
            )
        return code, out.getvalue(), urlopen

    def test_complete_prints_dates_and_fields(self):
        payload = {"success": True, "data": [indicator(PRICE), indicator(CREDIT)]}
        code, output, _ = self.query(payload, [PRICE, CREDIT])
        self.assertEqual(code, 0)
        self.assertIn("status: COMPLETE", output)
        self.assertIn("queryDate: 2026-11-22 (UTC)", output)
        self.assertIn("tradeDate: 2026-11-20", output)
        self.assertIn("ageDays: 2", output)
        self.assertEqual(output.count("freshness: unknown_frequency"), 2)
        self.assertIn("中国-物价", output)
        self.assertIn("中国-信用环境", output)

    def test_duplicate_requests_are_deduplicated_before_network(self):
        payload = {"success": True, "data": [indicator(PRICE), indicator(CREDIT)]}
        code, output, urlopen = self.query(payload, [PRICE, CREDIT, PRICE])
        sent = json.loads(urlopen.call_args.kwargs["data"].decode("utf-8"))
        self.assertEqual(sent["sec_ids"], [PRICE, CREDIT])
        self.assertEqual(output.count(f"({PRICE})"), 1)
        self.assertEqual(code, 0)
        self.assertIn("status: COMPLETE", output)

    def test_name_and_id_resolve_to_one_request(self):
        ids, _ = macro.resolve_args(["中国-物价", PRICE, "中国-信用环境"])
        self.assertEqual(ids, [PRICE, CREDIT])

    def test_partial_reports_missing_id_and_name(self):
        payload = {"success": True, "data": [indicator(PRICE)]}
        code, output, _ = self.query(payload, [PRICE, CREDIT])
        self.assertEqual(code, 5)
        self.assertIn("status: PARTIAL", output)
        self.assertIn(f"{CREDIT}  中国-信用环境", output)
        self.assertIn("freshness: unknown_frequency", output)

    def test_unknown_missing_id_is_printed(self):
        payload = {"success": True, "data": [indicator(PRICE)]}
        code, output, _ = self.query(payload, [PRICE, "att_missing"])
        self.assertEqual(code, 5)
        self.assertIn("att_missing  未知名称", output)

    def test_empty_or_only_unrequested_results_fail(self):
        for data in ([], [indicator("att_unrequested")]):
            with self.subTest(data=data):
                code, output, _ = self.query({"success": True, "data": data}, [PRICE, CREDIT])
                self.assertEqual(code, 4)
                self.assertIn("status: FAILED", output)
                self.assertIn(PRICE, output)
                self.assertIn(CREDIT, output)

    def test_business_error_in_http_200_fails(self):
        payload = {"success": False, "error": {"code": "INTERNAL_ERROR", "message": "sample"}}
        code, output, _ = self.query(payload)
        self.assertEqual(code, 4)
        self.assertIn("INTERNAL_ERROR: sample", output)
        self.assertIn("status: FAILED", output)

    def test_invalid_json_and_utf8_fail(self):
        for raw in (b"{truncated", b"\xff"):
            with self.subTest(raw=raw):
                code, output, _ = self.query(raw=raw)
                self.assertEqual(code, 4)
                self.assertIn("INVALID_JSON", output)
                self.assertIn("status: FAILED", output)

    def test_malformed_response_fails(self):
        for payload in (
            [], None, {"success": True}, {"success": True, "data": {}},
            {"data": [indicator(PRICE)]},
            {"success": None, "data": [indicator(PRICE)]},
            {"success": "true", "data": [indicator(PRICE)]},
        ):
            with self.subTest(payload=payload):
                code, output, _ = self.query(payload)
                self.assertEqual(code, 4)
                self.assertIn("status: FAILED", output)

    def test_duplicate_response_is_not_silently_selected(self):
        payload = {"success": True, "data": [indicator(PRICE), indicator(PRICE)]}
        code, output, _ = self.query(payload)
        self.assertEqual(code, 4)
        self.assertIn("重复 secId", output)
        self.assertIn("status: FAILED", output)

    def test_http_errors_are_reported_before_urlerror(self):
        for status in (401, 429, 500):
            with self.subTest(status=status):
                error = urllib.error.HTTPError(
                    "https://example.invalid", status, "error", {},
                    io.BytesIO(b'{"message":"server error"}'),
                )
                code, output, _ = self.query(error=error)
                self.assertEqual(code, 4)
                self.assertIn(str(status), output)
                self.assertIn("status: FAILED", output)

    def test_ssl_timeout_and_network_errors_degrade_safely(self):
        cases = (
            (urllib.error.URLError(ssl.SSLError("certificate")), "SSL_ERROR"),
            (ssl.SSLError("certificate"), "SSL_ERROR"),
            (urllib.error.URLError(socket.timeout("timeout")), "TIMEOUT"),
            (TimeoutError("timeout"), "TIMEOUT"),
            (urllib.error.URLError("unreachable"), "NETWORK_ERROR"),
            (ConnectionResetError("reset"), "NETWORK_ERROR"),
        )
        for error, expected in cases:
            with self.subTest(expected=expected, error=type(error).__name__):
                code, output, _ = self.query(error=error)
                self.assertEqual(code, 4)
                self.assertIn(expected, output)
                self.assertIn("status: FAILED", output)
                self.assertIn("官方一手来源", output)
                if expected == "SSL_ERROR":
                    self.assertIn("SSL_CERT_FILE", output)

    def test_date_boundaries_and_unknown_frequency(self):
        cases = (
            ("2026-11-20", "ageDays: 2"),
            (None, "ageDays: unknown (missing)"),
            ("", "ageDays: unknown (missing)"),
            ("2026-02-30", "ageDays: unknown (invalid)"),
            ("20261120", "ageDays: unknown (invalid)"),
            ("2026-11-23", "ageDays: -1 (future_or_timezone_ahead)"),
        )
        for trade_date, expected in cases:
            with self.subTest(trade_date=trade_date):
                payload = {"success": True, "data": [indicator(PRICE, trade_date)]}
                code, output, _ = self.query(payload)
                self.assertEqual(code, 0)
                self.assertIn(expected, output)
                self.assertIn("freshness: unknown_frequency", output)
                self.assertNotIn("STALE", output)

    def test_health_checks_business_failure(self):
        response = Response(b'{"success":false,"error":{"code":"BAD","message":"health"}}')
        with mock.patch.object(macro.urllib.request, "urlopen", return_value=response):
            with redirect_stdout(io.StringIO()) as out:
                code = macro.do_health("https://example.invalid", "test-key")
        self.assertEqual(code, 4)
        self.assertIn("BAD: health", out.getvalue())
        self.assertIn("status: FAILED", out.getvalue())

    def test_health_requires_a_success_flag(self):
        response = Response(b'{"data":{"status":"healthy"}}')
        with mock.patch.object(macro.urllib.request, "urlopen", return_value=response):
            with redirect_stdout(io.StringIO()) as out:
                code = macro.do_health("https://example.invalid", "test-key")
        self.assertEqual(code, 4)
        self.assertIn("success", out.getvalue())
        self.assertIn("status: FAILED", out.getvalue())

    def test_invalid_base_is_reported_without_network(self):
        with redirect_stdout(io.StringIO()) as out:
            code = macro.do_query("invalid-base", "test-key", [PRICE], REFERENCE_DATE)
        self.assertEqual(code, 4)
        self.assertIn("INVALID_REQUEST", out.getvalue())
        self.assertIn("status: FAILED", out.getvalue())

    def test_health_raw_preserves_json_output(self):
        payload = {"success": True, "data": {"status": "healthy"}}
        response = Response(json.dumps(payload).encode("utf-8"))
        with mock.patch.object(macro.urllib.request, "urlopen", return_value=response):
            with redirect_stdout(io.StringIO()) as out:
                code = macro.do_health("https://example.invalid", "test-key", raw=True)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue()), payload)

    def test_cli_propagates_partial_exit_code(self):
        payload = {"success": True, "data": [indicator(PRICE)]}
        response = Response(json.dumps(payload).encode("utf-8"))
        with mock.patch.object(macro.urllib.request, "urlopen", return_value=response):
            with mock.patch.object(sys, "argv", ["macro_latest.py", PRICE, CREDIT]):
                with redirect_stdout(io.StringIO()) as out:
                    code = macro.main()
        self.assertEqual(code, 5)
        self.assertIn("status: PARTIAL", out.getvalue())


class SSLContextTests(unittest.TestCase):
    def test_ssl_cert_file_is_loaded_with_verification_enabled(self):
        default = ssl.get_default_verify_paths()
        candidates = [
            default.cafile,
            "/etc/ssl/cert.pem",
            "/etc/ssl/certs/ca-certificates.crt",
        ]
        bundle = next((p for p in candidates if p and Path(p).is_file()), None)
        if not bundle:
            self.skipTest("no local CA bundle available for SSL_CERT_FILE test")
        with mock.patch.dict(os.environ, {"SSL_CERT_FILE": bundle}):
            paths = ssl.get_default_verify_paths()
            context = ssl.create_default_context()
        self.assertEqual(Path(paths.cafile).resolve(), Path(bundle).resolve())
        self.assertGreater(context.cert_store_stats()["x509_ca"], 0)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)


if __name__ == "__main__":
    unittest.main()
