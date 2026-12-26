#!/usr/bin/env python3
"""LanDrop 2 - temporary LAN share server.

Standard-library only. Hosts the web UI, tracks sessions, manages active shares
(files, ZIP, visibility, expiry, download quota, cache accounting) and exposes a
key-protected admin API. Host-side ZIP creation uses ZIP64 through zipfile.
"""

from __future__ import annotations

import argparse
import errno
import hmac
import ipaddress
import json
import os
import queue
import re
import secrets
import shutil
import socket
import sys
import threading
import time
import traceback
import urllib.parse
import webbrowser
import zipfile
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Optional

APP_NAME = "LanDrop"
VERSION = "2.1.1"
DEFAULT_PORT = 8787
CHUNK_SIZE = 512 * 1024
MAX_JSON_BYTES = 128 * 1024
MAX_MANIFEST_ENTRIES = 5000
MAX_DOWNLOADS = 100000
EXPIRY_MIN_SECONDS = 60
EXPIRY_MAX_SECONDS = 30 * 24 * 3600
ZIP_OVERHEAD_PER_FILE = 256
ZIP_OVERHEAD_BASE = 4096
ADMIN_MIN_CACHE_BYTES = 1024 * 1024
ADMIN_MAX_CACHE_BYTES = 8 * 1024**4

PLATFORMS = {"windows", "macos", "ios", "android", "linux", "other"}
KINDS = {"phone", "tablet", "computer"}
DEFAULT_NAMES = {
    "windows": "Windows 电脑",
    "macos": "Mac",
    "ios": "iPhone / iPad",
    "android": "Android 设备",
    "linux": "Linux 电脑",
    "other": "浏览器设备",
}
ASSET_MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".json": "application/json; charset=utf-8",
}
ASSETS = {
    "style.css",
    "app.js",
    "admin.js",
    "qrcode.js",
    "client-zip.js",
    "favicon.svg",
    "icon.png",
    "icon.ico",
}

_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,64}$")
_MIME_RE = re.compile(r"^[a-z0-9][a-z0-9.+-]*/[a-z0-9][a-z0-9.+-]*$")


def _android_folder_bridge() -> Any:
    """Return the Chaquopy ``android_folder`` module on Android hosts, else None.

    The module only exists inside the Android app's Python source set; on
    Windows (or during tests) the import fails and callers report that native
    folder picking is unavailable.
    """
    try:
        import android_folder  # type: ignore
    except Exception:
        return None
    return android_folder if hasattr(android_folder, "pick_folder") else None


def runtime_root() -> Path:
    """Writable directory next to the launched script / executable.

    Under Nuitka onefile, sys.argv[0] is the original executable path while
    __file__ points into the unpacked temporary directory.
    """
    arg0 = Path(sys.argv[0]).resolve() if sys.argv and sys.argv[0] else Path.cwd()
    return arg0.parent if arg0.is_file() or arg0.suffix else arg0


def asset_root() -> Path:
    """Directory containing web assets (source tree or Nuitka bundle)."""
    candidates: list[Path] = []
    compiled = globals().get("__compiled__")
    if compiled is not None:
        for attr in ("containing_dir",):
            value = getattr(compiled, attr, None)
            if value:
                candidates.append(Path(value))
    try:
        candidates.append(Path(__file__).resolve().parent)
    except NameError:
        pass
    candidates.append(runtime_root())
    try:
        candidates.append(Path(sys.executable).resolve().parent)
    except OSError:
        pass
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidates.append(Path(getattr(sys, "_MEIPASS")))
    for candidate in candidates:
        if (candidate / "web" / "index.html").is_file():
            return candidate
    return candidates[0]


def clean_name(value: Any, fallback: str = "设备", max_len: int = 32) -> str:
    if not isinstance(value, str):
        value = ""
    text = _CONTROL_RE.sub(" ", value)
    return re.sub(r"\s+", " ", text).strip()[:max_len].strip() or fallback


def clean_filename(value: Any) -> str:
    text = value if isinstance(value, str) else ""
    text = _CONTROL_RE.sub("", text.replace("\\", "/").rsplit("/", 1)[-1]).strip()
    if text in ("", ".", ".."):
        return "未命名文件"
    if len(text) > 180:
        stem, dot, ext = text.rpartition(".")
        if dot and 0 < len(ext) <= 16:
            text = stem[: 180 - len(ext) - 1] + "." + ext
        else:
            text = text[:180]
    return text


def clean_rel_path(value: Any, fallback_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        return fallback_name
    parts: list[str] = []
    for raw in value.replace("\\", "/").split("/"):
        part = _CONTROL_RE.sub("", raw).strip()
        if part in ("", ".", ".."):
            continue
        parts.append(part[:180])
    while len(parts) > 1 and len("/".join(parts)) > 512:
        parts.pop(0)
    return ("/".join(parts) or fallback_name)[:512]


def clean_platform(value: Any) -> str:
    return value if isinstance(value, str) and value in PLATFORMS else "other"


def clean_kind(value: Any, platform: str) -> str:
    if isinstance(value, str) and value in KINDS:
        return value
    return "phone" if platform in ("ios", "android") else "computer"


def unique_path(base: str, used: set[str]) -> str:
    candidate = base.strip("/") or "未命名文件"
    if candidate not in used:
        used.add(candidate)
        return candidate
    directory, sep, name = candidate.rpartition("/")
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    else:
        ext = "." + ext
    index = 2
    while True:
        name = f"{stem} ({index}){ext}"
        alternative = f"{directory}{sep}{name}"
        if alternative not in used:
            used.add(alternative)
            return alternative
        index += 1


def human_size(num: int) -> str:
    value = float(num)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{int(value)} B" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{num} B"


def encode_event(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, separators=(',', ':'))}\n\n"


def content_disposition(filename: str) -> str:
    fallback = "".join(ch if 32 <= ord(ch) < 127 and ch not in '"\\;' else "_" for ch in filename).strip(" .") or "download"
    return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{urllib.parse.quote(filename, safe='')}"


def discover_lan_ips() -> list[str]:
    found: list[str] = []

    def add(ip: str) -> None:
        try:
            addr = ipaddress.ip_address(ip)
        except ValueError:
            return
        if addr.version == 4 and not (addr.is_loopback or addr.is_link_local or addr.is_unspecified or addr.is_multicast) and ip not in found:
            found.append(ip)

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        add(sock.getsockname()[0])
    except OSError:
        pass
    finally:
        sock.close()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            add(info[4][0])
    except OSError:
        pass
    return found


@dataclass
class Config:
    host: str = "0.0.0.0"
    port: int = DEFAULT_PORT
    data_dir: Path = field(default_factory=lambda: runtime_root() / "data")
    web_dir: Path = field(default_factory=lambda: asset_root() / "web")
    max_file_bytes: int = 5 * 1024**3
    max_total_bytes: int = 20 * 1024**3
    min_free_bytes: int = 64 * 1024**2
    sse_ping_seconds: float = 15.0
    offline_grace_seconds: float = 3.0
    cleanup_interval_seconds: float = 0.25
    draft_idle_seconds: float = 600.0
    host_kind: str = "computer"
    host_platform: str = "windows"


class ApiError(Exception):
    def __init__(self, status: int, message: str, close: bool = False):
        super().__init__(message)
        self.status = status
        self.message = message
        self.close = close


class ClientDisconnected(Exception):
    pass


class DownloadInterrupted(Exception):
    pass


@dataclass
class Session:
    id: str
    token: str
    name: str
    platform: str
    kind: str
    created_at: int
    subs: list[queue.Queue] = field(default_factory=list)
    offline_timer: Optional[threading.Timer] = None

    def public(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "platform": self.platform, "kind": self.kind}


@dataclass
class ShareFile:
    name: str
    path: str
    size: int
    id: str = ""
    mime: str = "application/octet-stream"
    storage: str = ""


@dataclass
class Share:
    id: str
    owner_id: str
    owner_name: str
    visibility: str
    recipients: set[str]
    mode: str
    packager: Optional[str]
    compressed: bool
    upload_allowance: int
    upload_declared: int
    file_count_declared: int
    expiry_seconds: Optional[int]
    max_downloads: int
    reserved_remaining: int
    created_at: int
    draft_updated_at: int
    directory: Path
    zip_name: str = ""
    files: list[ShareFile] = field(default_factory=list)
    uploads: list[ShareFile] = field(default_factory=list)
    zip_storage: str = ""
    zip_size: int = 0
    pending_upload_bytes: int = 0
    uploads_inflight: int = 0
    uploaded_upload_bytes: int = 0
    status: str = "uploading"
    ready_at: Optional[int] = None
    expires_at: Optional[int] = None
    download_count: int = 0
    inflight: int = 0
    active_reads: int = 0
    ended: bool = False
    end_reason: Optional[str] = None

    @property
    def expected_upload_count(self) -> int:
        if self.mode == "zip" and self.packager == "client":
            return 1
        return self.file_count_declared

    @property
    def used_bytes(self) -> int:
        return sum(item.size for item in self.uploads) + (self.zip_size if self.zip_storage else 0)

    def logical_files(self) -> list[ShareFile]:
        if self.files:
            return self.files
        return [ShareFile(name=u.name, path=u.path, size=u.size, id=u.id, mime=u.mime) for u in self.uploads]


class App:
    def __init__(self, config: Config):
        self.config = config
        self.lock = threading.RLock()
        self.cleanup_cond = threading.Condition(self.lock)
        self.sessions: dict[str, Session] = {}
        self.shares: dict[str, Share] = {}
        self.retired_shares: dict[str, Share] = {}
        self.used_bytes = 0
        self.reserved_bytes = 0
        self.shutting_down = False
        self.admin_key = secrets.token_urlsafe(24)
        self.cache_dir = config.data_dir / "cache"
        self.settings_path = config.data_dir / "settings.json"
        self.max_total_bytes = config.max_total_bytes
        # Serialises native Android folder-pick requests (only one system picker
        # dialog may be pending at a time).
        self._android_pick_lock = threading.Lock()
        self._load_settings()
        config.data_dir.mkdir(parents=True, exist_ok=True)
        if self.cache_dir.exists():
            shutil.rmtree(self.cache_dir, ignore_errors=True)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.stop_event = threading.Event()
        self._cleanup_thread: Optional[threading.Thread] = None

    # ------------------------------------------------------------------ settings
    def _load_settings(self) -> None:
        try:
            data = json.loads(self.settings_path.read_text(encoding="utf-8"))
            value = data.get("maxTotalBytes")
            if isinstance(value, int) and not isinstance(value, bool) and value > 0:
                self.max_total_bytes = value
        except (OSError, ValueError, AttributeError):
            pass

    def _save_settings_locked(self) -> None:
        temp = self.settings_path.with_suffix(".json.tmp")
        temp.write_text(json.dumps({"maxTotalBytes": self.max_total_bytes}, ensure_ascii=False), encoding="utf-8")
        os.replace(temp, self.settings_path)

    def limits(self) -> dict[str, int]:
        return {
            "maxFileBytes": self.config.max_file_bytes,
            "maxTotalBytes": self.max_total_bytes,
            "maxManifestEntries": MAX_MANIFEST_ENTRIES,
            "maxDownloads": MAX_DOWNLOADS,
            "expiryMinSeconds": EXPIRY_MIN_SECONDS,
            "expiryMaxSeconds": EXPIRY_MAX_SECONDS,
        }

    def host_info(self) -> dict[str, Any]:
        return {"kind": self.config.host_kind, "platform": self.config.host_platform}

    def cache_snapshot_locked(self) -> dict[str, int]:
        limit = self.max_total_bytes
        available = max(0, limit - self.used_bytes - self.reserved_bytes)
        stored = sum(len(s.uploads) + (1 if s.zip_storage else 0) for s in self.shares.values())
        return {
            "limitBytes": limit,
            "usedBytes": self.used_bytes,
            "reservedBytes": self.reserved_bytes,
            "availableBytes": available,
            "fileCount": stored,
        }

    def _cache_event_locked(self) -> dict[str, Any]:
        return {"cache": self.cache_snapshot_locked(), "limits": self.limits(), "serverNow": self._now()}

    def start(self) -> None:
        self._cleanup_thread = threading.Thread(target=self._cleanup_loop, name="landrop-cleanup", daemon=True)
        self._cleanup_thread.start()

    def stop(self) -> None:
        self.stop_event.set()
        with self.lock:
            queues = [q for s in self.sessions.values() for q in s.subs]
        for target_queue in queues:
            self._enqueue(target_queue, None)

    def _cleanup_loop(self) -> None:
        interval = max(0.05, self.config.cleanup_interval_seconds)
        while not self.stop_event.wait(interval):
            try:
                self.process_due()
            except Exception:
                traceback.print_exc()

    def process_due(self, now_ms: Optional[int] = None) -> None:
        now = self._now() if now_ms is None else now_ms
        due: list[tuple[str, str]] = []
        with self.lock:
            for share in list(self.shares.values()):
                if share.status in ("uploading", "packaging"):
                    idle = now - share.draft_updated_at > self.config.draft_idle_seconds * 1000
                    if idle and share.pending_upload_bytes == 0 and share.uploads_inflight == 0:
                        due.append((share.id, "upload_expired"))
                elif share.status == "active" and share.expires_at is not None and now >= share.expires_at:
                    due.append((share.id, "expired"))
        for share_id, reason in due:
            self.end_share(share_id, reason)

    def wait_for_cleanup(self, timeout: float = 3.0) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            with self.lock:
                if not self.retired_shares and not self.shares:
                    return
            time.sleep(0.03)

    # ----------------------------------------------------------------- sessions
    def authenticate(self, client_id: Optional[str], token: Optional[str]) -> Optional[str]:
        if not client_id or not token:
            return None
        with self.lock:
            session = self.sessions.get(client_id)
            if session is not None and hmac.compare_digest(session.token, token):
                return session.id
        return None

    def _unique_name_locked(self, name: str, exclude_id: Optional[str] = None) -> str:
        taken = {s.name for sid, s in self.sessions.items() if sid != exclude_id and s.subs}
        if name not in taken:
            return name
        index = 2
        while f"{name} {index}" in taken:
            index += 1
        return f"{name} {index}"

    def register_session(self, payload: dict[str, Any]) -> dict[str, Any]:
        platform = clean_platform(payload.get("platform"))
        kind = clean_kind(payload.get("kind"), platform)
        wanted = clean_name(payload.get("name"), DEFAULT_NAMES[platform])
        client_id, token = payload.get("id"), payload.get("token")
        with self.lock:
            if isinstance(client_id, str) and isinstance(token, str):
                existing = self.sessions.get(client_id)
                if existing is not None and hmac.compare_digest(existing.token, token):
                    existing.platform, existing.kind = platform, kind
                    return self._session_response_locked(existing)
            session_id = secrets.token_hex(8)
            while session_id in self.sessions:
                session_id = secrets.token_hex(8)
            session = Session(session_id, secrets.token_urlsafe(32), self._unique_name_locked(wanted), platform, kind, self._now())
            self.sessions[session_id] = session
            return self._session_response_locked(session)

    def _session_response_locked(self, session: Session) -> dict[str, Any]:
        return {
            "id": session.id,
            "token": session.token,
            "session": session.public(),
            "urls": self.lan_urls(),
            "limits": self.limits(),
            "host": self.host_info(),
            "cache": self.cache_snapshot_locked(),
            "version": VERSION,
            "serverNow": self._now(),
        }

    def rename_session(self, session_id: str, raw_name: Any) -> dict[str, Any]:
        if not isinstance(raw_name, str):
            raise ApiError(400, "设备名称不能为空")
        requested = clean_name(raw_name, "")
        if not requested:
            raise ApiError(400, "设备名称不能为空")
        with self.lock:
            session = self.sessions.get(session_id)
            if session is None:
                raise ApiError(401, "会话已失效，请刷新页面")
            new_name = self._unique_name_locked(requested, exclude_id=session_id)
            session.name = new_name
            for share in list(self.shares.values()) + list(self.retired_shares.values()):
                if share.owner_id == session_id:
                    share.owner_name = new_name
            public = session.public()
        self.broadcast("renamed", {"id": session_id, "name": new_name})
        self.broadcast_presence()
        return {"session": public, "self": public}

    def presence_snapshot(self) -> list[dict[str, Any]]:
        with self.lock:
            online = sorted((s for s in self.sessions.values() if s.subs), key=lambda s: s.created_at)
            return [s.public() for s in online]

    def broadcast(self, event: str, data: Any, targets: Optional[set[str]] = None) -> None:
        message = encode_event(event, data)
        with self.lock:
            if targets is None:
                queues = [q for s in self.sessions.values() if s.subs for q in s.subs]
            else:
                queues = [q for sid in targets if (s := self.sessions.get(sid)) is not None for q in s.subs]
        for target_queue in queues:
            self._enqueue(target_queue, message)

    @staticmethod
    def _enqueue(target_queue: queue.Queue, message: Optional[str]) -> None:
        try:
            target_queue.put_nowait(message)
        except queue.Full:
            try:
                target_queue.get_nowait()
            except queue.Empty:
                pass
            try:
                target_queue.put_nowait(message)
            except queue.Full:
                pass

    def broadcast_presence(self) -> None:
        self.broadcast("presence", {"devices": self.presence_snapshot()})

    def sse_attach(self, session_id: str) -> queue.Queue:
        with self.lock:
            session = self.sessions.get(session_id)
            if session is None:
                raise ApiError(401, "会话已失效，请刷新页面")
            if session.offline_timer is not None:
                session.offline_timer.cancel()
                session.offline_timer = None
            target_queue: queue.Queue = queue.Queue(maxsize=512)
            session.subs.append(target_queue)
        self.broadcast_presence()
        return target_queue

    def sse_detach(self, session_id: str, target_queue: queue.Queue) -> None:
        timer: Optional[threading.Timer] = None
        with self.lock:
            session = self.sessions.get(session_id)
            if session is None:
                return
            try:
                session.subs.remove(target_queue)
            except ValueError:
                pass
            if not session.subs:
                timer = threading.Timer(self.config.offline_grace_seconds, self._finalize_offline, args=(session_id,))
                timer.daemon = True
                session.offline_timer = timer
        if timer is not None:
            timer.start()

    def _finalize_offline(self, session_id: str) -> None:
        with self.lock:
            session = self.sessions.get(session_id)
            if session is None or session.subs:
                return
            session.offline_timer = None
        self.broadcast_presence()

    # ------------------------------------------------------------------- shares
    @staticmethod
    def _now() -> int:
        return int(time.time() * 1000)

    def _eligible_ids_locked(self, share: Share) -> set[str]:
        if share.visibility == "all":
            return {sid for sid in self.sessions if sid != share.owner_id}
        return set(share.recipients) - {share.owner_id}

    def _is_eligible_locked(self, share: Share, session_id: str) -> bool:
        return session_id != share.owner_id and (share.visibility == "all" or session_id in share.recipients)

    @staticmethod
    def _parse_int(value: Any, label: str, minimum: int = 0, maximum: Optional[int] = None) -> int:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or int(value) != value:
            raise ApiError(400, f"{label}无效")
        result = int(value)
        if result < minimum or (maximum is not None and result > maximum):
            raise ApiError(400, f"{label}超出允许范围")
        return result

    def _parse_expiry(self, value: Any) -> Optional[int]:
        if value is None:
            return None
        seconds = self._parse_int(value, "有效期", EXPIRY_MIN_SECONDS, EXPIRY_MAX_SECONDS)
        return seconds

    def _parse_manifest(self, raw: Any) -> list[ShareFile]:
        if not isinstance(raw, list) or not raw or len(raw) > MAX_MANIFEST_ENTRIES:
            raise ApiError(400, "打包清单无效或文件数量过多")
        result: list[ShareFile] = []
        used: set[str] = set()
        for item in raw:
            if not isinstance(item, dict):
                raise ApiError(400, "打包清单格式错误")
            name = clean_filename(item.get("name"))
            size = self._parse_int(item.get("size", 0), "文件大小", 0, 1 << 62)
            path = unique_path(clean_rel_path(item.get("path"), name), used)
            result.append(ShareFile(name=name, path=path, size=size))
        return result

    def _share_view_locked(self, share: Share, view: str, now_ms: Optional[int] = None) -> dict[str, Any]:
        now = self._now() if now_ms is None else now_ms
        logical = share.logical_files()
        files: list[dict[str, Any]] = []
        for item in logical:
            entry: dict[str, Any] = {"name": item.name, "path": item.path, "size": item.size}
            if view == "recipient" and share.mode == "files":
                entry["id"] = item.id
            files.append(entry)
        remaining: Optional[int] = None
        if share.max_downloads > 0:
            remaining = max(0, share.max_downloads - share.download_count - (share.inflight if share.status == "active" else 0))
        data: dict[str, Any] = {
            "id": share.id,
            "owner": share.owner_id,
            "ownerName": share.owner_name,
            "visibility": share.visibility,
            "mode": share.mode,
            "packager": share.packager,
            "compressed": share.compressed,
            "status": share.status,
            "createdAt": share.created_at,
            "readyAt": share.ready_at,
            "expiresAt": share.expires_at,
            "expiryMode": "until_shutdown" if share.expiry_seconds is None else "duration",
            "maxDownloads": share.max_downloads,
            "downloadCount": share.download_count,
            "remainingDownloads": remaining,
            "fileCount": len(logical),
            "totalSize": sum(x.size for x in logical),
            "files": files,
            "zipName": share.zip_name or None,
            "zipSize": share.zip_size if share.zip_storage else None,
            "serverNow": now,
        }
        if view in ("owner", "admin"):
            data.update(
                {
                    "visibility": share.visibility,
                    "recipientIds": sorted(share.recipients),
                    "recipientNames": [self.sessions[rid].name if rid in self.sessions else rid for rid in sorted(share.recipients)],
                    "uploadBytes": share.upload_declared,
                    "uploadedBytes": share.uploaded_upload_bytes,
                    "fileCountDeclared": share.file_count_declared,
                    "inflightDownloads": share.inflight,
                }
            )
        if view == "admin":
            data["packagingInProgress"] = share.status == "packaging"
        return data

    def _share_event_locked(self, share: Share, view: str, event: Optional[str] = None) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "share": self._share_view_locked(share, view),
            "cache": self.cache_snapshot_locked(),
            "serverNow": self._now(),
        }
        if event:
            payload["event"] = event
        return payload

    def _broadcast_created(self, share: Share) -> None:
        with self.lock:
            targets = self._eligible_ids_locked(share) | {share.owner_id}
            recipient_payload = {"share": self._share_view_locked(share, "recipient"), "cache": self.cache_snapshot_locked(), "serverNow": self._now()}
            owner_payload = {"share": self._share_view_locked(share, "owner"), "cache": self.cache_snapshot_locked(), "serverNow": self._now()}
            owner = share.owner_id
        self.broadcast("share_created", recipient_payload, targets - {owner})
        self.broadcast("share_created", owner_payload, {owner})

    def _broadcast_updated(self, share: Share) -> None:
        with self.lock:
            targets = self._eligible_ids_locked(share)
            recipient_payload = {"share": self._share_view_locked(share, "recipient"), "cache": self.cache_snapshot_locked(), "serverNow": self._now()}
            owner_payload = {"share": self._share_view_locked(share, "owner"), "cache": self.cache_snapshot_locked(), "serverNow": self._now()}
            owner = share.owner_id
        self.broadcast("share_updated", recipient_payload, targets)
        self.broadcast("share_updated", owner_payload, {owner})

    def _validate_visibility(self, session_id: str, visibility: Any, raw_recipients: Any) -> tuple[str, set[str]]:
        if visibility not in ("all", "selected"):
            raise ApiError(400, "请选择可见对象")
        if visibility == "all":
            return "all", set()
        if not isinstance(raw_recipients, list) or not raw_recipients:
            raise ApiError(400, "请至少选择一台可见设备")
        recipients: set[str] = set()
        for rid in raw_recipients:
            if not isinstance(rid, str) or not _ID_RE.fullmatch(rid):
                raise ApiError(400, "可见设备无效")
            if rid == session_id:
                continue
            if rid not in self.sessions:
                raise ApiError(400, "所选设备已不存在，请刷新后重试")
            recipients.add(rid)
        if not recipients:
            raise ApiError(400, "请至少选择一台可见设备")
        return "selected", recipients

    def create_share(self, session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        now = self._now()
        with self.lock:
            if self.shutting_down:
                raise ApiError(503, "服务器正在关闭")
            owner = self.sessions.get(session_id)
            if owner is None:
                raise ApiError(401, "会话已失效，请刷新页面")
            visibility, recipients = self._validate_visibility(
                session_id, payload.get("visibility"), payload.get("recipients")
            )
            mode = payload.get("mode")
            if mode not in ("files", "zip"):
                raise ApiError(400, "分享方式无效")
            expiry_seconds = self._parse_expiry(payload.get("expiresInSeconds", 24 * 3600))
            max_downloads = self._parse_int(payload.get("maxDownloads", 0), "最大下载次数", 0, MAX_DOWNLOADS)
            upload_declared = self._parse_int(payload.get("uploadBytes"), "上传大小", 0, 1 << 62)
            file_count_declared = self._parse_int(payload.get("fileCount", 0), "文件数量", 0, MAX_MANIFEST_ENTRIES)
            packager: Optional[str] = None
            compressed = bool(payload.get("compress", False))
            files: list[ShareFile] = []
            zip_name = ""
            overhead = 0

            if mode == "zip":
                packager = payload.get("packager")
                if packager not in ("client", "host"):
                    raise ApiError(400, "打包方无效")
                zip_name = clean_filename(payload.get("zipName") or "分享文件.zip")
                if not zip_name.lower().endswith(".zip"):
                    zip_name += ".zip"
                if packager == "client":
                    files = self._parse_manifest(payload.get("manifest"))
                    file_count_declared = len(files)
                    if upload_declared <= 0:
                        raise ApiError(400, "上传大小无效")
                    need = upload_declared
                else:
                    if file_count_declared < 1:
                        raise ApiError(400, "文件数量无效")
                    overhead = ZIP_OVERHEAD_PER_FILE * file_count_declared + ZIP_OVERHEAD_BASE
                    need = upload_declared * 2 + overhead
            else:
                packager = None
                compressed = False
                if file_count_declared < 1:
                    raise ApiError(400, "文件数量无效")
                zip_name = ""
                need = upload_declared

            remaining = self.max_total_bytes - self.used_bytes - self.reserved_bytes
            # 只有主机负责压缩时，才会长期同时持有原始文件与压缩结果，因此才需要
            # “不超过可用缓存一半”的额外保护。其它模式只按实际预留量判断是否放得下：
            # 主机只打包不压缩仍需预留“原件 + ZIP”两份空间，但不能把半数规则误用到
            # files / 本机 ZIP / 主机 store 模式。
            if packager == "host" and compressed:
                half = max(0, remaining // 2)
                if upload_declared > half:
                    raise ApiError(
                        413,
                        f"文件过大：服务器压缩需同时保留原始文件与压缩结果，本次需上传 {human_size(upload_declared)}，超过当前可用缓存的一半（{human_size(half)}），已拒绝上传",
                    )
            if need > remaining:
                raise ApiError(
                    413,
                    f"缓存空间不足：本次需要预留 {human_size(need)}，当前可用 {human_size(max(0, remaining))}"
                    + ("；主机打包还需要额外的临时空间，请减少文件数量或增大缓存上限" if packager == "host" else "；请减少本次上传大小或增大缓存上限"),
                )
            share_id = secrets.token_hex(8)
            while share_id in self.shares:
                share_id = secrets.token_hex(8)
            directory = self.cache_dir / share_id
            directory.mkdir(parents=True, exist_ok=True)
            share = Share(
                id=share_id,
                owner_id=session_id,
                owner_name=owner.name,
                visibility=visibility,
                recipients=recipients,
                mode=mode,
                packager=packager,
                compressed=compressed,
                upload_allowance=upload_declared,
                upload_declared=upload_declared,
                file_count_declared=file_count_declared,
                expiry_seconds=expiry_seconds,
                max_downloads=max_downloads,
                reserved_remaining=need,
                created_at=now,
                draft_updated_at=now,
                directory=directory,
                zip_name=zip_name if mode == "zip" else "",
                files=files,
            )
            self.reserved_bytes += need
            self.shares[share_id] = share
            result = {
                "share": self._share_view_locked(share, "owner"),
                "cache": self.cache_snapshot_locked(),
                "limits": self.limits(),
                "serverNow": self._now(),
            }
        return result

    def upload_share_file(self, session_id: str, share_id: str, handler: "RequestHandler") -> dict[str, Any]:
        filename = clean_filename(handler.query_one("name"))
        rel_path = clean_rel_path(handler.query_one("path"), filename)
        raw_type = (handler.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        mime = raw_type if _MIME_RE.fullmatch(raw_type) else "application/octet-stream"
        raw_length = handler.headers.get("Content-Length")
        if raw_length is None:
            raise ApiError(411, "缺少 Content-Length", close=True)
        try:
            length = int(raw_length)
        except ValueError:
            raise ApiError(400, "Content-Length 无效", close=True)
        if length < 0 or length > self.config.max_file_bytes:
            raise ApiError(413, f"单个文件不能超过 {human_size(self.config.max_file_bytes)}", close=True)
        with self.lock:
            if self.shutting_down:
                raise ApiError(503, "服务器正在关闭", close=True)
            share = self.shares.get(share_id)
            if share is None or share.owner_id != session_id:
                raise ApiError(404, "分享任务不存在", close=True)
            if share.status != "uploading":
                raise ApiError(409, "该分享任务当前不能上传文件", close=True)
            if (
                share.uploaded_upload_bytes + share.pending_upload_bytes + length > share.upload_allowance
            ):
                raise ApiError(413, "上传大小超过创建分享时声明的大小", close=True)
            if len(share.uploads) + share.uploads_inflight >= share.expected_upload_count:
                raise ApiError(409, "上传文件数量超过声明数量", close=True)
            share.pending_upload_bytes += length
            share.uploads_inflight += 1
            share.draft_updated_at = self._now()
        temp_path: Optional[Path] = None
        final_path: Optional[Path] = None
        success = False
        accounted = False
        try:
            try:
                free = shutil.disk_usage(self.cache_dir).free
            except OSError:
                free = 0
            if free and free < length + self.config.min_free_bytes:
                raise ApiError(507, "主机磁盘空间不足", close=True)
            file_id = secrets.token_hex(12)
            storage = f"{file_id}.bin"
            final_path = share.directory / storage
            temp_path = share.directory / f".part-{file_id}"
            remaining = length
            try:
                with open(temp_path, "wb") as handle:
                    while remaining > 0:
                        with self.lock:
                            if self.shutting_down or self.shares.get(share_id) is not share or share.status != "uploading":
                                raise ClientDisconnected()
                        chunk = handler.rfile.read(min(CHUNK_SIZE, remaining))
                        if not chunk:
                            raise ClientDisconnected()
                        handle.write(chunk)
                        remaining -= len(chunk)
                os.replace(temp_path, final_path)
                temp_path = None
            except ClientDisconnected:
                raise ApiError(410, "分享已取消或上传已中断", close=True)
            except ConnectionError:
                raise ApiError(410, "上传已中断", close=True)
            except ApiError:
                raise
            except OSError:
                traceback.print_exc()
                raise ApiError(500, "写入文件失败，请检查主机磁盘", close=True)
            with self.lock:
                if self.shares.get(share_id) is not share or share.status != "uploading" or self.shutting_down:
                    raise ApiError(410, "分享已取消", close=True)
                used_paths = {item.path for item in share.files + share.uploads}
                path = unique_path(rel_path, used_paths)
                name = filename
                record = ShareFile(name=name, path=path, size=length, id=file_id, mime=mime, storage=storage)
                share.uploads.append(record)
                share.uploaded_upload_bytes += length
                share.pending_upload_bytes = max(0, share.pending_upload_bytes - length)
                share.uploads_inflight = max(0, share.uploads_inflight - 1)
                share.reserved_remaining = max(0, share.reserved_remaining - length)
                self.reserved_bytes = max(0, self.reserved_bytes - length)
                self.used_bytes += length
                share.draft_updated_at = self._now()
                accounted = True
                success = True
                result = {
                    "file": {"name": name, "path": path, "size": length},
                    "share": self._share_view_locked(share, "owner"),
                    "cache": self.cache_snapshot_locked(),
                }
            return result
        finally:
            if not accounted:
                with self.lock:
                    share.uploads_inflight = max(0, share.uploads_inflight - 1)
                    share.pending_upload_bytes = max(0, share.pending_upload_bytes - length)
            if not success:
                if temp_path is not None:
                    try:
                        temp_path.unlink(missing_ok=True)
                    except OSError:
                        pass
                if final_path is not None and final_path.exists():
                    try:
                        final_path.unlink(missing_ok=True)
                    except OSError:
                        pass
                self._finish_retired(share)

    def import_staged_share(
        self,
        session_id: str,
        payload: dict[str, Any],
        manifest: list[dict[str, Any]],
        staging_dir: Path,
    ) -> dict[str, Any]:
        """Create a share from files that were already copied into ``staging_dir``.

        Used by the Android host's native folder picker (SAF).  ``manifest``
        entries carry ``name``, ``path``, ``size``, ``mime`` and ``tmp`` (the
        staged file name).  Admission, reservations and finalisation reuse the
        same paths as a regular browser upload so the cache/accounting
        invariants stay identical.
        """
        if not manifest:
            raise ApiError(400, "文件夹里没有可分享的文件")
        total = 0
        for entry in manifest:
            if not isinstance(entry, dict):
                raise ApiError(400, "导入清单无效")
            tmp = entry.get("tmp")
            size = entry.get("size")
            if (
                not isinstance(tmp, str)
                or not tmp
                or "/" in tmp
                or "\\" in tmp
                or tmp in (".", "..")
            ):
                raise ApiError(400, "导入清单无效")
            if isinstance(size, bool) or not isinstance(size, int) or size < 0:
                raise ApiError(400, "导入清单无效")
            if not (staging_dir / tmp).is_file():
                raise ApiError(400, "导入文件缺失，请重试")
            total += size

        create_payload = dict(payload)
        create_payload["uploadBytes"] = total
        create_payload["fileCount"] = len(manifest)
        created = self.create_share(session_id, create_payload)
        share_id = created["share"]["id"]
        try:
            with self.lock:
                share = self.shares.get(share_id)
                if share is None or share.status != "uploading" or self.shutting_down:
                    raise ApiError(410, "分享已取消")
                used_paths = {item.path for item in share.files + share.uploads}
                for entry in manifest:
                    name = clean_filename(entry.get("name"))
                    path = unique_path(clean_rel_path(entry.get("path"), name), used_paths)
                    raw_mime = str(entry.get("mime") or "").split(";", 1)[0].strip().lower()
                    mime = raw_mime if _MIME_RE.fullmatch(raw_mime) else "application/octet-stream"
                    size = int(entry["size"])
                    file_id = secrets.token_hex(12)
                    storage = f"{file_id}.bin"
                    os.replace(staging_dir / entry["tmp"], share.directory / storage)
                    share.uploads.append(
                        ShareFile(name=name, path=path, size=size, id=file_id, mime=mime, storage=storage)
                    )
                    share.uploaded_upload_bytes += size
                    share.reserved_remaining = max(0, share.reserved_remaining - size)
                    self.reserved_bytes = max(0, self.reserved_bytes - size)
                    self.used_bytes += size
                share.draft_updated_at = self._now()
            return self.finalize_share(session_id, share_id)
        except Exception:
            self.end_share(share_id, "owner_cancelled")
            raise

    def import_android_folder(
        self,
        session_id: str,
        payload: dict[str, Any],
        bridge: Any,
        *,
        pick_timeout: float = 180.0,
    ) -> dict[str, Any]:
        """Ask the Android host to pick a folder and create a share from it.

        ``bridge`` is the ``android_folder`` Chaquopy module (injectable for
        tests).  The request blocks the HTTP handler thread while the user is in
        the system picker; only one such request may be pending at a time.
        """
        if not self._android_pick_lock.acquire(blocking=False):
            raise ApiError(409, "已有文件夹选择请求正在进行，请稍候")
        try:
            with self.lock:
                if self.shutting_down:
                    raise ApiError(503, "服务器正在关闭")
                if session_id not in self.sessions:
                    raise ApiError(401, "会话已失效，请刷新页面")
                self._validate_visibility(session_id, payload.get("visibility"), payload.get("recipients"))
                self._parse_expiry(payload.get("expiresInSeconds", 24 * 3600))
                self._parse_int(payload.get("maxDownloads", 0), "最大下载次数", 0, MAX_DOWNLOADS)
            mode = payload.get("mode") or "zip"
            if mode not in ("zip", "files"):
                raise ApiError(400, "分享方式无效")

            try:
                tree_uri = bridge.pick_folder(pick_timeout)
            except TimeoutError:
                raise ApiError(504, "等待选择文件夹超时，请重试")
            except RuntimeError as exc:
                raise ApiError(409, str(exc) or "已有文件夹选择请求正在进行")
            if not tree_uri:
                raise ApiError(409, "已取消选择文件夹")

            staging = self.cache_dir / f".import-{secrets.token_hex(8)}"
            try:
                try:
                    data = bridge.import_tree(tree_uri, str(staging))
                except RuntimeError as exc:
                    raise ApiError(400, str(exc) or "读取文件夹失败")
                manifest = data.get("files") or []
                folder_name = clean_name(data.get("folder"), "分享文件夹", 120)
                create_payload: dict[str, Any] = {
                    "visibility": payload.get("visibility"),
                    "recipients": payload.get("recipients") or [],
                    "expiresInSeconds": payload.get("expiresInSeconds", 24 * 3600),
                    "maxDownloads": payload.get("maxDownloads", 0),
                    "compress": bool(payload.get("compress", False)),
                }
                if mode == "zip":
                    create_payload["mode"] = "zip"
                    create_payload["packager"] = "host"
                    create_payload["zipName"] = payload.get("zipName") or f"{folder_name}.zip"
                else:
                    create_payload["mode"] = "files"
                    create_payload["packager"] = None
                    create_payload["compress"] = False
                result = self.import_staged_share(session_id, create_payload, list(manifest), staging)
                result["folder"] = folder_name
                return result
            finally:
                try:
                    bridge.release_tree(tree_uri)
                except Exception:
                    pass
                shutil.rmtree(staging, ignore_errors=True)
        finally:
            self._android_pick_lock.release()

    def _finish_retired(self, share: Share) -> None:
        cleanup: Optional[Path] = None
        with self.lock:
            if share.ended and share.active_reads == 0 and share.uploads_inflight == 0 and share.pending_upload_bytes == 0:
                self.retired_shares.pop(share.id, None)
                cleanup = share.directory
        if cleanup is not None:
            shutil.rmtree(cleanup, ignore_errors=True)

    def finalize_share(self, session_id: str, share_id: str) -> dict[str, Any]:
        raw_snapshot: list[ShareFile] = []
        with self.lock:
            if self.shutting_down:
                raise ApiError(503, "服务器正在关闭")
            share = self.shares.get(share_id)
            if share is None or share.owner_id != session_id:
                raise ApiError(404, "分享任务不存在")
            if share.status != "uploading":
                raise ApiError(409, "分享任务当前不能完成")
            if share.uploads_inflight > 0 or share.pending_upload_bytes > 0:
                raise ApiError(409, "仍有文件正在上传，请稍候")
            if share.uploaded_upload_bytes != share.upload_allowance or len(share.uploads) != share.expected_upload_count:
                raise ApiError(400, "上传未完成或文件数量与声明不一致")
            if share.mode == "zip" and share.packager == "client":
                if len(share.uploads) != 1:
                    raise ApiError(400, "打包文件数量无效")
                upload = share.uploads[0]
                share.zip_storage = upload.storage
                share.zip_size = upload.size
                share.uploads = []
                if share.reserved_remaining:
                    self.reserved_bytes = max(0, self.reserved_bytes - share.reserved_remaining)
                    share.reserved_remaining = 0
            elif share.mode == "zip" and share.packager == "host":
                share.status = "packaging"
                share.draft_updated_at = self._now()
                raw_snapshot = list(share.uploads)
                zip_name = share.zip_name or "分享文件.zip"
                raw_total = sum(u.size for u in raw_snapshot)
                overhead = share.reserved_remaining
            else:
                share.files = [
                    ShareFile(name=u.name, path=u.path, size=u.size, id=u.id, mime=u.mime, storage=u.storage)
                    for u in share.uploads
                ]
                if share.reserved_remaining:
                    self.reserved_bytes = max(0, self.reserved_bytes - share.reserved_remaining)
                    share.reserved_remaining = 0

        if share.mode == "zip" and share.packager == "host":
            zip_tmp = share.directory / f".package-{secrets.token_hex(6)}.zip.tmp"
            zip_final = share.directory / "package.zip"
            try:
                used_names: set[str] = set()
                method = zipfile.ZIP_DEFLATED if share.compressed else zipfile.ZIP_STORED
                kwargs: dict[str, Any] = {"allowZip64": True, "compression": method}
                if share.compressed:
                    kwargs["compresslevel"] = 6
                with zipfile.ZipFile(zip_tmp, "w", **kwargs) as archive:
                    for item in raw_snapshot:
                        arcname = unique_path(item.path, used_names)
                        archive.write(share.directory / item.storage, arcname=arcname)
                os.replace(zip_tmp, zip_final)
                zip_size = zip_final.stat().st_size
            except Exception:
                traceback.print_exc()
                try:
                    zip_tmp.unlink(missing_ok=True)
                except OSError:
                    pass
                self.end_share(share_id, "packaging_failed")
                raise ApiError(500, "主机打包失败，分享已取消")
            with self.lock:
                if self.shares.get(share_id) is not share or share.status != "packaging" or self.shutting_down:
                    try:
                        zip_final.unlink(missing_ok=True)
                    except OSError:
                        pass
                    raise ApiError(410, "分享已取消")
                share.files = [
                    ShareFile(name=u.name, path=u.path, size=u.size, id=u.id, mime=u.mime)
                    for u in raw_snapshot
                ]
                share.zip_storage = "package.zip"
                share.zip_size = zip_size
                share.uploads = []
                self.used_bytes = max(0, self.used_bytes - raw_total + zip_size)
                self.reserved_bytes = max(0, self.reserved_bytes - overhead)
                share.reserved_remaining = 0
                for item in raw_snapshot:
                    try:
                        (share.directory / item.storage).unlink(missing_ok=True)
                    except OSError:
                        pass
            # status/expiry are set below

        with self.lock:
            share = self.shares.get(share_id)
            if share is None or share.owner_id != session_id:
                raise ApiError(404, "分享任务不存在")
            now = self._now()
            share.status = "active"
            share.ready_at = now
            share.expires_at = None if share.expiry_seconds is None else now + share.expiry_seconds * 1000
            share.draft_updated_at = now
            result = {
                "share": self._share_view_locked(share, "owner"),
                "cache": self.cache_snapshot_locked(),
                "serverNow": self._now(),
            }
        self._broadcast_created(share)
        return result

    def edit_share(self, session_id: str, share_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            if self.shutting_down:
                raise ApiError(503, "服务器正在关闭")
            share = self.shares.get(share_id)
            if share is None or share.owner_id != session_id:
                raise ApiError(404, "分享任务不存在")
            if share.status != "active":
                raise ApiError(409, "只有可下载中的分享可以编辑")
            now = self._now()
            old_eligible = self._eligible_ids_locked(share)
            visibility, recipients = share.visibility, set(share.recipients)
            if "visibility" in payload or "recipients" in payload:
                visibility, recipients = self._validate_visibility(
                    session_id, payload.get("visibility", share.visibility), payload.get("recipients", sorted(share.recipients))
                )
            max_downloads = share.max_downloads
            if "maxDownloads" in payload:
                max_downloads = self._parse_int(payload.get("maxDownloads"), "最大下载次数", 0, MAX_DOWNLOADS)
                active_slots = share.download_count + share.inflight
                if max_downloads > 0 and max_downloads < active_slots:
                    raise ApiError(409, f"下载次数不能低于已下载和正在下载的总数（{active_slots}）")
                if max_downloads > 0 and max_downloads == active_slots and share.inflight == 0:
                    raise ApiError(409, "新的下载次数已经用完，请直接停止分享")
            expiry_seconds, expires_at = share.expiry_seconds, share.expires_at
            if "expiresInSeconds" in payload:
                expiry_seconds = self._parse_expiry(payload.get("expiresInSeconds"))
                expires_at = None if expiry_seconds is None else now + expiry_seconds * 1000
                if expires_at is not None and expires_at <= now:
                    raise ApiError(400, "有效期必须晚于当前时间")
            share.visibility, share.recipients = visibility, recipients
            share.max_downloads = max_downloads
            share.expiry_seconds, share.expires_at = expiry_seconds, expires_at
            share.draft_updated_at = now
            new_eligible = self._eligible_ids_locked(share)
            added = new_eligible - old_eligible
            removed = old_eligible - new_eligible
            remaining = new_eligible & old_eligible
            owner = share.owner_id
            recipient_payload = {"share": self._share_view_locked(share, "recipient"), "cache": self.cache_snapshot_locked(), "serverNow": now}
            owner_payload = {"share": self._share_view_locked(share, "owner"), "cache": self.cache_snapshot_locked(), "serverNow": now}
            removal_payload = {"id": share.id, "reason": "access_revoked", "cache": self.cache_snapshot_locked(), "serverNow": now}
            result = {"share": owner_payload["share"], "cache": owner_payload["cache"], "serverNow": now}
        if added:
            self.broadcast("share_created", recipient_payload, added)
        if removed:
            self.broadcast("share_removed", removal_payload, removed)
        if remaining:
            self.broadcast("share_updated", recipient_payload, remaining)
        self.broadcast("share_updated", owner_payload, {owner})
        return result

    def end_share(self, share_id: str, reason: str) -> bool:
        cleanup: Optional[Path] = None
        targets: set[str] = set()
        with self.lock:
            share = self.shares.pop(share_id, None)
            if share is None:
                return False
            was_public = share.ready_at is not None
            share.ended = True
            share.end_reason = reason
            if share.reserved_remaining:
                self.reserved_bytes = max(0, self.reserved_bytes - share.reserved_remaining)
                share.reserved_remaining = 0
            self.used_bytes = max(0, self.used_bytes - share.used_bytes)
            if was_public:
                targets = self._eligible_ids_locked(share) | {share.owner_id}
            else:
                targets = {share.owner_id}
            if share.active_reads > 0 or share.uploads_inflight > 0 or share.pending_upload_bytes > 0:
                self.retired_shares[share_id] = share
            else:
                cleanup = share.directory
            payload = {"id": share_id, "reason": reason, "cache": self.cache_snapshot_locked(), "serverNow": self._now()}
        if cleanup is not None:
            shutil.rmtree(cleanup, ignore_errors=True)
        if targets:
            self.broadcast("share_removed", payload, targets)
        return True

    def delete_share(self, session_id: str, share_id: str) -> list[str]:
        with self.lock:
            share = self.shares.get(share_id)
            if share is None or share.owner_id != session_id:
                raise ApiError(404, "分享任务不存在")
            is_public = share.ready_at is not None
        reason = "owner_stopped" if is_public else "owner_cancelled"
        self.end_share(share_id, reason)
        return [share_id]

    def admin_stop_share(self, share_id: str) -> list[str]:
        with self.lock:
            share = self.shares.get(share_id)
            if share is None:
                raise ApiError(404, "分享任务不存在")
            reason = "admin_stopped"
        self.end_share(share_id, reason)
        return [share_id]

    def admin_stop_all(self) -> list[str]:
        with self.lock:
            ids = list(self.shares.keys())
        for share_id in ids:
            self.end_share(share_id, "admin_stopped")
        return ids

    def update_settings(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            value = self._parse_int(payload.get("maxTotalBytes"), "缓存上限", ADMIN_MIN_CACHE_BYTES, ADMIN_MAX_CACHE_BYTES)
            old = self.max_total_bytes
            self.max_total_bytes = value
            try:
                self._save_settings_locked()
            except OSError as exc:
                self.max_total_bytes = old
                raise ApiError(500, f"保存设置失败：{exc}")
            data = self._cache_event_locked()
        self.broadcast("settings", data)
        return data

    # ---------------------------------------------------------------- downloads
    def _reserve_download(self, session_id: str, share_id: str, file_id: Optional[str]) -> tuple[Share, Path, str, int]:
        with self.lock:
            share = self.shares.get(share_id)
            if share is None or share.ended or share.status != "active":
                raise ApiError(410, "分享已结束")
            if not self._is_eligible_locked(share, session_id):
                raise ApiError(404, "分享不存在或你无权查看")
            now = self._now()
            if share.expires_at is not None and now >= share.expires_at:
                raise ApiError(410, "分享已过期")
            if share.max_downloads > 0 and share.download_count + share.inflight >= share.max_downloads:
                raise ApiError(410, "下载次数已用完")
            if share.mode == "zip":
                if file_id is not None or not share.zip_storage:
                    raise ApiError(404, "文件不存在")
                storage, name, size = share.zip_storage, share.zip_name or "分享文件.zip", share.zip_size
            else:
                if file_id is None:
                    raise ApiError(404, "文件不存在")
                target = next((u for u in share.uploads if u.id == file_id), None)
                if target is None:
                    raise ApiError(404, "文件不存在")
                storage, name, size = target.storage, target.name, target.size
            path = share.directory / storage
            if not path.is_file():
                raise ApiError(404, "文件不存在")
            share.inflight += 1
            share.active_reads += 1
            return share, path, name, size

    def _download_allowed(self, share: Share, session_id: str) -> bool:
        with self.lock:
            if self.shutting_down or self.shares.get(share.id) is not share or share.ended or share.status != "active":
                return False
            if not self._is_eligible_locked(share, session_id):
                return False
            return share.expires_at is None or self._now() < share.expires_at

    def _release_download(self, share: Share, completed: bool) -> None:
        quota_end = False
        updated = False
        cleanup: Optional[Path] = None
        with self.lock:
            share.active_reads = max(0, share.active_reads - 1)
            share.inflight = max(0, share.inflight - 1)
            if completed:
                still_active = self.shares.get(share.id) is share and not share.ended
                if still_active:
                    share.download_count += 1
                    updated = True
                    if share.max_downloads > 0 and share.download_count >= share.max_downloads and share.inflight == 0:
                        quota_end = True
            if share.ended:
                if share.active_reads == 0 and share.uploads_inflight == 0 and share.pending_upload_bytes == 0:
                    self.retired_shares.pop(share.id, None)
                    cleanup = share.directory
        if cleanup is not None:
            shutil.rmtree(cleanup, ignore_errors=True)
        if quota_end:
            self.end_share(share.id, "limit_reached")
        elif updated:
            self._broadcast_updated(share)

    def serve_share_download(self, handler: "RequestHandler", session_id: str, share_id: str, file_id: Optional[str]) -> None:
        share, path, name, size = self._reserve_download(session_id, share_id, file_id)
        completed = False
        try:
            try:
                handle = open(path, "rb")
            except OSError:
                raise ApiError(404, "文件不存在")
            with handle:
                handler.start_download(name, size)
                remaining = size
                while remaining > 0:
                    if not self._download_allowed(share, session_id):
                        raise DownloadInterrupted()
                    chunk = handle.read(min(CHUNK_SIZE, remaining))
                    if not chunk:
                        break
                    handler.wfile.write(chunk)
                    remaining -= len(chunk)
                completed = remaining == 0
        except DownloadInterrupted:
            completed = False
            handler.close_connection = True
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            completed = False
            handler.close_connection = True
        finally:
            self._release_download(share, completed)

    # --------------------------------------------------------------------- state
    def get_state(self, session_id: str, local: bool = False) -> dict[str, Any]:
        now = self._now()
        with self.lock:
            session = self.sessions.get(session_id)
            if session is None:
                raise ApiError(401, "会话已失效，请刷新页面")
            devices = [s.public() for s in self.sessions.values() if s.subs and s.id != session_id]
            devices.sort(key=lambda d: d["name"])
            received = [
                self._share_view_locked(s, "recipient", now)
                for s in self.shares.values()
                if s.status == "active"
                and self._is_eligible_locked(s, session_id)
                and (s.expires_at is None or s.expires_at > now)
            ]
            mine = [self._share_view_locked(s, "owner", now) for s in self.shares.values() if s.owner_id == session_id]
            received.sort(key=lambda s: s["createdAt"], reverse=True)
            mine.sort(key=lambda s: s["createdAt"], reverse=True)
            data = {
                "self": session.public(),
                "devices": devices,
                "received": received,
                "mine": mine,
                "limits": self.limits(),
                "urls": self.lan_urls(),
                "host": self.host_info(),
                "cache": self.cache_snapshot_locked(),
                "version": VERSION,
                "serverNow": now,
                "shuttingDown": self.shutting_down,
                "localClient": bool(local),
            }
        return data

    def admin_state(self) -> dict[str, Any]:
        now = self._now()
        with self.lock:
            shares = [self._share_view_locked(s, "admin", now) for s in self.shares.values()]
            shares.sort(key=lambda s: s["createdAt"], reverse=True)
            return {
                "serverNow": now,
                "version": VERSION,
                "urls": self.lan_urls(),
                "host": self.host_info(),
                "cache": self.cache_snapshot_locked(),
                "limits": self.limits(),
                "shares": shares,
                "onlineCount": sum(1 for s in self.sessions.values() if s.subs),
                "shuttingDown": self.shutting_down,
            }

    def begin_shutdown(self) -> dict[str, Any]:
        with self.lock:
            if self.shutting_down:
                raise ApiError(409, "服务器正在关闭")
            self.shutting_down = True
            ids = list(self.shares.keys())
        self.broadcast("server_shutdown", {"reason": "shutdown"})
        for share_id in ids:
            self.end_share(share_id, "shutdown")
        deadline = time.time() + 3.0
        while time.time() < deadline:
            with self.lock:
                pending = bool(self.retired_shares)
                live_uploads = any(s.uploads_inflight > 0 or s.pending_upload_bytes > 0 for s in self.retired_shares.values())
            if not pending and not live_uploads:
                break
            time.sleep(0.03)
        with self.lock:
            leftovers = list(self.retired_shares.values())
            self.retired_shares.clear()
            cache = self.cache_snapshot_locked()
        for share in leftovers:
            shutil.rmtree(share.directory, ignore_errors=True)
        return {"stopped": len(ids), "cache": cache}

    # ---------------------------------------------------------------------- URLs
    def lan_urls(self) -> list[str]:
        host, port = self.config.host, self.config.port
        if host not in ("0.0.0.0", "", "::"):
            return [f"http://{host}:{port}"]
        return [f"http://{ip}:{port}" for ip in discover_lan_ips()]


class AppServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 64

    def __init__(self, address: tuple[str, int], app: App):
        self.app = app
        self._shutdown_started = False
        self._shutdown_lock = threading.Lock()
        super().__init__(address, RequestHandler)

    def request_shutdown(self) -> None:
        with self._shutdown_lock:
            if self._shutdown_started:
                return
            self._shutdown_started = True

        def worker() -> None:
            time.sleep(0.35)
            self.shutdown()

        threading.Thread(target=worker, name="landrop-shutdown", daemon=True).start()

    def handle_error(self, request: Any, client_address: Any) -> None:
        exc = sys.exc_info()[1]
        # Browsers routinely reset keep-alive connections during shutdown or
        # page navigation. That is not an application error worth a traceback.
        if isinstance(exc, (ConnectionError, TimeoutError)):
            return
        super().handle_error(request, client_address)


class RequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = f"{APP_NAME}/{VERSION}"
    sys_version = ""

    def version_string(self) -> str:
        return self.server_version

    @property
    def app(self) -> App:
        return self.server.app  # type: ignore[attr-defined]

    def log_message(self, fmt: str, *args: Any) -> None:
        if os.environ.get("LANDROP_DEBUG"):
            print(f"[landrop] {self.address_string()} {fmt % args}", flush=True)

    @property
    def query(self) -> dict[str, list[str]]:
        return urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query, keep_blank_values=True)

    def query_one(self, key: str, default: str = "") -> str:
        values = self.query.get(key)
        return values[0] if values else default

    def _is_local_request(self) -> bool:
        """True when the HTTP client is the host machine itself (loopback or one
        of the host's own LAN addresses).  Used to offer the Android-only native
        folder picker only to the phone's own browser."""
        address = self.client_address[0] if self.client_address else ""
        if address in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
            return True
        if self.app.config.host_platform != "android":
            return False
        try:
            for url in self.app.lan_urls():
                if urllib.parse.urlsplit(url).hostname == address:
                    return True
        except Exception:
            pass
        return False

    def _safe(self, callback: Any) -> None:
        self._responded = False
        try:
            callback()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True
        except ApiError as exc:
            if os.environ.get("LANDROP_DEBUG"):
                print(f"[landrop] ApiError {exc.status}: {exc.message}", flush=True)
            if not self._responded:
                try:
                    self.send_json(exc.status, {"error": exc.message}, close=exc.close)
                except OSError:
                    self.close_connection = True
            else:
                self.close_connection = True
        except Exception:
            traceback.print_exc()
            if not self._responded:
                try:
                    self.send_json(500, {"error": "服务器内部错误"}, close=True)
                except OSError:
                    self.close_connection = True
            else:
                self.close_connection = True

    def send_json(self, status: int, payload: Any, close: bool = False) -> None:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self._responded = True
        self.close_connection = True
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def require_auth(self, close: bool = False) -> str:
        session_id = self.app.authenticate(self.headers.get("X-Client-Id"), self.headers.get("X-Client-Token"))
        if session_id is None:
            raise ApiError(401, "会话已失效，请刷新页面", close=close)
        return session_id

    def require_query_auth(self) -> str:
        session_id = self.app.authenticate(self.query_one("client"), self.query_one("token"))
        if session_id is None:
            raise ApiError(401, "会话已失效，请刷新页面")
        return session_id

    def require_admin(self) -> None:
        key = self.headers.get("X-Admin-Key") or ""
        if not key or not hmac.compare_digest(key, self.app.admin_key):
            raise ApiError(401, "管理密钥无效或已失效")

    def read_json(self) -> dict[str, Any]:
        raw_length = self.headers.get("Content-Length")
        try:
            length = int(raw_length) if raw_length is not None else 0
        except ValueError:
            raise ApiError(400, "Content-Length 无效", close=True)
        if length < 0 or length > MAX_JSON_BYTES:
            raise ApiError(413, "请求内容过大", close=True)
        raw = self.rfile.read(length) if length else b""
        if len(raw) != length:
            raise ApiError(400, "请求不完整", close=True)
        if not raw:
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ApiError(400, "请求格式错误")
        if not isinstance(data, dict):
            raise ApiError(400, "请求格式错误")
        return data

    def start_download(self, filename: str, length: int) -> None:
        self._responded = True
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(length))
        self.send_header("Content-Disposition", content_disposition(filename))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "sandbox")
        self.send_header("Connection", "close")
        self.end_headers()

    def do_HEAD(self) -> None:
        self._safe(self.route_get)

    def do_GET(self) -> None:
        self._safe(self.route_get)

    def do_POST(self) -> None:
        self._safe(self.route_post)

    def do_PATCH(self) -> None:
        self._safe(self.route_patch)

    def do_DELETE(self) -> None:
        self._safe(self.route_delete)

    # -------------------------------------------------------------------- routing
    def route_get(self) -> None:
        path = urllib.parse.urlsplit(self.path).path
        if path == "/api/health":
            self.send_json(200, {"status": "ok", "version": VERSION, "name": APP_NAME})
            return
        if path == "/api/state":
            self.send_json(200, self.app.get_state(self.require_auth(), local=self._is_local_request()))
            return
        if path == "/api/events":
            self.serve_events(self.require_query_auth())
            return
        if path == "/api/admin/state":
            self.require_admin()
            self.send_json(200, self.app.admin_state())
            return
        match = re.fullmatch(r"/api/shares/([A-Za-z0-9_-]+)/download", path)
        if match:
            self.app.serve_share_download(self, self.require_query_auth(), match.group(1), None)
            return
        match = re.fullmatch(r"/api/shares/([A-Za-z0-9_-]+)/files/([A-Za-z0-9_-]+)/download", path)
        if match:
            self.app.serve_share_download(self, self.require_query_auth(), match.group(1), match.group(2))
            return
        if path.startswith("/api/"):
            raise ApiError(404, "接口不存在")
        self.serve_static(path)

    def route_post(self) -> None:
        path = urllib.parse.urlsplit(self.path).path
        if path == "/api/session":
            self.send_json(200, self.app.register_session(self.read_json()))
            return
        if path == "/api/shares":
            self.send_json(201, self.app.create_share(self.require_auth(close=True), self.read_json()))
            return
        if path == "/api/shares/from-android-folder":
            if not self._is_local_request():
                raise ApiError(403, "请在手机本机的浏览器中操作", close=True)
            if self.app.config.host_platform != "android":
                raise ApiError(400, "只有 Android 主机 App 支持直接选择文件夹", close=True)
            bridge = _android_folder_bridge()
            if bridge is None:
                raise ApiError(503, "Android 文件夹选择器不可用，请确认 App 已正确启动", close=True)
            result = self.app.import_android_folder(self.require_auth(close=True), self.read_json(), bridge)
            self.send_json(200, result)
            return
        match = re.fullmatch(r"/api/shares/([A-Za-z0-9_-]+)/files", path)
        if match:
            self.send_json(201, self.app.upload_share_file(self.require_auth(close=True), match.group(1), self))
            return
        match = re.fullmatch(r"/api/shares/([A-Za-z0-9_-]+)/complete", path)
        if match:
            self.read_json()
            self.send_json(200, self.app.finalize_share(self.require_auth(close=True), match.group(1)))
            return
        if path == "/api/admin/shares/stop-all":
            self.require_admin()
            ids = self.app.admin_stop_all()
            self.send_json(200, {"stopped": ids, "cache": self.app.cache_snapshot_locked()})
            return
        match = re.fullmatch(r"/api/admin/shares/([A-Za-z0-9_-]+)/stop", path)
        if match:
            self.require_admin()
            ids = self.app.admin_stop_share(match.group(1))
            self.send_json(200, {"stopped": ids, "cache": self.app.cache_snapshot_locked()})
            return
        if path == "/api/admin/shutdown":
            self.require_admin()
            result = self.app.begin_shutdown()
            self.send_json(200, {"ok": True, **result})
            self.server.request_shutdown()
            return
        raise ApiError(404, "接口不存在", close=True)

    def route_patch(self) -> None:
        path = urllib.parse.urlsplit(self.path).path
        if path == "/api/session":
            session_id = self.require_auth(close=True)
            self.send_json(200, self.app.rename_session(session_id, self.read_json().get("name")))
            return
        match = re.fullmatch(r"/api/shares/([A-Za-z0-9_-]+)", path)
        if match:
            session_id = self.require_auth(close=True)
            self.send_json(200, self.app.edit_share(session_id, match.group(1), self.read_json()))
            return
        if path == "/api/admin/settings":
            self.require_admin()
            self.send_json(200, self.app.update_settings(self.read_json()))
            return
        raise ApiError(404, "接口不存在", close=True)

    def route_delete(self) -> None:
        path = urllib.parse.urlsplit(self.path).path
        match = re.fullmatch(r"/api/shares/([A-Za-z0-9_-]+)", path)
        if match:
            ids = self.app.delete_share(self.require_auth(), match.group(1))
            self.send_json(200, {"ended": ids, "cache": self.app.cache_snapshot_locked()})
            return
        raise ApiError(404, "接口不存在")

    # ----------------------------------------------------------------------- SSE
    def serve_events(self, session_id: str) -> None:
        target_queue = self.app.sse_attach(session_id)
        try:
            self._responded = True
            self.close_connection = True
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache, no-transform")
            self.send_header("X-Accel-Buffering", "no")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(b"retry: 2000\n\n")
            self.wfile.flush()
            while True:
                try:
                    message = target_queue.get(timeout=self.app.config.sse_ping_seconds)
                except queue.Empty:
                    message = ": ping\n\n"
                if message is None:
                    break
                self.wfile.write(message.encode("utf-8"))
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            self.close_connection = True
            self.app.sse_detach(session_id, target_queue)

    # -------------------------------------------------------------------- static
    def serve_static(self, path: str) -> None:
        web_dir = self.app.config.web_dir
        if path in ("/", "/index.html"):
            file_path = web_dir / "index.html"
        elif path in ("/admin", "/admin/", "/admin.html"):
            file_path = web_dir / "admin.html"
        elif path.startswith("/assets/"):
            name = urllib.parse.unquote(path[len("/assets/") :])
            if name not in ASSETS:
                raise ApiError(404, "页面不存在")
            file_path = web_dir / "assets" / name
        elif path == "/favicon.ico":
            self._responded = True
            self.close_connection = False
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        else:
            raise ApiError(404, "页面不存在")
        try:
            data = file_path.read_bytes()
        except OSError:
            raise ApiError(404, "页面不存在")
        ctype = ASSET_MIME.get(file_path.suffix.lower(), "application/octet-stream")
        self._responded = True
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)


def bind_server(app: App, host: str, port: int, attempts: int = 20) -> AppServer:
    if port == 0:
        return AppServer((host, 0), app)
    last_error: Optional[OSError] = None
    for candidate in range(port, min(65535, port + attempts - 1) + 1):
        try:
            return AppServer((host, candidate), app)
        except OSError as exc:
            last_error = exc
            if exc.errno not in (errno.EADDRINUSE, 10048, 98):
                raise
    if last_error is not None:
        raise last_error
    raise OSError("no free port found")


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="LanDrop", description="Local-network temporary file sharing in the browser.")
    parser.add_argument("--host", default="0.0.0.0", help="bind address (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="port (0 picks a free port)")
    parser.add_argument("--no-open", action="store_true", help="do not open the admin page automatically")
    parser.add_argument("--data-dir", default=None, help="directory for cache and saved settings")
    parser.add_argument("--max-file-gb", type=float, default=5.0, help="per-file limit in GiB")
    parser.add_argument("--max-total-gb", type=float, default=None, help="initial cache limit in GiB (saved admin setting wins)")
    return parser.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    web_dir = asset_root() / "web"
    if not (web_dir / "index.html").is_file():
        print(f"ERROR: web assets not found at {web_dir}", file=sys.stderr)
        return 1
    data_dir = Path(args.data_dir).expanduser().resolve() if args.data_dir else runtime_root() / "data"
    initial_total = int((args.max_total_gb if args.max_total_gb is not None else 20.0) * 1024**3)
    config = Config(
        host=args.host,
        port=max(0, min(65535, args.port)),
        data_dir=data_dir,
        web_dir=web_dir,
        max_file_bytes=max(1, int(args.max_file_gb * 1024**3)),
        max_total_bytes=max(1, initial_total),
    )
    try:
        app = App(config)
    except OSError as exc:
        print(f"ERROR: cannot prepare data directory: {exc}", file=sys.stderr)
        return 1
    try:
        httpd = bind_server(app, config.host, config.port)
    except OSError as exc:
        print(f"ERROR: cannot listen on {config.host}:{config.port}: {exc}", file=sys.stderr)
        return 1
    config.port = int(httpd.server_address[1])
    app.start()
    local_url = f"http://localhost:{config.port}/"
    admin_url = f"http://localhost:{config.port}/admin#key={app.admin_key}"
    urls = app.lan_urls()
    print("=" * 64)
    print(f"  {APP_NAME} {VERSION} is running")
    print(f"  Share page   : {local_url}")
    if urls:
        for url in urls:
            print(f"  Other devices: {url}/")
    else:
        print("  Other devices: no LAN address detected")
    print(f"  Admin page   : {admin_url}")
    print("  Keep this window open. Press Ctrl+C to stop.")
    print("=" * 64)
    sys.stdout.flush()
    if not args.no_open:
        try:
            webbrowser.open(admin_url)
        except Exception:
            pass
    try:
        httpd.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        print("\nStopping...")
    finally:
        try:
            if not app.shutting_down:
                app.begin_shutdown()
        except Exception:
            traceback.print_exc()
        app.stop()
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
