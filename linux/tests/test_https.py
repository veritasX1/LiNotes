"""Nur verschlüsselte Verbindungen (Karte 6cf31f78). Nur 127.0.0.1: python3 tests/test_https.py"""

import http.server
import os
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from linotes import api, linkpreview  # noqa: E402


def serve(answer):
    """A small web server; answer(handler) -> (status, headers, body). Returns its address and what it was asked."""
    asked = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append((self.path, self.headers.get("Authorization")))
            status, headers, body = answer(self)
            self.send_response(status)
            for key, value in {"Content-Length": str(len(body)), **headers}.items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}", asked


def test_addresses():
    for good in ("https://notizen.example.org", "http://192.168.1.20:8080", "http://10.0.0.2", "http://172.16.1.1", "http://localhost:5000",
                 "http://127.0.0.1", "http://pi.local", "http://[fd00::1]:80", "http://[::1]"):
        assert api.allowed(good), good
    for bad in ("http://notizen.example.org", "http://8.8.8.8", "http://172.32.0.1", "http://192.168.1.5.example.org", "http://local", "http://pi.local.example.org",
                "http://192.168.1.5@example.org", "ftp://192.168.1.5", "http://[2001:db8::1]", "http://", "http://0.0.0.0"):
        assert not api.allowed(bad), bad


def test_old_setting_is_encrypted_now():
    assert api.Api("http://notizen.example.org/").server == "https://notizen.example.org"
    assert api.Api("http://192.168.1.20:8080").server == "http://192.168.1.20:8080"


def test_redirects():
    other, asked_other = serve(lambda h: (200, {}, b'{"app": "LiNotes"}'))
    target = {"to": other + "/x"}
    base, asked = serve(lambda h: (302, {"Location": target["to"]}, b""))
    # To another server: without the sign-in.
    api.Api(base, "geheim").me()
    assert asked == [("/api/me", "Bearer geheim")] and asked_other == [("/x", None)], asked_other
    # Out into the open: refused before anything is sent.
    target["to"] = "http://example.invalid/x"
    try:
        api.Api(base, "geheim").me()
        raise AssertionError("unverschlüsselt weitergeleitet")
    except api.OfflineError as error:
        assert "unencrypted" in str(error), error


def test_preview():
    base, asked = serve(lambda h: (200, {"Content-Type": "text/html"}, b"<title>x</title>"))
    try:
        linkpreview.fetch(base)
        raise AssertionError("http geholt")
    except ValueError:
        assert not asked
    # Led from an encrypted page to an open one.
    real = linkpreview._is_https
    first, _asked = serve(lambda h: (302, {"Location": base + "/ziel"}, b""))
    linkpreview._is_https = lambda url: url.startswith(first)
    try:
        linkpreview.fetch(first)
        raise AssertionError("Weiterleitung auf http geholt")
    except ValueError:
        assert not asked
    finally:
        linkpreview._is_https = real


if __name__ == "__main__":
    for name, function in list(globals().items()):
        if name.startswith("test_"):
            function()
            print(name, "gut")
