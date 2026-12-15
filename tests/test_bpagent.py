"""CLI/HTTP contract checks; uses only a local fake gateway, never a portal."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer


CLIENT = Path(__file__).resolve().parents[1] / "scripts" / "bpagent.py"
CURRENT_HASH = "a" * 64
SAVED_HASH = "b" * 64


class GatewayHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.respond()

    def do_POST(self):
        self.respond()

    def respond(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self.server.requests.append({
            "method": self.command,
            "path": self.path,
            "headers": {key.lower(): value for key, value in self.headers.items()},
            "body": json.loads(raw) if raw else None,
        })
        if self.path.endswith("/restore") and not self.headers.get("If-Match"):
            status, payload = 428, {"error": {"code": "PRECONDITION_REQUIRED", "message": "If-Match required"}}
        elif self.server.responses:
            status, payload = self.server.responses.pop(0)
        else:
            status, payload = 500, {"error": {"code": "UNEXPECTED_REQUEST"}}
        data = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class RestoreContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), GatewayHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def setUp(self):
        self.server.requests = []
        self.server.responses = []

    def run_client(self, *args):
        env = dict(os.environ)
        env["BPAGENT_URL"] = f"http://127.0.0.1:{self.server.server_port}/gateway.php"
        env["BPAGENT_TOKEN"] = "local-contract-test-only"
        env.pop("BPAGENT_INSECURE", None)
        return subprocess.run([sys.executable, str(CLIENT), *args], env=env,
                              capture_output=True, text=True, encoding="utf-8", timeout=15)

    def restore(self, *args):
        return self.run_client("restore", "42", "--version=7", *args)

    def test_restore_fetches_metadata_and_sends_current_hash(self):
        self.server.responses = [(200, {"hash": CURRENT_HASH}), (200, {"restored_from": 7})]
        result = self.restore()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["restored_from"], 7)
        self.assertEqual(len(self.server.requests), 2)
        read, write = self.server.requests
        self.assertEqual((read["method"], read["path"]), ("GET", "/gateway.php/templates/42?include="))
        self.assertEqual((write["method"], write["path"]), ("POST", "/gateway.php/templates/42/restore"))
        self.assertEqual(write["headers"]["if-match"], CURRENT_HASH)
        self.assertEqual(write["body"], {"version_id": 7})

    def test_explicit_hash_is_sent_without_reading_a_new_one(self):
        self.server.responses = [(200, {"restored_from": 7})]
        result = self.restore(f"--hash={SAVED_HASH}")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.server.requests), 1)
        self.assertEqual(self.server.requests[0]["headers"]["if-match"], SAVED_HASH)

    def test_force_is_json_boolean_and_keeps_if_match(self):
        self.server.responses = [(200, {"restored_from": 7})]
        result = self.restore(f"--hash={SAVED_HASH}", "--force")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.server.requests), 1)
        self.assertEqual(self.server.requests[0]["headers"]["if-match"], SAVED_HASH)
        self.assertIs(self.server.requests[0]["body"]["force"], True)

    def test_conflict_after_read_is_not_retried(self):
        self.server.responses = [(200, {"hash": CURRENT_HASH}), (409, {"error": {"code": "CONFLICT"}})]
        result = self.restore()
        self.assertEqual(result.returncode, 1)
        self.assertIn("409 CONFLICT", result.stderr)
        self.assertEqual(len(self.server.requests), 2)
        self.assertEqual(self.server.requests[1]["headers"]["if-match"], CURRENT_HASH)

    def test_explicit_stale_hash_is_not_replaced(self):
        self.server.responses = [(409, {"error": {"code": "CONFLICT"}})]
        result = self.restore(f"--hash={SAVED_HASH}")
        self.assertEqual(result.returncode, 1)
        self.assertIn("409 CONFLICT", result.stderr)
        self.assertEqual(len(self.server.requests), 1)
        self.assertEqual(self.server.requests[0]["headers"]["if-match"], SAVED_HASH)

    def test_missing_hash_never_writes(self):
        self.server.responses = [(200, {})]
        result = self.restore()
        self.assertEqual(result.returncode, 1)
        self.assertIn("hash", result.stderr)
        self.assertEqual([request["method"] for request in self.server.requests], ["GET"])

    def test_invalid_hash_never_writes(self):
        for value in (None, "", " ", False, 123, [CURRENT_HASH], {"hash": CURRENT_HASH}):
            with self.subTest(hash=value):
                self.setUp()
                self.server.responses = [(200, {"hash": value})]
                result = self.restore()
                self.assertEqual(result.returncode, 1)
                self.assertIn("hash", result.stderr)
                self.assertEqual([request["method"] for request in self.server.requests], ["GET"])

    def test_explicit_empty_hash_does_not_fetch_a_replacement(self):
        for value in ("", " "):
            with self.subTest(hash=value):
                self.setUp()
                result = self.restore(f"--hash={value}")
                self.assertEqual(result.returncode, 1)
                self.assertIn("hash", result.stderr)
                self.assertEqual(self.server.requests, [])

    def test_metadata_read_failure_never_writes(self):
        self.server.responses = [(403, {"error": {"code": "SCOPE_DENIED"}})]
        result = self.restore()
        self.assertEqual(result.returncode, 1)
        self.assertIn("403 SCOPE_DENIED", result.stderr)
        self.assertEqual([request["method"] for request in self.server.requests], ["GET"])

    def test_428_is_reported_without_retry(self):
        self.server.responses = [(428, {"error": {"code": "PRECONDITION_REQUIRED"}})]
        result = self.restore(f"--hash={SAVED_HASH}")
        self.assertEqual(result.returncode, 1)
        self.assertIn("428 PRECONDITION_REQUIRED", result.stderr)
        self.assertEqual(len(self.server.requests), 1)

    def test_validation_error_does_not_enable_force(self):
        self.server.responses = [(422, {"error": {"code": "VALIDATION_FAILED"}})]
        result = self.restore(f"--hash={SAVED_HASH}")
        self.assertEqual(result.returncode, 1)
        self.assertIn("422 VALIDATION_FAILED", result.stderr)
        self.assertEqual(len(self.server.requests), 1)
        self.assertNotIn("force", self.server.requests[0]["body"])

    def test_put_preserves_if_match_and_method_override(self):
        self.server.responses = [(200, {"hash": CURRENT_HASH}), (200, {"version_id": 7})]
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "template.json"
            source.write_text(json.dumps({"hash": CURRENT_HASH, "variables": {}}), encoding="utf-8")
            result = self.run_client("put", "42", f"--file={source}", "--comment=contract test")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.server.requests), 2)
        write = self.server.requests[1]
        self.assertEqual(write["method"], "POST")
        self.assertEqual(write["headers"]["x-http-method-override"], "PUT")
        self.assertEqual(write["headers"]["if-match"], CURRENT_HASH)
        self.assertEqual(write["body"], {"variables": {}, "comment": "contract test"})

    def test_graph_reads_metadata_then_exact_route_with_bearer(self):
        graph = {"id": 42, "hash": CURRENT_HASH, "blocks": [{"id": "a"}],
                 "connections": [], "template_blocks": []}
        self.server.responses = [(200, {"dialect": {"node_count": 1}}), (200, graph)]
        result = self.run_client("graph", "42")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), graph)
        self.assertEqual([r["path"] for r in self.server.requests],
                         ["/gateway.php/templates/42?include=", "/gateway.php/templates/42/graph"])
        for request in self.server.requests:
            self.assertEqual(request["method"], "GET")
            self.assertEqual(request["headers"]["authorization"], "Bearer local-contract-test-only")
            self.assertIsNone(request["body"])

    def test_graph_large_or_unknown_metadata_is_not_downloaded_without_force(self):
        for metadata in ({"dialect": {"node_count": 151}}, {}):
            with self.subTest(metadata=metadata):
                self.setUp()
                self.server.responses = [(200, metadata)]
                result = self.run_client("graph", "42")
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(len(self.server.requests), 1)

    def test_graph_summary_reports_counts_without_block_content(self):
        self.server.responses = [(200, {"id": 42, "hash": CURRENT_HASH,
            "blocks": [{"secret": "example"}], "connections": [1, 2], "template_blocks": []})]
        result = self.run_client("graph", "42", "--summary")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"id": 42, "hash": CURRENT_HASH,
                         "blocks": 1, "connections": 2, "template_blocks": 0})
        self.assertNotIn("example", result.stdout)
        self.assertEqual(self.server.requests[0]["path"], "/gateway.php/templates/42/graph")

    def test_graph_api_errors_are_reported_without_retry(self):
        for status, code in ((422, "CLASSIC_TEMPLATE"), (503, "DESIGNER_UNAVAILABLE")):
            with self.subTest(status=status):
                self.setUp()
                self.server.responses = [(status, {"error": {"code": code}})]
                result = self.run_client("graph", "42", "--summary")
                self.assertEqual(result.returncode, 1)
                self.assertIn(str(status), result.stderr)
                self.assertEqual(len(self.server.requests), 1)


if __name__ == "__main__":
    unittest.main()
