"""Chaquopy bridge for the Android host's native folder picking (SAF).

The web page cannot obtain a directory from an Android browser file picker
(the chosen File objects carry no path), so the Android host app opens the
system folder picker itself (``ACTION_OPEN_DOCUMENT_TREE``) and copies the
chosen folder into a staging directory.  ``server.py`` then creates the share
from those staged files.

Java -> Python: ``FolderPickActivity`` calls :func:`on_pick_result` through
``Python.getInstance().getModule("android_folder")``.
"""

from __future__ import annotations

import json
import secrets
import threading

_lock = threading.Lock()
_events: dict[str, threading.Event] = {}
_results: dict[str, str] = {}
# Only one folder-pick dialog may be pending at a time.
_pick_slot = threading.Lock()


def _bridge():
    from java import jclass

    return jclass("com.landrop.host.FolderPicker")


def available() -> bool:
    """True when the native FolderPicker class is reachable (Android app)."""
    try:
        _bridge()
        return True
    except Exception:
        return False


def pick_folder(timeout: float = 180.0) -> str | None:
    """Open the system folder picker and wait for the chosen tree URI.

    Returns ``None`` when the user cancels; raises ``TimeoutError`` when no
    answer arrives within ``timeout`` seconds.  Raises ``RuntimeError`` when
    another pick request is already in flight.
    """
    if not _pick_slot.acquire(blocking=False):
        raise RuntimeError("已有文件夹选择请求正在进行")
    token = secrets.token_hex(12)
    event = threading.Event()
    with _lock:
        _events[token] = event
        _results.pop(token, None)
    try:
        _bridge().requestPick(token)
        if not event.wait(timeout):
            try:
                _bridge().cancelPick(token)
            except Exception:
                pass
            raise TimeoutError("等待选择文件夹超时，请重试")
        with _lock:
            uri = _results.get(token) or ""
        return uri or None
    finally:
        with _lock:
            _events.pop(token, None)
            _results.pop(token, None)
        _pick_slot.release()


def on_pick_result(token: str, uri: str) -> None:
    """Called from ``FolderPickActivity`` (Java UI thread) via Chaquopy."""
    with _lock:
        event = _events.get(token)
        if event is not None:
            _results[token] = uri or ""
            event.set()


def import_tree(tree_uri: str, staging_dir: str) -> dict:
    """Copy all files below the picked tree into ``staging_dir`` (Java does I/O)."""
    raw = _bridge().importTreeToStaging(tree_uri, staging_dir)
    data = json.loads(str(raw))
    if not isinstance(data, dict) or not data.get("ok"):
        message = data.get("error") if isinstance(data, dict) else None
        raise RuntimeError(message or "读取文件夹失败")
    return data


def release_tree(tree_uri: str) -> None:
    """Release the persistable SAF grant after the import finished."""
    try:
        _bridge().releaseTree(tree_uri or "")
    except Exception:
        pass
