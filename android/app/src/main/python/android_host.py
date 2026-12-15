"""Chaquopy bridge: run the existing LanDrop HTTP server inside the Android app.

The HTTP protocol, cache accounting, SSE stream and ZIP logic all stay in
``server.py``.  This module only adapts process lifecycle and Android-provided
LAN addresses.
"""

from __future__ import annotations

import json
import threading
import traceback
from pathlib import Path

import server

_lock = threading.RLock()
_app = None
_httpd = None
_started = False


def initialize(data_dir: str, port: int, lan_ips_json: str, max_total_bytes: int) -> str:
    """Create the LanDrop App and bind its listening socket.

    Returns a JSON string (rather than a Python object) so the Java side only
    needs Android's built-in org.json parser.
    """
    global _app, _httpd, _started
    with _lock:
        if _httpd is not None:
            raise RuntimeError("LanDrop server is already initialized")
        try:
            raw_ips = json.loads(lan_ips_json or "[]")
        except Exception:
            raw_ips = []
        lan_ips: list[str] = []
        if isinstance(raw_ips, list):
            for value in raw_ips:
                if isinstance(value, str) and value and value not in lan_ips:
                    lan_ips.append(value)

        data_path = Path(data_dir)
        data_path.mkdir(parents=True, exist_ok=True)
        config = server.Config(
            host="0.0.0.0",
            port=max(0, min(65535, int(port))),
            data_dir=data_path,
            web_dir=server.asset_root() / "web",
            max_total_bytes=max(1024 * 1024, int(max_total_bytes)),
            host_kind="phone",
            host_platform="android",
        )
        app = server.App(config)
        httpd = server.bind_server(app, config.host, config.port)
        config.port = int(httpd.server_address[1])

        # Android supplies the interfaces that are actually reachable on the LAN;
        # the desktop UDP-route heuristic can miss hotspot/AP interfaces.
        app.lan_urls = lambda: [f"http://{ip}:{config.port}" for ip in lan_ips]
        app.start()
        _app, _httpd, _started = app, httpd, False

        return json.dumps(
            {
                "ok": True,
                "version": server.VERSION,
                "port": config.port,
                "adminKey": app.admin_key,
                "urls": app.lan_urls(),
            },
            ensure_ascii=False,
        )


def serve() -> None:
    """Block in the HTTP serve loop until shutdown or a native stop request."""
    global _started
    with _lock:
        httpd = _httpd
        if httpd is None:
            raise RuntimeError("LanDrop server is not initialized")
        if _started:
            raise RuntimeError("LanDrop server is already serving")
        _started = True
    try:
        httpd.serve_forever(poll_interval=0.25)
    finally:
        _finish()


def stop() -> None:
    """Ask the HTTP server to stop and run the normal LanDrop cache cleanup."""
    with _lock:
        app = _app
        httpd = _httpd
    if app is None or httpd is None:
        return
    if not app.shutting_down:
        try:
            app.begin_shutdown()
        except server.ApiError:
            pass
        except Exception:
            traceback.print_exc()
    try:
        httpd.request_shutdown()
    except Exception:
        traceback.print_exc()
        try:
            httpd.shutdown()
        except Exception:
            traceback.print_exc()


def _finish() -> None:
    global _app, _httpd, _started
    with _lock:
        app = _app
        httpd = _httpd
    if app is not None:
        if not app.shutting_down:
            try:
                app.begin_shutdown()
            except server.ApiError:
                pass
            except Exception:
                traceback.print_exc()
        try:
            app.stop()
        except Exception:
            traceback.print_exc()
    if httpd is not None:
        try:
            httpd.server_close()
        except Exception:
            traceback.print_exc()
    with _lock:
        _app = None
        _httpd = None
        _started = False
