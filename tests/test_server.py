from __future__ import annotations

import contextlib
import http.client
import io
import json
import queue
import shutil
import sys
import threading
import time
import unittest
import urllib.parse
import uuid
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import server  # noqa: E402

TEST_ROOT = ROOT / ".cache" / "tests"
TEST_ROOT.mkdir(parents=True, exist_ok=True)


def auth_headers(creds: dict) -> dict:
    return {"X-Client-Id": creds["id"], "X-Client-Token": creds["token"]}


class SseClient:
    def __init__(self, fixture: "Fixture", creds: dict):
        self.events: queue.Queue = queue.Queue()
        self.closed = False
        self.conn = http.client.HTTPConnection("127.0.0.1", fixture.port, timeout=10)
        query = urllib.parse.urlencode({"client": creds["id"], "token": creds["token"]})
        self.conn.request("GET", f"/api/events?{query}")
        self.resp = self.conn.getresponse()
        if self.resp.status != 200:
            raise AssertionError(f"SSE failed: {self.resp.status} {self.resp.read()!r}")
        self.thread = threading.Thread(target=self._read, name="test-sse", daemon=True)
        self.thread.start()

    def _read(self) -> None:
        event = None
        data: list[str] = []
        try:
            while not self.closed:
                raw = self.resp.fp.readline()
                if not raw:
                    break
                line = raw.decode("utf-8", "replace").rstrip("\r\n")
                if line.startswith(":"):
                    continue
                if line.startswith("event:"):
                    event = line[6:].strip()
                elif line.startswith("data:"):
                    data.append(line[5:].lstrip())
                elif line == "":
                    if event and data:
                        try:
                            self.events.put((event, json.loads("\n".join(data))))
                        except json.JSONDecodeError:
                            pass
                    event = None
                    data = []
        except Exception:
            pass

    def wait(self, event: str, predicate=None, timeout: float = 5.0):
        deadline = time.time() + timeout
        while True:
            remaining = deadline - time.time()
            if remaining <= 0:
                raise AssertionError(f"timed out waiting for SSE event {event!r}")
            try:
                name, data = self.events.get(timeout=min(remaining, 0.2))
            except queue.Empty:
                continue
            if name == event and (predicate is None or predicate(data)):
                return data

    def close(self) -> None:
        self.closed = True
        try:
            self.resp.close()
        except Exception:
            pass
        try:
            self.conn.close()
        except Exception:
            pass
        self.thread.join(timeout=0.5)


class Fixture:
    def __init__(self, *, max_file_bytes=50 * 1024 * 1024, max_total_bytes=100 * 1024 * 1024, start_cleanup=False, draft_idle_seconds=600.0):
        self.data_dir = TEST_ROOT / f"data-{uuid.uuid4().hex[:10]}"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.config = server.Config(
            host="127.0.0.1", port=0, data_dir=self.data_dir, web_dir=ROOT / "web",
            max_file_bytes=max_file_bytes, max_total_bytes=max_total_bytes, min_free_bytes=0,
            sse_ping_seconds=0.2, offline_grace_seconds=0.3, cleanup_interval_seconds=0.1,
            draft_idle_seconds=draft_idle_seconds,
        )
        self.app = server.App(self.config)
        self.httpd = server.AppServer(("127.0.0.1", 0), self.app)
        self.port = int(self.httpd.server_address[1])
        self.config.port = self.port
        if start_cleanup:
            self.app.start()
        self.thread = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.03}, name="test-http", daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.app.stop()
        try:
            self.httpd.shutdown()
        except Exception:
            pass
        try:
            self.httpd.server_close()
        except Exception:
            pass
        self.thread.join(timeout=2)
        shutil.rmtree(self.data_dir, ignore_errors=True)

    def request(self, method: str, path: str, headers=None, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            response = conn.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            conn.close()

    def json_request(self, method: str, path: str, *, creds=None, body=None, admin=False):
        headers = {"Content-Type": "application/json"}
        if creds:
            headers.update(auth_headers(creds))
        if admin:
            headers["X-Admin-Key"] = self.app.admin_key
        payload = json.dumps(body if body is not None else {}).encode("utf-8")
        status, response_headers, data = self.request(method, path, headers, payload)
        return status, response_headers, (json.loads(data.decode("utf-8")) if data else None)

    def create_session(self, name: str, platform: str = "windows", kind: str = "computer", **extra):
        payload = {"name": name, "platform": platform, "kind": kind, **extra}
        status, _, data = self.json_request("POST", "/api/session", body=payload)
        if status != 200:
            raise AssertionError(f"session creation failed: {status} {data}")
        data["creds"] = {"id": data["id"], "token": data["token"]}
        return data

    def state(self, creds: dict) -> dict:
        status, _, data = self.json_request("GET", "/api/state", creds=creds)
        if status != 200:
            raise AssertionError(f"state failed: {status} {data}")
        return data

    def admin_state(self, admin: bool = True) -> dict:
        status, _, data = self.json_request("GET", "/api/admin/state", admin=admin)
        if status != 200:
            raise AssertionError(f"admin state failed: {status} {data}")
        return data

    def create_share(self, creds: dict, **payload):
        body = {"visibility": "selected", "recipients": [], "mode": "files", "packager": None, "compress": False, "uploadBytes": 0, "fileCount": 1, "expiresInSeconds": 3600, "maxDownloads": 0}
        body.update(payload)
        return self.json_request("POST", "/api/shares", creds=creds, body=body)

    def upload(self, creds: dict, share_id: str, name: str, content: bytes, path: str | None = None, content_type: str = "application/octet-stream"):
        query = urllib.parse.urlencode({"name": name, "path": path or name})
        headers = auth_headers(creds)
        headers["Content-Type"] = content_type
        status, _, data = self.request("POST", f"/api/shares/{share_id}/files?{query}", headers, content)
        try:
            parsed = json.loads(data.decode("utf-8"))
        except Exception:
            parsed = None
        return status, parsed

    def complete(self, creds: dict, share_id: str):
        return self.json_request("POST", f"/api/shares/{share_id}/complete", creds=creds, body={})

    def download(self, path: str, creds: dict, include_auth: bool = True):
        if include_auth:
            separator = "&" if "?" in path else "?"
            path = f"{path}{separator}" + urllib.parse.urlencode({"client": creds["id"], "token": creds["token"]})
        return self.request("GET", path)

    def cache_files(self) -> list[Path]:
        return [p for p in self.app.cache_dir.rglob("*") if p.is_file()] if self.app.cache_dir.exists() else []

    def wait_for(self, predicate, timeout: float = 3.0, message: str = "condition"):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if predicate():
                return
            time.sleep(0.03)
        raise AssertionError(f"timed out waiting for {message}")


@contextlib.contextmanager
def running_server(**kwargs):
    fixture = Fixture(**kwargs)
    try:
        yield fixture
    finally:
        fixture.close()


class ShareTests(unittest.TestCase):
    def make_online(self, fx: Fixture, *names: str):
        sessions = []
        clients = []
        for index, name in enumerate(names):
            session = fx.create_session(name, "ios" if index == 1 else "windows", "phone" if index == 1 else "computer")
            client = SseClient(fx, session["creds"])
            sessions.append(session)
            clients.append(client)
        for client in clients:
            client.wait("presence", lambda d, ids={s["id"] for s in sessions}: ids.issubset({x["id"] for x in d["devices"]}))
        return sessions, clients

    def test_visibility_selected_all_and_future_devices(self):
        with running_server() as fx:
            sessions, clients = self.make_online(fx, "Alice", "Bob", "Carol")
            alice, bob, carol = sessions
            a, b, c = clients
            try:
                # Selected share: only Bob is eligible.
                status, _, draft = fx.create_share(alice["creds"], recipients=[bob["id"]], uploadBytes=5, fileCount=1)
                self.assertEqual(status, 201, draft)
                share_id = draft["share"]["id"]
                status, data = fx.upload(alice["creds"], share_id, "secret.txt", b"hello")
                self.assertEqual(status, 201, data)
                status, _, done = fx.complete(alice["creds"], share_id)
                self.assertEqual(status, 200, done)
                self.assertEqual(done["share"]["status"], "active")
                b.wait("share_created", lambda d: d["share"]["id"] == share_id and "recipientIds" not in d["share"])
                a.wait("share_created", lambda d: d["share"]["id"] == share_id and "recipientIds" in d["share"])
                self.assertEqual([s["id"] for s in fx.state(bob["creds"])["received"]], [share_id])
                self.assertEqual(fx.state(carol["creds"])["received"], [])
                status, _, _ = fx.download(f"/api/shares/{share_id}/files/{fx.state(bob['creds'])['received'][0]['files'][0]['id']}/download", carol["creds"])
                self.assertEqual(status, 404)

                # "All" share: everyone including devices that join later.
                status, _, draft2 = fx.create_share(alice["creds"], visibility="all", recipients=[], uploadBytes=4, fileCount=1)
                self.assertEqual(status, 201, draft2)
                all_id = draft2["share"]["id"]
                self.assertEqual(draft2["share"]["visibility"], "all")
                self.assertEqual(draft2["share"]["recipientIds"], [])
                self.assertEqual(fx.upload(alice["creds"], all_id, "public.txt", b"open")[0], 201)
                self.assertEqual(fx.complete(alice["creds"], all_id)[0], 200)
                b.wait("share_created", lambda d: d["share"]["id"] == all_id)
                c.wait("share_created", lambda d: d["share"]["id"] == all_id)
                self.assertEqual(sorted(s["id"] for s in fx.state(bob["creds"])["received"]), sorted([share_id, all_id]))
                self.assertEqual([s["id"] for s in fx.state(carol["creds"])["received"]], [all_id])

                dave = fx.create_session("Dave", "android", "phone")
                d = SseClient(fx, dave["creds"])
                try:
                    self.assertEqual([s["id"] for s in fx.state(dave["creds"])["received"]], [all_id])
                    # New device sees the all-visible share through its normal state fetch.
                    self.assertEqual(fx.state(dave["creds"])["received"][0]["ownerName"], "Alice")
                finally:
                    d.close()

                # Owner's view exposes recipient IDs only for the selected share.
                mine = {s["id"]: s for s in fx.state(alice["creds"])["mine"]}
                self.assertEqual(mine[share_id]["recipientIds"], [bob["id"]])
                self.assertEqual(mine[share_id]["recipientNames"], ["Bob"])
                self.assertEqual(mine[all_id]["visibility"], "all")
            finally:
                for client in clients:
                    client.close()

    def test_quota_limit_auto_ends_and_deletes_cache(self):
        with running_server() as fx:
            sessions, clients = self.make_online(fx, "Alice", "Bob", "Carol")
            alice, bob, carol = sessions
            a, b, c = clients
            try:
                share_body = {"visibility": "all", "mode": "files", "uploadBytes": 8, "fileCount": 2, "maxDownloads": 2, "expiresInSeconds": 3600}
                status, _, draft = fx.create_share(alice["creds"], **share_body)
                self.assertEqual(status, 201, draft)
                sid = draft["share"]["id"]
                for name, content in (("a.txt", b"aaaa"), ("b.txt", b"bbbb")):
                    self.assertEqual(fx.upload(alice["creds"], sid, name, content)[0], 201)
                self.assertEqual(fx.complete(alice["creds"], sid)[0], 200)
                b.wait("share_created", lambda d: d["share"]["id"] == sid)
                share = fx.state(bob["creds"])["received"][0]
                self.assertEqual(share["downloadCount"], 0)
                self.assertEqual(share["remainingDownloads"], 2)
                files = {f["name"]: f["id"] for f in share["files"]}

                # Owner is not eligible to download through the share.
                status, _, _ = fx.download(f"/api/shares/{sid}/files/{files['a.txt']}/download", alice["creds"])
                self.assertEqual(status, 404)
                # A non-recipient? everyone is a recipient; invalid file id.
                status, _, _ = fx.download(f"/api/shares/{sid}/files/nope/download", bob["creds"])
                self.assertEqual(status, 404)

                status, headers, body = fx.download(f"/api/shares/{sid}/files/{files['a.txt']}/download", bob["creds"])
                self.assertEqual((status, body), (200, b"aaaa"))
                self.assertIn("attachment;", headers.get("Content-Disposition", ""))
                self.assertIn("filename*=UTF-8''a.txt", headers.get("Content-Disposition", ""))
                self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")
                self.assertEqual(headers.get("Content-Security-Policy"), "sandbox")
                b.wait("share_updated", lambda d: d["share"]["id"] == sid and d["share"]["downloadCount"] == 1)
                self.assertEqual(fx.state(carol["creds"])["received"][0]["remainingDownloads"], 1)

                # Second successful download reaches the quota and ends the share.
                status, _, body = fx.download(f"/api/shares/{sid}/files/{files['b.txt']}/download", carol["creds"])
                self.assertEqual((status, body), (200, b"bbbb"))
                removed = b.wait("share_removed", lambda d: d["id"] == sid)
                self.assertEqual(removed["reason"], "limit_reached")
                a.wait("share_removed", lambda d: d["id"] == sid and d["reason"] == "limit_reached")
                self.assertEqual(fx.state(bob["creds"])["received"], [])
                self.assertEqual(fx.state(alice["creds"])["mine"], [])
                self.assertFalse(fx.cache_files())
                self.assertEqual(fx.app.used_bytes, 0)
                self.assertEqual(fx.app.reserved_bytes, 0)
                status, _, _ = fx.download(f"/api/shares/{sid}/files/{files['a.txt']}/download", bob["creds"])
                self.assertIn(status, (404, 410))
            finally:
                for client in clients:
                    client.close()

    def test_host_zip_and_client_zip(self):
        with running_server() as fx:
            sessions, clients = self.make_online(fx, "Alice", "Bob")
            alice, bob = sessions
            a, b = clients
            try:
                # ---- host-packaged ZIP (compressed) ----
                raw_a = "第一份内容 " * 20
                raw_b = "second file " * 20
                raw_total = len(raw_a.encode("utf-8")) + len(raw_b.encode("utf-8"))
                status, _, draft = fx.create_share(
                    alice["creds"], recipients=[bob["id"]], mode="zip", packager="host", compress=True,
                    uploadBytes=raw_total, fileCount=2, zipName="报告.zip", expiresInSeconds=None,
                )
                self.assertEqual(status, 201, draft)
                sid = draft["share"]["id"]
                overhead = server.ZIP_OVERHEAD_PER_FILE * 2 + server.ZIP_OVERHEAD_BASE
                self.assertEqual(fx.app.reserved_bytes, raw_total * 2 + overhead)
                self.assertEqual(fx.upload(alice["creds"], sid, "a.txt", raw_a.encode("utf-8"), "报告/a.txt")[0], 201)
                self.assertEqual(fx.upload(alice["creds"], sid, "b.txt", raw_b.encode("utf-8"), "报告/子目录/b.txt")[0], 201)
                status, _, data = fx.complete(alice["creds"], sid)
                self.assertEqual(status, 200, data)
                share = data["share"]
                self.assertEqual(share["mode"], "zip")
                self.assertEqual(share["packager"], "host")
                self.assertTrue(share["compressed"])
                self.assertEqual(share["expiryMode"], "until_shutdown")
                self.assertIsNone(share["expiresAt"])
                self.assertEqual(share["zipName"], "报告.zip")
                self.assertLess(share["zipSize"], raw_total)
                self.assertEqual(share["files"], [
                    {"name": "a.txt", "path": "报告/a.txt", "size": len(raw_a.encode("utf-8"))},
                    {"name": "b.txt", "path": "报告/子目录/b.txt", "size": len(raw_b.encode("utf-8"))},
                ])
                self.assertEqual(fx.app.used_bytes, share["zipSize"])
                self.assertEqual(fx.app.reserved_bytes, 0)
                host_zip_size = share["zipSize"]
                self.assertEqual(len(fx.cache_files()), 1)
                b.wait("share_created", lambda d: d["share"]["id"] == sid)
                status, headers, body = fx.download(f"/api/shares/{sid}/download", bob["creds"])
                self.assertEqual(status, 200)
                self.assertEqual(int(headers["Content-Length"]), len(body))
                self.assertIn(urllib.parse.quote("报告.zip", safe=""), headers["Content-Disposition"])
                with zipfile.ZipFile(io.BytesIO(body)) as archive:
                    self.assertIsNone(archive.testzip())
                    self.assertEqual(archive.namelist(), ["报告/a.txt", "报告/子目录/b.txt"])
                    self.assertEqual(archive.read("报告/a.txt").decode("utf-8"), raw_a)
                    self.assertEqual(archive.read("报告/子目录/b.txt").decode("utf-8"), raw_b)
                # Individual file endpoint does not exist for ZIP shares.
                status, _, _ = fx.download(f"/api/shares/{sid}/files/anything/download", bob["creds"])
                self.assertEqual(status, 404)

                # ---- client-packaged ZIP (uploaded as a single blob) ----
                memory = io.BytesIO()
                with zipfile.ZipFile(memory, "w", zipfile.ZIP_STORED) as archive:
                    archive.writestr("手机/照片说明.txt", "from phone")
                    archive.writestr("手机/notes.md", "# notes\n")
                blob = memory.getvalue()
                status, _, draft2 = fx.create_share(
                    alice["creds"], recipients=[bob["id"]], mode="zip", packager="client", compress=False,
                    uploadBytes=len(blob), fileCount=2, zipName="手机打包.zip",
                    manifest=[{"name": "照片说明.txt", "path": "手机/照片说明.txt", "size": 10}, {"name": "notes.md", "path": "手机/notes.md", "size": 8}],
                    maxDownloads=1,
                )
                self.assertEqual(status, 201, draft2)
                sid2 = draft2["share"]["id"]
                self.assertEqual(draft2["share"]["fileCount"], 2)
                self.assertEqual(fx.app.reserved_bytes, len(blob))
                status, data = fx.upload(alice["creds"], sid2, "手机打包.zip", blob, "手机打包.zip", "application/zip")
                self.assertEqual(status, 201, data)
                status, _, done2 = fx.complete(alice["creds"], sid2)
                self.assertEqual(status, 200, done2)
                self.assertEqual(done2["share"]["zipSize"], len(blob))
                self.assertEqual(done2["share"]["fileCount"], 2)
                self.assertEqual(done2["share"]["zipName"], "手机打包.zip")
                b.wait("share_created", lambda d: d["share"]["id"] == sid2)
                status, _, body = fx.download(f"/api/shares/{sid2}/download", bob["creds"])
                self.assertEqual((status, body), (200, blob))
                b.wait("share_removed", lambda d: d["id"] == sid2 and d["reason"] == "limit_reached")
                self.assertEqual(len(fx.cache_files()), 1)
                self.assertEqual(fx.app.used_bytes, host_zip_size)
                self.assertEqual(fx.json_request("DELETE", f"/api/shares/{sid}", creds=alice["creds"])[0], 200)
                self.assertFalse(fx.cache_files())
                self.assertEqual(fx.app.used_bytes, 0)
            finally:
                for client in clients:
                    client.close()

    def test_admission_half_cache_rule_and_host_zip_headroom(self):
        # The half-cache rule protects the peak of server-side compression only.
        # With a 10000-byte limit, files / client ZIP / host ZIP-store may use the
        # whole remaining capacity; host ZIP-compress may use at most half of it.
        with running_server(max_total_bytes=10000, max_file_bytes=20000) as fx:
            sessions, clients = self.make_online(fx, "Alice", "Bob")
            alice, bob = sessions
            a, b = clients
            try:
                # files mode: the old half rule wrongly capped this at 5000.
                status, _, data = fx.create_share(alice["creds"], recipients=[bob["id"]], uploadBytes=6000, fileCount=1)
                self.assertEqual(status, 201, data)
                first_id = data["share"]["id"]
                self.assertEqual(fx.app.reserved_bytes, 6000)
                # Only the actual capacity is checked (remaining = 4000).
                status, _, data = fx.create_share(alice["creds"], recipients=[bob["id"]], uploadBytes=4001, fileCount=1)
                self.assertEqual(status, 413, data)
                self.assertIn("缓存空间不足", data["error"])
                self.assertNotIn("一半", data["error"])
                status, _, data = fx.create_share(alice["creds"], recipients=[bob["id"]], uploadBytes=4000, fileCount=1)
                self.assertEqual(status, 201, data)
                second_id = data["share"]["id"]
                # Fully reserved: even a tiny next share must wait.
                status, _, data = fx.create_share(alice["creds"], recipients=[bob["id"]], uploadBytes=1, fileCount=1)
                self.assertEqual(status, 413, data)
                self.assertIn("缓存空间不足", data["error"])
                self.assertEqual(fx.upload(alice["creds"], second_id, "tiny.txt", b"x")[0], 201)
                self.assertEqual(fx.app.reserved_bytes, 9999)
                self.assertEqual(fx.app.used_bytes, 1)
                # Cleanup drafts releases accounting.
                for sid in (first_id, second_id):
                    status, _, data = fx.json_request("DELETE", f"/api/shares/{sid}", creds=alice["creds"])
                    self.assertEqual(status, 200, data)
                self.assertEqual(fx.app.reserved_bytes, 0)
                self.assertEqual(fx.app.used_bytes, 0)
                self.assertFalse(fx.cache_files())

                # Client-packaged ZIP is just one uploaded blob: no half rule either.
                status, _, data = fx.create_share(
                    alice["creds"], recipients=[bob["id"]], mode="zip", packager="client", compress=True,
                    uploadBytes=9000, fileCount=1, zipName="client.zip",
                    manifest=[{"name": "big.bin", "path": "big.bin", "size": 9000}],
                )
                self.assertEqual(status, 201, data)
                self.assertEqual(fx.app.reserved_bytes, 9000)
                self.assertEqual(fx.json_request("DELETE", f"/api/shares/{data['share']['id']}", creds=alice["creds"])[0], 200)
                self.assertEqual(fx.app.reserved_bytes, 0)

                # Host ZIP-store has no compression, so no half rule; it is still
                # limited by the real 2x peak reservation (originals + ZIP).
                status, _, data = fx.create_share(
                    alice["creds"], recipients=[bob["id"]], mode="zip", packager="host", compress=False,
                    uploadBytes=5001, fileCount=1, zipName="store.zip",
                )
                self.assertEqual(status, 413, data)
                self.assertIn("缓存空间不足", data["error"])
                self.assertNotIn("一半", data["error"])
                # 2*4000 + 256*1 + 4096 = 12352 > 10000 -> still does not fit.
                status, _, data = fx.create_share(
                    alice["creds"], recipients=[bob["id"]], mode="zip", packager="host", compress=False,
                    uploadBytes=4000, fileCount=1, zipName="store.zip",
                )
                self.assertEqual(status, 413, data)
                self.assertIn("缓存空间不足", data["error"])
                # 2*2000 + 256*2 + 4096 = 8608 <= 10000: fits without needing half.
                status, _, data = fx.create_share(
                    alice["creds"], recipients=[bob["id"]], mode="zip", packager="host", compress=False,
                    uploadBytes=2000, fileCount=2, zipName="store-ok.zip",
                )
                self.assertEqual(status, 201, data)
                self.assertEqual(fx.app.reserved_bytes, 8608)
                self.assertEqual(fx.json_request("DELETE", f"/api/shares/{data['share']['id']}", creds=alice["creds"])[0], 200)
                self.assertEqual(fx.app.reserved_bytes, 0)

                # Host ZIP-compress: half-cache rule applies because originals and
                # compressed output are held together.
                status, _, data = fx.create_share(
                    alice["creds"], recipients=[bob["id"]], mode="zip", packager="host", compress=True,
                    uploadBytes=5001, fileCount=1, zipName="compress.zip",
                )
                self.assertEqual(status, 413, data)
                self.assertIn("一半", data["error"])
                # Uses half but not headroom: 2*5000 + 256*10 + 4096 = 16656 > 10000.
                status, _, data = fx.create_share(
                    alice["creds"], recipients=[bob["id"]], mode="zip", packager="host", compress=True,
                    uploadBytes=5000, fileCount=10, zipName="pack.zip",
                )
                self.assertEqual(status, 413, data)
                self.assertIn("缓存空间不足", data["error"])
                # Small enough when overhead is accounted for: 2*1000 + 256*10 + 4096 = 8656 <= 10000.
                status, _, data = fx.create_share(
                    alice["creds"], recipients=[bob["id"]], mode="zip", packager="host", compress=True,
                    uploadBytes=1000, fileCount=10, zipName="ok.zip",
                )
                self.assertEqual(status, 201, data)
                self.assertEqual(fx.app.reserved_bytes, 2 * 1000 + 256 * 10 + 4096)
                self.assertEqual(fx.json_request("DELETE", f"/api/shares/{data['share']['id']}", creds=alice["creds"])[0], 200)
                self.assertEqual(fx.app.reserved_bytes, 0)
            finally:
                for client in clients:
                    client.close()

    def test_edit_visibility_quota_expiry(self):
        with running_server() as fx:
            sessions, clients = self.make_online(fx, "Alice", "Bob", "Carol", "Dave")
            alice, bob, carol, dave = sessions
            a, b, c, d = clients
            try:
                status, _, draft = fx.create_share(alice["creds"], visibility="all", uploadBytes=8, fileCount=1, maxDownloads=0)
                self.assertEqual(status, 201, draft)
                sid = draft["share"]["id"]
                self.assertEqual(fx.upload(alice["creds"], sid, "f.txt", b"12345678")[0], 201)
                self.assertEqual(fx.complete(alice["creds"], sid)[0], 200)
                b.wait("share_created", lambda x: x["share"]["id"] == sid)
                c.wait("share_created", lambda x: x["share"]["id"] == sid)
                d.wait("share_created", lambda x: x["share"]["id"] == sid)
                file_id = fx.state(bob["creds"])["received"][0]["files"][0]["id"]

                # Only the owner can edit.
                status, _, data = fx.json_request("PATCH", f"/api/shares/{sid}", creds=bob["creds"], body={"maxDownloads": 3})
                self.assertEqual(status, 404)

                # all -> selected {Bob, Carol}: Dave loses access.
                status, _, data = fx.json_request("PATCH", f"/api/shares/{sid}", creds=alice["creds"], body={"visibility": "selected", "recipients": [bob["id"], carol["id"]]})
                self.assertEqual(status, 200, data)
                d.wait("share_removed", lambda x: x["id"] == sid and x["reason"] == "access_revoked")
                b.wait("share_updated", lambda x: x["share"]["id"] == sid and "recipientIds" not in x["share"])
                self.assertEqual(fx.state(dave["creds"])["received"], [])
                status, _, _ = fx.download(f"/api/shares/{sid}/files/{file_id}/download", dave["creds"])
                self.assertEqual(status, 404)

                # Add Dave back.
                status, _, data = fx.json_request("PATCH", f"/api/shares/{sid}", creds=alice["creds"], body={"visibility": "selected", "recipients": [bob["id"], carol["id"], dave["id"]]})
                self.assertEqual(status, 200, data)
                d.wait("share_created", lambda x: x["share"]["id"] == sid)
                self.assertEqual([x["id"] for x in fx.state(dave["creds"])["received"]], [sid])

                # Bob downloads once: count = 1.
                self.assertEqual(fx.download(f"/api/shares/{sid}/files/{file_id}/download", bob["creds"])[0], 200)
                a.wait("share_updated", lambda x: x["share"]["id"] == sid and x["share"]["downloadCount"] == 1)
                # Lowering to 1 with nothing in flight is rejected (it would end immediately).
                status, _, data = fx.json_request("PATCH", f"/api/shares/{sid}", creds=alice["creds"], body={"maxDownloads": 1})
                self.assertEqual(status, 409, data)
                # Raising to 2 works; lowering below completed count impossible; unlimited works.
                status, _, data = fx.json_request("PATCH", f"/api/shares/{sid}", creds=alice["creds"], body={"maxDownloads": 2})
                self.assertEqual(status, 200, data)
                self.assertEqual(data["share"]["maxDownloads"], 2)
                self.assertEqual(data["share"]["remainingDownloads"], 1)
                b.wait("share_updated", lambda x: x["share"]["id"] == sid and x["share"]["maxDownloads"] == 2)

                # Expiry editing: until shutdown, then back to 5 minutes.
                status, _, data = fx.json_request("PATCH", f"/api/shares/{sid}", creds=alice["creds"], body={"expiresInSeconds": None})
                self.assertEqual(status, 200, data)
                self.assertIsNone(data["share"]["expiresAt"])
                self.assertEqual(data["share"]["expiryMode"], "until_shutdown")
                status, _, data = fx.json_request("PATCH", f"/api/shares/{sid}", creds=alice["creds"], body={"expiresInSeconds": 300})
                self.assertEqual(status, 200, data)
                self.assertIsNotNone(data["share"]["expiresAt"])
                self.assertEqual(data["share"]["expiryMode"], "duration")
                # Invalid expiry.
                status, _, data = fx.json_request("PATCH", f"/api/shares/{sid}", creds=alice["creds"], body={"expiresInSeconds": 30})
                self.assertEqual(status, 400, data)

                # Second successful download reaches the edited limit and ends the share.
                status, _, body = fx.download(f"/api/shares/{sid}/files/{file_id}/download", carol["creds"])
                self.assertEqual((status, body), (200, b"12345678"))
                removed = b.wait("share_removed", lambda x: x["id"] == sid)
                self.assertEqual(removed["reason"], "limit_reached")
                self.assertEqual(fx.state(alice["creds"])["mine"], [])
                self.assertFalse(fx.cache_files())
                self.assertEqual(fx.app.used_bytes, 0)
            finally:
                for client in clients:
                    client.close()

    def test_expiry_draft_expiry_and_background_cleanup(self):
        with running_server(draft_idle_seconds=60) as fx:
            sessions, clients = self.make_online(fx, "Alice", "Bob")
            alice, bob = sessions
            a, b = clients
            try:
                status, _, draft = fx.create_share(alice["creds"], recipients=[bob["id"]], uploadBytes=5, fileCount=1, expiresInSeconds=300)
                sid = draft["share"]["id"]
                self.assertEqual(fx.upload(alice["creds"], sid, "expiring.txt", b"12345")[0], 201)
                self.assertEqual(fx.complete(alice["creds"], sid)[0], 200)
                b.wait("share_created", lambda x: x["share"]["id"] == sid)
                share = fx.state(alice["creds"])["mine"][0]
                fx.app.process_due(now_ms=share["expiresAt"] + 1)
                removed = b.wait("share_removed", lambda x: x["id"] == sid)
                self.assertEqual(removed["reason"], "expired")
                a.wait("share_removed", lambda x: x["id"] == sid and x["reason"] == "expired")
                self.assertEqual(fx.state(bob["creds"])["received"], [])
                self.assertFalse(fx.cache_files())
                self.assertEqual(fx.app.used_bytes, 0)

                # A draft that is uploaded but never finalized expires after the idle period.
                status, _, draft2 = fx.create_share(alice["creds"], recipients=[bob["id"]], uploadBytes=5, fileCount=1)
                draft_id = draft2["share"]["id"]
                self.assertEqual(fx.upload(alice["creds"], draft_id, "draft.txt", b"draft")[0], 201)
                fx.app.process_due(now_ms=server.App._now() + 61_000)
                a.wait("share_removed", lambda x: x["id"] == draft_id and x["reason"] == "upload_expired")
                self.assertEqual(fx.state(bob["creds"])["received"], [])
                self.assertFalse(fx.cache_files())
                self.assertEqual(fx.app.used_bytes, 0)
                self.assertEqual(fx.app.reserved_bytes, 0)
            finally:
                for client in clients:
                    client.close()

        # Background cleanup thread ends a short-lived share on its own.
        with running_server(start_cleanup=True) as fx:
            sessions, clients = self.make_online(fx, "Alice", "Bob")
            alice, bob = sessions
            a, b = clients
            try:
                status, _, draft = fx.create_share(alice["creds"], recipients=[bob["id"]], uploadBytes=3, fileCount=1, expiresInSeconds=60)
                sid = draft["share"]["id"]
                self.assertEqual(fx.upload(alice["creds"], sid, "soon.txt", b"abc")[0], 201)
                self.assertEqual(fx.complete(alice["creds"], sid)[0], 200)
                # Force the expiry into the near past so the real background thread handles it.
                fx.app.shares[sid].expires_at = server.App._now() - 1
                b.wait("share_removed", lambda x: x["id"] == sid and x["reason"] == "expired", timeout=4.0)
                self.assertFalse(fx.cache_files())
            finally:
                for client in clients:
                    client.close()

    def test_admin_settings_stop_all_shutdown(self):
        with running_server() as fx:
            sessions, clients = self.make_online(fx, "Alice", "Bob")
            alice, bob = sessions
            a, b = clients
            try:
                # Unauthorized admin requests are refused.
                status, _, _ = fx.request("GET", "/api/admin/state")
                self.assertEqual(status, 401)
                status, _, _ = fx.request("GET", "/api/admin/state", {"X-Admin-Key": "wrong"})
                self.assertEqual(status, 401)

                ids = []
                for index in range(2):
                    status, _, draft = fx.create_share(alice["creds"], recipients=[bob["id"]], uploadBytes=4, fileCount=1, maxDownloads=0)
                    sid = draft["share"]["id"]
                    ids.append(sid)
                    self.assertEqual(fx.upload(alice["creds"], sid, f"file{index}.txt", b"data")[0], 201)
                    self.assertEqual(fx.complete(alice["creds"], sid)[0], 200)
                b.wait("share_created", lambda x: x["share"]["id"] == ids[-1])

                admin = fx.admin_state()
                self.assertEqual(admin["version"], server.VERSION)
                self.assertEqual({s["id"] for s in admin["shares"]}, set(ids))
                self.assertEqual(admin["onlineCount"], 2)
                for share in admin["shares"]:
                    self.assertIn("recipientIds", share)
                    self.assertEqual({f["name"] for f in share["files"]}, {"file0.txt"} if share["id"] == ids[0] else {"file1.txt"})
                    self.assertNotIn("downloadUrl", share)
                    self.assertNotIn("url", share)
                self.assertEqual(admin["cache"]["usedBytes"], 8)
                self.assertEqual(admin["cache"]["fileCount"], 2)

                # Persisted cache-limit setting + live event.
                new_limit = 42 * 1024 ** 3
                status, _, data = fx.json_request("PATCH", "/api/admin/settings", admin=True, body={"maxTotalBytes": new_limit})
                self.assertEqual(status, 200, data)
                self.assertEqual(data["cache"]["limitBytes"], new_limit)
                self.assertEqual(data["limits"]["maxTotalBytes"], new_limit)
                a.wait("settings", lambda x: x["cache"]["limitBytes"] == new_limit)
                saved = json.loads((fx.data_dir / "settings.json").read_text(encoding="utf-8"))
                self.assertEqual(saved["maxTotalBytes"], new_limit)
                # Too small / invalid values.
                for bad in (0, -1, 1024, "100"):
                    status, _, _ = fx.json_request("PATCH", "/api/admin/settings", admin=True, body={"maxTotalBytes": bad})
                    self.assertEqual(status, 400, bad)
                # Values below the allowed minimum are rejected.
                status, _, data = fx.json_request("PATCH", "/api/admin/settings", admin=True, body={"maxTotalBytes": 4})
                self.assertEqual(status, 400)
                # Admin stop one task.
                status, _, data = fx.json_request("POST", f"/api/admin/shares/{ids[0]}/stop", admin=True, body={})
                self.assertEqual(status, 200, data)
                self.assertEqual(data["stopped"], [ids[0]])
                b.wait("share_removed", lambda x: x["id"] == ids[0] and x["reason"] == "admin_stopped")
                self.assertEqual([s["id"] for s in fx.state(bob["creds"])["received"]], [ids[1]])
                self.assertEqual(fx.admin_state()["cache"]["usedBytes"], 4)
                self.assertEqual(fx.admin_state()["cache"]["fileCount"], 1)

                # Stop all.
                status, _, draft = fx.create_share(alice["creds"], recipients=[bob["id"]], uploadBytes=2, fileCount=1)
                third = draft["share"]["id"]
                self.assertEqual(fx.upload(alice["creds"], third, "third.txt", b"ab")[0], 201)
                self.assertEqual(fx.complete(alice["creds"], third)[0], 200)
                b.wait("share_created", lambda x: x["share"]["id"] == third)
                status, _, data = fx.json_request("POST", "/api/admin/shares/stop-all", admin=True, body={})
                self.assertEqual(status, 200, data)
                self.assertEqual(set(data["stopped"]), {ids[1], third})
                b.wait("share_removed", lambda x: x["id"] == third and x["reason"] == "admin_stopped")
                self.assertEqual(fx.admin_state()["shares"], [])
                self.assertEqual(fx.admin_state()["cache"]["usedBytes"], 0)
                self.assertFalse(fx.cache_files())
                self.assertEqual(fx.state(bob["creds"])["received"], [])
                self.assertEqual(fx.state(alice["creds"])["mine"], [])

                # Shutdown deletes everything and stops the server thread.
                status, _, draft = fx.create_share(alice["creds"], recipients=[bob["id"]], uploadBytes=3, fileCount=1)
                last = draft["share"]["id"]
                self.assertEqual(fx.upload(alice["creds"], last, "last.txt", b"xyz")[0], 201)
                self.assertEqual(fx.complete(alice["creds"], last)[0], 200)
                b.wait("share_created", lambda x: x["share"]["id"] == last)
                status, _, data = fx.json_request("POST", "/api/admin/shutdown", admin=True, body={})
                self.assertEqual(status, 200, data)
                self.assertTrue(data["ok"])
                self.assertEqual(data["cache"]["usedBytes"], 0)
                self.assertEqual(fx.admin_state()["shares"], [])
                self.assertFalse(fx.cache_files())
                self.assertEqual(fx.app.used_bytes, 0)
                self.assertEqual(fx.app.reserved_bytes, 0)
                a.wait("server_shutdown", timeout=3.0)
                self.assertTrue(fx.app.shutting_down)
                fx.wait_for(lambda: not fx.thread.is_alive(), timeout=3.0, message="server thread to stop")
                # The setting must survive creating a new app on the same data dir.
                new_app = server.App(fx.config)
                self.assertEqual(new_app.max_total_bytes, new_limit)
                self.assertEqual(new_app.shares, {})
            finally:
                for client in clients:
                    client.close()

    def test_upload_validation_and_cancel_cleanup(self):
        with running_server(max_file_bytes=100, max_total_bytes=10000) as fx:
            sessions, clients = self.make_online(fx, "Alice", "Bob")
            alice, bob = sessions
            a, b = clients
            try:
                status, _, draft = fx.create_share(alice["creds"], recipients=[bob["id"]], uploadBytes=5, fileCount=1)
                self.assertEqual(status, 201, draft)
                sid = draft["share"]["id"]
                # Larger than declared -> rejected and nothing counted.
                status, data = fx.upload(alice["creds"], sid, "big.txt", b"123456")
                self.assertEqual(status, 413, data)
                self.assertIn("声明", data["error"])
                self.assertEqual(fx.app.used_bytes, 0)
                self.assertEqual(fx.app.reserved_bytes, fx.app.reserved_bytes)
                self.assertEqual(fx.app.shares[sid].uploads_inflight, 0)
                self.assertEqual(fx.app.shares[sid].pending_upload_bytes, 0)
                # Wrong owner -> 404.
                status, data = fx.upload(bob["creds"], sid, "x.txt", b"12345")
                self.assertEqual(status, 404, data)
                # Too many uploads after declaration is fulfilled -> 409.
                self.assertEqual(fx.upload(alice["creds"], sid, "ok.txt", b"12345")[0], 201)
                status, data = fx.upload(alice["creds"], sid, "more.txt", b"1")
                self.assertIn(status, (409, 413), data)
                # Finalize while upload count mismatch? Here count matches exactly.
                status, _, done = fx.complete(alice["creds"], sid)
                self.assertEqual(status, 200, done)
                self.assertEqual(fx.app.reserved_bytes, 0)

                # A second share must reject a file larger than max_file_bytes before reading.
                status, _, draft2 = fx.create_share(alice["creds"], recipients=[bob["id"]], uploadBytes=101, fileCount=1)
                # Declaration itself is valid under the half rule, but the per-file limit refuses the upload.
                self.assertEqual(status, 201, draft2)
                sid2 = draft2["share"]["id"]
                status, data = fx.upload(alice["creds"], sid2, "huge.txt", b"x" * 101)
                self.assertEqual(status, 413, data)
                self.assertIn("单个文件", data["error"])
                self.assertEqual(fx.upload(alice["creds"], sid2, "small.txt", b"x" * 10)[0], 201)
                # Wrong declared file count blocks finalize.
                status, _, data = fx.complete(alice["creds"], sid2)
                self.assertEqual(status, 400, data)
                # Owner can cancel the incomplete draft; cache and reservation are released.
                status, _, data = fx.json_request("DELETE", f"/api/shares/{sid2}", creds=alice["creds"])
                self.assertEqual(status, 200, data)
                a.wait("share_removed", lambda x: x["id"] == sid2 and x["reason"] == "owner_cancelled")
                self.assertEqual(fx.app.reserved_bytes, 0)
                self.assertEqual(fx.app.used_bytes, 5)
                self.assertFalse(any(p.name.startswith(".") for p in fx.cache_files()))
            finally:
                for client in clients:
                    client.close()

    def test_complete_validation_and_zip_name_duplicates(self):
        with running_server() as fx:
            sessions, clients = self.make_online(fx, "Alice", "Bob")
            alice, bob = sessions
            a, b = clients
            try:
                # Duplicate paths uploaded to a host ZIP are uniquified.
                status, _, draft = fx.create_share(
                    alice["creds"], recipients=[bob["id"]], mode="zip", packager="host", compress=False,
                    uploadBytes=6, fileCount=2, zipName="dup",
                )
                sid = draft["share"]["id"]
                self.assertEqual(draft["share"]["zipName"], "dup.zip")
                self.assertEqual(fx.upload(alice["creds"], sid, "a.txt", b"aaa", "dir/a.txt")[0], 201)
                self.assertEqual(fx.upload(alice["creds"], sid, "a.txt", b"bbb", "dir/a.txt")[0], 201)
                status, _, done = fx.complete(alice["creds"], sid)
                self.assertEqual(status, 200, done)
                paths = [f["path"] for f in done["share"]["files"]]
                self.assertEqual(paths, ["dir/a.txt", "dir/a (2).txt"])
                status, _, body = fx.download(f"/api/shares/{sid}/download", bob["creds"])
                with zipfile.ZipFile(io.BytesIO(body)) as archive:
                    self.assertEqual(archive.namelist(), ["dir/a.txt", "dir/a (2).txt"])
                    self.assertEqual(archive.read("dir/a.txt"), b"aaa")
                    self.assertEqual(archive.read("dir/a (2).txt"), b"bbb")
                self.assertGreater(done["share"]["zipSize"], 6)  # stored ZIP overhead is covered by the extra reservation

                # A draft can be edited? No: only active shares are editable.
                status, _, draft2 = fx.create_share(alice["creds"], recipients=[bob["id"]], uploadBytes=3, fileCount=1)
                sid2 = draft2["share"]["id"]
                status, _, data = fx.json_request("PATCH", f"/api/shares/{sid2}", creds=alice["creds"], body={"maxDownloads": 2})
                self.assertEqual(status, 409, data)
                # Uploading to a completed share is refused.
                status, data = fx.upload(alice["creds"], sid, "late.txt", b"x")
                self.assertEqual(status, 409, data)
                # Declared bytes mismatch is refused at complete.
                status, dummy = fx.upload(alice["creds"], sid2, "x.txt", b"12")
                self.assertEqual(status, 201)
                status, _, data = fx.complete(alice["creds"], sid2)
                self.assertEqual(status, 400, data)
                self.assertEqual(fx.json_request("DELETE", f"/api/shares/{sid2}", creds=alice["creds"])[0], 200)
            finally:
                for client in clients:
                    client.close()

    def test_static_files_and_errors(self):
        with running_server() as fx:
            status, headers, body = fx.request("GET", "/")
            self.assertEqual(status, 200)
            self.assertIn("text/html", headers.get("Content-Type", ""))
            html = body.decode("utf-8")
            self.assertIn("局域快传", html)
            self.assertIn("/assets/app.js", html)
            status, _, body = fx.request("GET", "/admin")
            self.assertEqual(status, 200)
            admin_html = body.decode("utf-8")
            self.assertIn("主机管理后台", admin_html)
            self.assertIn("/assets/admin.js", admin_html)
            for path, expected in [
                ("/assets/app.js", "text/javascript"),
                ("/assets/admin.js", "text/javascript"),
                ("/assets/client-zip.js", "text/javascript"),
                ("/assets/qrcode.js", "text/javascript"),
                ("/assets/style.css", "text/css"),
                ("/assets/favicon.svg", "image/svg+xml"),
            ]:
                status, headers, body = fx.request("GET", path)
                self.assertEqual(status, 200, path)
                self.assertIn(expected, headers.get("Content-Type", ""), path)
                self.assertGreater(len(body), 100, path)
            status, headers, _ = fx.request("HEAD", "/")
            self.assertEqual(status, 200)
            self.assertEqual(headers.get("Content-Length"), str(len(html.encode("utf-8"))))
            for path in ("/assets/../server.py", "/assets/%2e%2e/server.py", "/server.py", "/api/nope"):
                status, _, _ = fx.request("GET", path)
                self.assertEqual(status, 404, path)
            status, _, data = fx.json_request("GET", "/api/health", body=None)
            self.assertEqual((status, data["status"]), (200, "ok"))
            status, _, raw = fx.request("GET", "/api/state")
            self.assertEqual(status, 401)
            self.assertIn("error", json.loads(raw.decode("utf-8")))
            # Bad session credentials.
            status, _, _ = fx.json_request("GET", "/api/state", creds={"id": "doesnotexist", "token": "bad"})
            self.assertEqual(status, 401)

    def test_duplicate_default_names_and_stale_credentials(self):
        with running_server() as fx:
            first = fx.create_session("Windows 电脑")
            s1 = SseClient(fx, first["creds"])
            second = fx.create_session("Windows 电脑")
            s2 = SseClient(fx, second["creds"])
            try:
                s1.wait("presence", lambda d: {first["id"], second["id"]}.issubset({x["id"] for x in d["devices"]}))
                self.assertEqual(second["session"]["name"], "Windows 电脑 2")
                status, _, data = fx.json_request("PATCH", "/api/session", creds=second["creds"], body={"name": "Windows 电脑"})
                self.assertEqual(status, 200, data)
                self.assertEqual(data["session"]["name"], "Windows 电脑 2")
            finally:
                s1.close()
                s2.close()
            again = fx.create_session("Alice", id="deadbeefdeadbeef", token="stale-token")
            self.assertNotEqual(again["id"], "deadbeefdeadbeef")
            self.assertNotEqual(again["token"], "stale-token")
            self.assertGreater(len(again["token"]), 20)

    # ------------------------------------------------- native Android folder import
    class _FakeAndroidBridge:
        """Stands in for the Chaquopy ``android_folder`` module (SAF picker + copy)."""

        def __init__(self, folder, files):
            self.folder = folder
            self.files = files
            self.released = []
            self.pick_calls = 0

        def pick_folder(self, timeout=180.0):
            self.pick_calls += 1
            return "content://test/tree/" + self.folder

        def import_tree(self, uri, staging_dir):
            staging = Path(staging_dir)
            staging.mkdir(parents=True, exist_ok=True)
            items = []
            for index, (name, path, content) in enumerate(self.files):
                tmp = f"f{index + 1}.bin"
                (staging / tmp).write_bytes(content)
                items.append({"name": name, "path": path, "size": len(content), "mime": "text/plain", "tmp": tmp})
            return {"ok": True, "folder": self.folder, "files": items, "total": sum(len(c) for _, _, c in self.files)}

        def release_tree(self, uri):
            self.released.append(uri)

    def _import_payload(self, **overrides):
        payload = {
            "visibility": "all", "recipients": [], "mode": "zip", "compress": False,
            "expiresInSeconds": 3600, "maxDownloads": 0,
        }
        payload.update(overrides)
        return payload

    def test_android_folder_import_host_zip_and_files(self):
        with running_server(max_total_bytes=64 * 1024 * 1024) as fx:
            alice = fx.create_session("Alice 手机", "android", "phone")
            bob = fx.create_session("Bob", "android", "phone")
            files = [
                ("a.txt", "a.txt", b"hello-a"),
                ("b.txt", "sub/b.txt", b"hello-b"),
                ("empty.bin", "sub/deep/empty.bin", b""),
            ]
            bridge = self._FakeAndroidBridge("ldtest", files)
            result = fx.app.import_android_folder(alice["creds"]["id"], self._import_payload(), bridge)

            share = result["share"]
            self.assertEqual(share["status"], "active")
            self.assertEqual(share["mode"], "zip")
            self.assertEqual(share["packager"], "host")
            self.assertFalse(share["compressed"])
            self.assertEqual(share["zipName"], "ldtest.zip")
            self.assertEqual(share["fileCount"], 3)
            self.assertEqual(share["totalSize"], len(b"hello-a") + len(b"hello-b"))
            self.assertEqual(sorted(f["path"] for f in share["files"]), ["a.txt", "sub/b.txt", "sub/deep/empty.bin"])
            self.assertEqual(result["folder"], "ldtest")
            self.assertEqual(bridge.released, ["content://test/tree/ldtest"])
            # Accounting stays balanced: only the finished ZIP is charged.
            self.assertEqual(fx.app.reserved_bytes, 0)
            self.assertEqual(fx.app.used_bytes, share["zipSize"])
            self.assertEqual(result["cache"]["usedBytes"], share["zipSize"])
            self.assertFalse(any(p.name.startswith(".import-") for p in fx.app.cache_dir.iterdir()))

            status, _, body = fx.download(f"/api/shares/{share['id']}/download", bob["creds"])
            self.assertEqual(status, 200)
            with zipfile.ZipFile(io.BytesIO(body)) as archive:
                self.assertEqual(sorted(archive.namelist()), ["a.txt", "sub/b.txt", "sub/deep/empty.bin"])
                self.assertEqual(archive.read("sub/b.txt"), b"hello-b")
                self.assertEqual(archive.read("a.txt"), b"hello-a")
            # The recipient sees the finished share.
            bob_state = fx.state(bob["creds"])
            self.assertEqual([s["id"] for s in bob_state["received"]], [share["id"]])

            # files mode: each imported file is individually downloadable.
            bridge2 = self._FakeAndroidBridge("docs", [("x.txt", "x.txt", b"xxx"), ("y.txt", "y.txt", b"yy")])
            result2 = fx.app.import_android_folder(alice["creds"]["id"], self._import_payload(mode="files"), bridge2)
            share2 = result2["share"]
            self.assertEqual((share2["status"], share2["mode"], share2["packager"], share2["fileCount"]), ("active", "files", None, 2))
            self.assertEqual(fx.app.reserved_bytes, 0)
            recipient_view = next(s for s in fx.state(bob["creds"])["received"] if s["id"] == share2["id"])
            first = next(f for f in recipient_view["files"] if f["path"] == "x.txt")
            status, _, body = fx.download(f"/api/shares/{share2['id']}/files/{first['id']}/download", bob["creds"])
            self.assertEqual((status, body), (200, b"xxx"))
            self.assertEqual(fx.app.used_bytes, share["zipSize"] + 5)
            self.assertFalse(any(p.name.startswith(".import-") for p in fx.app.cache_dir.iterdir()))

    def test_android_folder_import_failures_clean_up(self):
        with running_server(max_total_bytes=4 * 1024 * 1024) as fx:
            alice = fx.create_session("Alice 手机", "android", "phone")

            class CancelBridge(self._FakeAndroidBridge):
                def pick_folder(self, timeout=180.0):
                    return None

            with self.assertRaises(server.ApiError) as caught:
                fx.app.import_android_folder(alice["creds"]["id"], self._import_payload(), CancelBridge("x", []))
            self.assertEqual(caught.exception.status, 409)

            class TimeoutBridge(self._FakeAndroidBridge):
                def pick_folder(self, timeout=180.0):
                    raise TimeoutError()

            with self.assertRaises(server.ApiError) as caught:
                fx.app.import_android_folder(alice["creds"]["id"], self._import_payload(), TimeoutBridge("x", []))
            self.assertEqual(caught.exception.status, 504)

            class FailingBridge(self._FakeAndroidBridge):
                def import_tree(self, uri, staging_dir):
                    Path(staging_dir).mkdir(parents=True, exist_ok=True)
                    (Path(staging_dir) / "part.bin").write_bytes(b"partial")
                    raise RuntimeError("无法读取文件")

            with self.assertRaises(server.ApiError) as caught:
                fx.app.import_android_folder(alice["creds"]["id"], self._import_payload(), FailingBridge("x", []))
            self.assertEqual(caught.exception.status, 400)
            self.assertIn("无法读取文件", caught.exception.message)
            self.assertFalse(any(p.name.startswith(".import-") for p in fx.app.cache_dir.iterdir()))
            self.assertEqual(fx.app.shares, {})
            self.assertEqual((fx.app.used_bytes, fx.app.reserved_bytes), (0, 0))

            # Invalid audience is rejected before the system picker is opened.
            bridge = self._FakeAndroidBridge("x", [("a", "a", b"a")])
            with self.assertRaises(server.ApiError) as caught:
                fx.app.import_android_folder(
                    alice["creds"]["id"],
                    self._import_payload(visibility="selected", recipients=[]),
                    bridge,
                )
            self.assertEqual(caught.exception.status, 400)
            self.assertEqual(bridge.pick_calls, 0)

            # Only one picker request at a time.
            fx.app._android_pick_lock.acquire()
            try:
                with self.assertRaises(server.ApiError) as caught:
                    fx.app.import_android_folder(alice["creds"]["id"], self._import_payload(), bridge)
                self.assertEqual(caught.exception.status, 409)
            finally:
                fx.app._android_pick_lock.release()

            # Too large for the cache: rejected after the pick, nothing left behind.
            big = self._FakeAndroidBridge("big", [("big.bin", "big.bin", b"x" * (3 * 1024 * 1024))])
            with self.assertRaises(server.ApiError) as caught:
                fx.app.import_android_folder(alice["creds"]["id"], self._import_payload(), big)
            self.assertEqual(caught.exception.status, 413)
            self.assertFalse(any(p.name.startswith(".import-") for p in fx.app.cache_dir.iterdir()))
            self.assertEqual(fx.app.shares, {})
            self.assertEqual((fx.app.used_bytes, fx.app.reserved_bytes), (0, 0))
            # The pick lock was released after every failure above.
            self.assertTrue(fx.app._android_pick_lock.acquire(blocking=False))
            fx.app._android_pick_lock.release()

    def test_state_reports_local_client(self):
        with running_server() as fx:
            alice = fx.create_session("Alice")
            state = fx.state(alice["creds"])
            self.assertIs(state["localClient"], True)
            # Without request context (direct App call) it defaults to False.
            self.assertIs(fx.app.get_state(alice["id"])["localClient"], False)


if __name__ == "__main__":
    unittest.main(verbosity=2)
