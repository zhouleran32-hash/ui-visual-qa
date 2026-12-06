#!/usr/bin/env python3
"""Localhost-only static file server for ui-visual-qa.

Binds strictly to 127.0.0.1 on an OS-assigned free port by default (or --port N)
and shuts down cleanly both as a CLI and as a Python context manager.
"""

from __future__ import annotations

import argparse
import contextlib
import functools
import http.server
import os
import signal
import sys
import threading
from pathlib import Path
from typing import Iterator, Sequence, Tuple


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    """Static handler that silences access logs when quiet=True."""

    quiet: bool = False

    def log_message(self, format: str, *args: object) -> None:
        if not self.quiet:
            super().log_message(format, *args)


class _ReusableThreadingHTTPServer(http.server.ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def start_server(
    directory: str | Path,
    port: int = 0,
    *,
    quiet: bool = True,
) -> Tuple[_ReusableThreadingHTTPServer, threading.Thread, str]:
    """Start a background static HTTP server on 127.0.0.1 for `directory`.

    Returns `(server, thread, base_url)`.
    """
    target_dir = Path(directory).resolve()
    if not target_dir.is_dir():
        raise FileNotFoundError(f"Directory does not exist: {directory}")

    class BoundHandler(_QuietHandler):
        pass

    BoundHandler.quiet = quiet
    handler = functools.partial(BoundHandler, directory=str(target_dir))
    server = _ReusableThreadingHTTPServer(("127.0.0.1", int(port)), handler)
    actual_port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread, f"http://127.0.0.1:{actual_port}"


def stop_server(server: _ReusableThreadingHTTPServer, thread: threading.Thread) -> None:
    """Shut down and close a running server cleanly."""
    try:
        server.shutdown()
    except Exception:
        pass
    try:
        server.server_close()
    except Exception:
        pass
    thread.join(timeout=2.0)


@contextlib.contextmanager
def serve_directory(directory: str | Path, port: int = 0, *, quiet: bool = True) -> Iterator[str]:
    """Context manager serving `directory` on 127.0.0.1 and stopping cleanly on exit."""
    server, thread, url = start_server(directory, port=port, quiet=quiet)
    try:
        yield url
    finally:
        stop_server(server, thread)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="serve.py",
        description="Serve a local directory over 127.0.0.1 for local UI auditing.",
        epilog=(
            "Examples:\n"
            "  python serve.py ./dist\n"
            "  python serve.py ./examples --port 8080"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("dir", help="Directory to serve")
    parser.add_argument("--port", type=int, default=0, help="Port to bind on 127.0.0.1 (default: free ephemeral port)")
    parser.add_argument("--quiet", action="store_true", help="Suppress HTTP request log lines")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.port < 0 or args.port > 65535:
        print(f"Error: invalid port {args.port}\nSTATUS: ERROR", file=sys.stderr)
        return 2

    try:
        server, thread, url = start_server(args.dir, port=args.port, quiet=args.quiet)
    except FileNotFoundError as exc:
        print(f"Error: {exc}\nSTATUS: ERROR", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"Server error: {exc}\nSTATUS: ERROR", file=sys.stderr)
        return 3

    stop_event = threading.Event()

    def _handle_sig(_signum: int, _frame: object) -> None:
        stop_event.set()

    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGINT, _handle_sig)
        signal.signal(signal.SIGTERM, _handle_sig)

    print(f"Serving {os.path.basename(os.path.abspath(args.dir)) or args.dir} at {url} (127.0.0.1 only)")
    print("STATUS: READY", flush=True)
    try:
        while not stop_event.is_set():
            stop_event.wait(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        stop_server(server, thread)
    return 0


if __name__ == "__main__":
    sys.exit(main())
