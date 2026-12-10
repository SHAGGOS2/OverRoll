"""AppSec regressions that run with the Python standard library (no Qt)."""

import concurrent.futures
import http.client
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from source.owrp.local_helper import LocalHelper, MAX_REQUEST_BYTES, _SameOriginRedirect
from source.owrp.profile_validation import MAX_PROFILE_BYTES, clean_keys, clean_name, profile_rows, read_profile_file


class ProfileValidationTests(unittest.TestCase):
    def test_nested_types_are_checked_and_sensitive_fields_dropped(self):
        for value in (None, 8, "heroes", [], {"main": 7}, {"main": {"admin": True}}):
            rows = profile_rows({"profiles": [{"id": "safe", "name": "Javo 2", "games": {"overwatch": {"heroes": value}}, "role": "admin"}]})
            self.assertEqual(rows[0]["heroes"], dict.fromkeys(("main", "played", "practice", "avoid"), []))
            self.assertNotIn("role", rows[0])
        self.assertEqual(profile_rows({"profiles": 3}), [])
        self.assertEqual(profile_rows([]), [])

    def test_names_ids_and_collections_are_bounded(self):
        self.assertEqual(clean_name("  Javo   Núñez 東京 12 !<> "), "Javo Núñez 東京 12")
        self.assertEqual(len(clean_name("a" * 1000)), 64)
        self.assertEqual(clean_keys([None, {}, "../file", "good-hero", "good-hero"]), ["good-hero"])
        rows = profile_rows({"profiles": [{"id": "__proto__", "name": "x", "heroes": {"main": ["a"] * 1000}}] * 120})
        self.assertEqual(len(rows), 100)
        self.assertEqual(len({row["id"] for row in rows}), 100)
        self.assertNotIn("__proto__", {row["id"] for row in rows})

    def test_profile_file_rejects_oversize_invalid_and_nonfinite_json(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "profiles.json"
            for body in (b"[]", b"{", b"\xff", b'{"value":NaN}', b" " * (MAX_PROFILE_BYTES + 1)):
                path.write_bytes(body)
                self.assertEqual(read_profile_file(path), {})
            path.write_text('{"profiles": []}', encoding="utf-8")
            self.assertEqual(read_profile_file(path), {"profiles": []})

    def test_user_names_are_rendered_as_plain_text_in_qml(self):
        root = Path(__file__).resolve().parents[1] / "source/qml"
        for name in ("Main.qml", "ProfilesPage.qml", "GameRosterPage.qml", "components/ModulePlayerRow.qml", "components/OverlayHeroCard.qml"):
            import re
            self.assertFalse(re.search(r"\bText\s*\{(?!\s*textFormat:\s*Text.PlainText)", (root / name).read_text()))


class LocalHelperTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.helper = LocalHelper(Path(self.folder.name))
        self.helper.start()
        self.assertTrue(self.helper.root)
        self.port = urlsplit(self.helper.root).port

    def tearDown(self):
        self.helper.stop()
        self.folder.cleanup()

    def request(self, method="GET", path="/state", body=None, **headers):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        try:
            conn.request(method, path, body=body, headers=headers)
            response = conn.getresponse()
            data = response.read()
            return response.status, dict(response.getheaders()), json.loads(data) if data else None
        finally:
            conn.close()

    def auth_headers(self):
        return {"X-OverRoll-Token": self.helper.token, "Content-Type": "application/json", "Origin": "null"}

    def test_all_data_routes_require_token_and_trusted_host_origin(self):
        self.assertEqual(self.request()[0], 403)
        for headers in ({"X-OverRoll-Token": "wrong"}, {**self.auth_headers(), "Origin": "https://attacker.invalid"}, {**self.auth_headers(), "Host": "attacker.invalid"}):
            self.assertEqual(self.request(**headers)[0], 403)
        status, headers, _ = self.request(**self.auth_headers())
        self.assertEqual(status, 200)
        self.assertEqual(headers["Access-Control-Allow-Origin"], "null")
        self.assertNotIn("Access-Control-Allow-Credentials", headers)
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertNotIn("Python", headers["Server"])
        self.assertEqual(self.request("OPTIONS", Origin="null")[0], 204)
        self.assertEqual(self.request("OPTIONS", Origin="https://attacker.invalid")[0], 403)

    def test_body_mime_size_json_and_error_details(self):
        headers = self.auth_headers()
        for body in (b"[]", b'{"x":NaN}', b"{", b"\xff"):
            self.assertEqual(self.request("PUT", body=body, **headers)[0], 400)
        self.assertEqual(self.request("PUT", body=b"{}", **{**headers, "Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.request("PUT", body=b"", **{**headers, "Content-Length": str(MAX_REQUEST_BYTES + 1)})[0], 413)
        with patch.object(self.helper, "_write_state", side_effect=OSError("/private/path/secret")):
            status, _, payload = self.request("PUT", body=b"{}", **headers)
        self.assertEqual(status, 500)
        self.assertEqual(payload, {"error": "Unable to save state"})

    def test_concurrent_writes_are_atomic_and_reads_bounded(self):
        def write(index):
            return self.request("PUT", body=json.dumps({"version": 1, "profiles": {}, "marker": index}), **self.auth_headers())[0]
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(list(pool.map(write, range(16))), [200] * 16)
        self.assertIn(self.helper._read_state()["marker"], range(16))
        self.helper.state_path.write_bytes(b" " * (MAX_REQUEST_BYTES + 1))
        self.assertEqual(self.helper._read_state(), {"version": 1, "profiles": {}})

    def test_proxy_rejects_unapproved_paths_and_external_redirects(self):
        for path in ("/overfast/players-evil", "/overfast/players/../admin", "/overfast/players/%2e%2e/admin"):
            self.assertEqual(self.request(path=path, **self.auth_headers())[0], 404)
        policy = _SameOriginRedirect()
        request = urllib.request.Request("https://overfast-api.tekrop.fr/players/a")
        for target in ("http://127.0.0.1/private", "https://attacker.invalid/players/a", "https://overfast-api.tekrop.fr/admin"):
            with self.assertRaises(urllib.error.URLError):
                policy.redirect_request(request, None, 302, "Found", {}, target)


if __name__ == "__main__":
    unittest.main()
