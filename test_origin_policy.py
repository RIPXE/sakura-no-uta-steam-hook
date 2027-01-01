import unittest

from origin_policy import origin_allowed, origin_header_allowed, write_origin_allowed


class FakeRequest:
    def __init__(self, origin=None):
        self.headers = {} if origin is None else {"Origin": origin}


class OriginPolicyTest(unittest.TestCase):
    def test_missing_origin_is_allowed_for_native_clients(self):
        self.assertTrue(origin_allowed(FakeRequest()))
        self.assertTrue(write_origin_allowed(FakeRequest()))
        self.assertTrue(origin_header_allowed(None))

    def test_opaque_and_file_origins_are_rejected_everywhere(self):
        # Chrome sends Origin: null for a local-file page, but a sandboxed
        # cross-site iframe has an opaque origin too. Accepting it on the WS
        # read endpoint (or /health) would let any web page read the game text.
        for origin in ("null", "", "file:///C:/app/index.html"):
            with self.subTest(origin=origin):
                self.assertFalse(origin_header_allowed(origin))
                self.assertFalse(origin_allowed(FakeRequest(origin)))
                self.assertFalse(write_origin_allowed(FakeRequest(origin)))

    def test_loopback_origins_are_allowed(self):
        for origin in (
            "http://127.0.0.1:5173",
            "http://127.0.0.1",
            "https://localhost:3000",
            "http://localhost",
            "http://[::1]:5173",
            "ws://127.0.0.1:2333",
            "wss://localhost:2333",
        ):
            with self.subTest(origin=origin):
                self.assertTrue(origin_header_allowed(origin))
                self.assertTrue(origin_allowed(FakeRequest(origin)))

    def test_tauri_webview_origins_are_allowed(self):
        for origin in (
            "http://tauri.localhost",
            "https://tauri.localhost",
            "http://tauri.localhost:1420",
            "tauri://localhost",
        ):
            with self.subTest(origin=origin):
                self.assertTrue(origin_header_allowed(origin))
                self.assertTrue(origin_allowed(FakeRequest(origin)))

    def test_remote_web_origins_are_rejected(self):
        for origin in (
            "https://evil.example",
            "http://evil.example:2333",
            "http://192.168.1.10:2333",
            "https://user:pass@evil.example",
            "ftp://127.0.0.1",
            "chrome-extension://abcdefghijklmnop",
        ):
            with self.subTest(origin=origin):
                self.assertFalse(origin_header_allowed(origin))
                self.assertFalse(origin_allowed(FakeRequest(origin)))

    def test_lookalike_local_hostnames_are_rejected(self):
        for origin in (
            "https://127.0.0.1.evil.example",
            "https://localhost.evil.example",
            "https://evil.example/https://127.0.0.1",
            "https://evil.example/?next=http://localhost",
            "http://localhost@evil.example",
            "https://tauri.localhost.evil.example",
        ):
            with self.subTest(origin=origin):
                self.assertFalse(origin_header_allowed(origin))

    def test_malformed_origins_are_rejected(self):
        for origin in ("https://", "http://:2333", "not a url", "://127.0.0.1"):
            with self.subTest(origin=origin):
                self.assertFalse(origin_header_allowed(origin))

    def test_request_wrapper_checks_the_origin_header(self):
        self.assertTrue(origin_allowed(FakeRequest("http://127.0.0.1:5173")))
        self.assertTrue(origin_allowed(FakeRequest("http://tauri.localhost")))
        self.assertFalse(origin_allowed(FakeRequest("https://evil.example")))
        self.assertFalse(origin_allowed(FakeRequest("null")))
        self.assertFalse(origin_allowed(FakeRequest("file:///C:/app/index.html")))

    def test_write_endpoints_reject_opaque_origins(self):
        # A sandboxed cross-site iframe can send Origin: null with a form POST,
        # so writes must not accept the opaque local-file origin.
        for origin in ("null", "", "file:///C:/app/index.html"):
            with self.subTest(origin=origin):
                self.assertFalse(write_origin_allowed(FakeRequest(origin)))

    def test_write_endpoints_allow_native_and_local_web_callers(self):
        self.assertTrue(write_origin_allowed(FakeRequest()))
        for origin in (
            "http://127.0.0.1:5173",
            "http://localhost:3000",
            "https://tauri.localhost",
            "tauri://localhost",
        ):
            with self.subTest(origin=origin):
                self.assertTrue(write_origin_allowed(FakeRequest(origin)))

    def test_write_endpoints_reject_cross_site_origins(self):
        for origin in (
            "https://evil.example",
            "https://localhost.evil.example",
            "http://192.168.1.10:2333",
        ):
            with self.subTest(origin=origin):
                self.assertFalse(write_origin_allowed(FakeRequest(origin)))


if __name__ == "__main__":
    unittest.main()
