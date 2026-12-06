"""Robustness and error-exit tests (V7)."""

from __future__ import annotations

import http.server
import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from tests.helpers import SCRIPTS_DIR, skip_if_no_browser


class RobustnessTests(unittest.TestCase):
    """V7: Element cap truncation, infinite animations, never-idle network, error exits, partial viewport failure."""

    def test_nonexistent_file_and_blocked_external_url_exit_codes(self) -> None:
        script = str(SCRIPTS_DIR / "uiqa.py")
        missing_res = subprocess.run(
            [sys.executable, script, "audit", "does_not_exist_12345.html"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(missing_res.returncode, 3)

        ext_res = subprocess.run(
            [sys.executable, script, "audit", "https://example.com"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(ext_res.returncode, 2)

    def test_10k_elements_infinite_animation_and_never_idle(self) -> None:
        skip_if_no_browser(self)
        script = str(SCRIPTS_DIR / "uiqa.py")

        # Local server with one normal page and a /hang endpoint that never closes (simulating live SSE/long-poll).
        hang_events: list[threading.Event] = []

        class SlowStreamHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                pass

            def do_GET(self) -> None:  # noqa: N802
                if self.path == "/hang":
                    ev = threading.Event()
                    hang_events.append(ev)
                    self.send_response(200)
                    self.send_header("Content-Type", "text/plain")
                    self.end_headers()
                    ev.wait(timeout=10.0)
                    return
                html = (
                    "<!doctype html><html><head><meta charset='utf-8'>"
                    "<meta name='viewport' content='width=device-width, initial-scale=1'>"
                    "<style>@keyframes spin{from{transform:rotate(0)}to{transform:rotate(360deg)}}"
                    ".spinner{width:24px;height:24px;background:#1d4ed8;animation:spin 0.4s linear infinite;}</style>"
                    "</head><body><div class='spinner'></div><p>Streaming dashboard</p>"
                    "<script>fetch('/hang').catch(()=>{});</script></body></html>"
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html)))
                self.end_headers()
                self.wfile.write(html)

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), SlowStreamHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        try:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                # 1. 10,000 elements -> truncated=True and finishes promptly
                big_html = root / "ten_thousand.html"
                items = "".join(f"<span>i{i}</span>" for i in range(10005))
                big_html.write_text(
                    f"<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'></head>"
                    f"<body><div>{items}</div></body></html>",
                    encoding="utf-8",
                )
                t0 = time.monotonic()
                res_big = subprocess.run(
                    [
                        sys.executable,
                        script,
                        "audit",
                        str(big_html),
                        "--viewports",
                        "320x640",
                        "--schemes",
                        "light",
                        "--no-screenshots",
                        "--settle-ms",
                        "10",
                        "--out",
                        str(root / "out_big"),
                        "--json",
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=30,
                )
                dt = time.monotonic() - t0
                self.assertIn(res_big.returncode, (0, 1))
                self.assertLess(dt, 25.0)
                big_rep = json.loads(res_big.stdout)
                self.assertTrue(big_rep["runs"][0]["truncated"])

                # 2. Infinite animation + never-idle network -> screenshots and audit finish fast!
                res_live = subprocess.run(
                    [
                        sys.executable,
                        script,
                        "audit",
                        f"http://127.0.0.1:{port}/",
                        "--viewports",
                        "320x640",
                        "--schemes",
                        "light",
                        "--tiles",
                        "1",
                        "--settle-ms",
                        "50",
                        "--timeout",
                        "5",
                        "--out",
                        str(root / "out_live"),
                        "--json",
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=20,
                )
                self.assertIn(res_live.returncode, (0, 1), msg=res_live.stderr)
                live_rep = json.loads(res_live.stdout)
                self.assertTrue((root / "out_live" / "screenshots" / "320x640_light_fold.png").is_file())
                self.assertEqual(live_rep["runs"][0]["error"], None)
        finally:
            for ev in hang_events:
                ev.set()
            server.shutdown()
            server.server_close()
            thread.join(timeout=2.0)

    def test_single_viewport_failure_does_not_abort_others(self) -> None:
        skip_if_no_browser(self)
        script = str(SCRIPTS_DIR / "uiqa.py")

        # Server returns invalid/stalled response specifically when User-Agent is mobile (320x640) or
        # when viewport width triggers a slow hang on 768x1024 via query/redirect/closed socket.
        # Even cleaner: serve a page that on second GET stalls past --timeout 2s, while 1st and 3rd succeed!
        hit_count = {"n": 0}

        class FlakyViewportHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                pass

            def do_GET(self) -> None:  # noqa: N802
                hit_count["n"] += 1
                if hit_count["n"] == 2:
                    time.sleep(3.5)  # Exceeds --timeout 2 on second viewport only
                body = (
                    "<!doctype html><html><head><meta charset='utf-8'>"
                    "<meta name='viewport' content='width=device-width, initial-scale=1'>"
                    "</head><body><main><h1>Resilient Page</h1><p>Content loads normally.</p></main></body></html>"
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FlakyViewportHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        try:
            with tempfile.TemporaryDirectory() as tmp:
                res = subprocess.run(
                    [
                        sys.executable,
                        script,
                        "audit",
                        f"http://127.0.0.1:{port}/",
                        "--viewports",
                        "320x640,768x1024,1280x800",
                        "--schemes",
                        "light",
                        "--no-screenshots",
                        "--settle-ms",
                        "10",
                        "--timeout",
                        "2",
                        "--out",
                        tmp,
                        "--json",
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=25,
                )
                self.assertEqual(res.returncode, 1)  # 768x1024 failed -> viewport-failed error
                rep = json.loads(res.stdout)
                runs = {r["viewport"]: r for r in rep["runs"]}
                self.assertIsNone(runs["320x640"]["error"])
                self.assertIsNotNone(runs["768x1024"]["error"])
                self.assertIsNone(runs["1280x800"]["error"])
                self.assertTrue(any(i["type"] == "viewport-failed" and i["viewport"] == "768x1024" for i in rep["issues"]))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2.0)


if __name__ == "__main__":
    unittest.main()
