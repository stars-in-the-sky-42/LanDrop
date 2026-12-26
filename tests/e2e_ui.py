"""Browser end-to-end test for the LanDrop 2 share workflow.

Uses the locally installed Chrome through Playwright (no browser download).
Covers: auto-selected one-to-one audience, "所有人可见" incl. future devices,
client-side ZIP for folders, host-side ZIP fallback, files mode, quota and
expiry UI, editing a live share, downloads, admin login, cache limit, stopping
shares and server shutdown.
"""

from __future__ import annotations

import shutil
import sys
import threading
import time
import uuid
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import server  # noqa: E402
from playwright.sync_api import expect, sync_playwright  # noqa: E402

WORK = ROOT / ".cache" / "e2e"
SOURCE = ROOT / ".cache" / "e2e-source"
DOWNLOADS = WORK / "downloads"
SHOTS = ROOT / "docs" / "screenshots"


class LiveServer:
    def __init__(self):
        self.data_dir = WORK / f"data-{uuid.uuid4().hex[:8]}"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.config = server.Config(
            host="127.0.0.1", port=0, data_dir=self.data_dir, web_dir=ROOT / "web",
            max_file_bytes=200 * 1024 * 1024, max_total_bytes=20 * 1024 ** 3,
            min_free_bytes=0, sse_ping_seconds=3.0, offline_grace_seconds=0.8,
            cleanup_interval_seconds=0.2, draft_idle_seconds=600.0,
        )
        self.app = server.App(self.config)
        self.httpd = server.AppServer(("127.0.0.1", 0), self.app)
        self.port = int(self.httpd.server_address[1])
        self.config.port = self.port
        self.base = f"http://127.0.0.1:{self.port}"
        self.app.start()
        self.thread = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self.thread.start()

    def close(self):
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


def make_sources():
    if SOURCE.exists():
        shutil.rmtree(SOURCE)
    folder = SOURCE / "报告"
    (folder / "子目录").mkdir(parents=True, exist_ok=True)
    (folder / "第一份.txt").write_text("第一份文件内容：来自电脑。\n", encoding="utf-8")
    (folder / "子目录" / "第二份.txt").write_text("second file from desktop 12345\n", encoding="utf-8")
    info = SOURCE / "资料"
    info.mkdir(parents=True, exist_ok=True)
    (info / "规格.txt").write_text("这是一个由主机打包的资料文件。\n" * 8, encoding="utf-8")
    (info / "说明.md").write_text("# 资料说明\n\n- 第一项\n- 第二项\n", encoding="utf-8")
    phone = SOURCE / "手机相册"
    phone.mkdir(parents=True, exist_ok=True)
    (phone / "照片说明.txt").write_text("仅用于检查手机端默认打包设置。\n", encoding="utf-8")
    plain = SOURCE / "desktop"
    plain.mkdir(exist_ok=True)
    (plain / "手机A.txt").write_text("phone file A content\n", encoding="utf-8")
    (plain / "手机B.txt").write_text("phone file B content\n", encoding="utf-8")
    (plain / "短讯.txt").write_text("一条简短消息。\n", encoding="utf-8")
    return SOURCE


def main() -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    DOWNLOADS.mkdir(parents=True, exist_ok=True)
    SHOTS.mkdir(parents=True, exist_ok=True)
    src = make_sources()
    live = LiveServer()
    errors: list[str] = []
    downloads: list[Path] = []

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)

            def new_page(name: str, width: int, height: int, *, mobile: bool = False, init_script: str | None = None, label: str = ""):
                context_kwargs = dict(
                    viewport={"width": width, "height": height},
                    locale="zh-CN",
                    accept_downloads=True,
                    is_mobile=mobile,
                    has_touch=mobile,
                    device_scale_factor=2 if mobile else 1,
                )
                if mobile:
                    context_kwargs["user_agent"] = "Mozilla/5.0 (Linux; Android 14; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
                context = browser.new_context(**context_kwargs)
                page = context.new_page()
                if init_script:
                    page.add_init_script(init_script)
                tag = label or name
                page.on("pageerror", lambda exc, tag=tag: errors.append(f"{tag} pageerror: {exc}"))
                page.on("console", lambda msg, tag=tag: errors.append(f"{tag} console: {msg.text}") if msg.type == "error" else None)
                page.on("dialog", lambda dialog: _accept(dialog))
                page.goto(live.base, wait_until="domcontentloaded")
                expect(page.locator("#connPill")).to_have_attribute("data-state", "online", timeout=10000)
                return page

            def _accept(dialog):
                try:
                    dialog.accept()
                except Exception:
                    pass

            def rename(page, name: str):
                page.locator("#meBtn").click()
                expect(page.locator("#renameDialog")).to_have_attribute("open", "")
                page.locator("#renameInput").fill(name)
                page.locator("#renameSaveBtn").click()
                expect(page.locator("#renameDialog")).not_to_have_attribute("open", "")
                expect(page.locator("#meName")).to_have_text(name)

            def remove_toasts(page):
                page.evaluate("document.querySelectorAll('.toast').forEach((node) => node.remove())")

            def download_from(page, locator, filename: str) -> Path:
                with page.expect_download() as info:
                    locator.click()
                out = DOWNLOADS / f"{uuid.uuid4().hex[:8]}-{filename}"
                info.value.save_as(str(out))
                downloads.append(out)
                return out

            # ------------------------------------------------------ A + B join
            alice = new_page("desktop", 1440, 1000, label="Alice")
            expect(alice.locator("#meName")).to_have_text("Windows 电脑")
            expect(alice.locator("#inviteUrl")).to_have_text(live.base)
            rename(alice, "Alice 的电脑")

            bob = new_page("phone", 390, 844, mobile=True, label="Bob")
            expect(bob.locator("#meName")).to_have_text("Android 手机")
            expect(bob.locator(".side-col")).to_be_hidden()
            expect(bob.locator(".device-card", has_text="Alice 的电脑")).to_have_count(1, timeout=5000)
            expect(bob.locator("#targetContent")).to_contain_text("Alice 的电脑")
            rename(bob, "小明的手机")
            expect(alice.locator(".device-card", has_text="小明的手机")).to_have_count(1, timeout=5000)
            expect(alice.locator("#targetContent")).to_contain_text("小明的手机")

            # ---------------------------- A: folder -> ZIP on client, quota 2
            alice.locator("#folderInput").set_input_files(str(src / "报告"))
            expect(alice.locator("#queue .queue-item")).to_have_count(2)
            expect(alice.locator("#zipToggle")).to_be_checked()
            expect(alice.locator("#compressSelect")).to_have_value("compress")
            expect(alice.locator("#zipHint")).to_contain_text("由本机")
            expect(alice.locator("#cacheHint")).to_contain_text("本机打包后上传")
            expect(alice.locator("#compressField")).to_be_visible()
            alice.locator("#expirySelect").select_option("until_shutdown")
            alice.locator("#quotaMode").select_option("limited")
            alice.locator("#quotaInput").fill("2")
            expect(alice.locator("#sendBtn")).to_have_text("创建分享 · 2 个文件")
            alice.locator("#sendBtn").click()
            expect(alice.locator("#queue")).to_be_hidden(timeout=15000)
            expect(alice.locator("#tabSent")).to_have_class("tab is-active")
            expect(alice.locator("#sentCount")).to_have_text("1")
            s1_card = alice.locator("#transferList .batch", has_text="分享给指定设备")
            expect(s1_card).to_have_count(1)
            expect(s1_card).to_contain_text("ZIP · 本机打包 · 已压缩")
            expect(s1_card).to_contain_text("报告.zip")
            expect(s1_card).to_contain_text("已下载 0 次 / 最多 2 次")
            expect(s1_card).to_contain_text("直到服务器关闭")

            bob_inbox = bob.locator("#transferList .batch", has_text="来自 Alice 的电脑")
            expect(bob_inbox).to_have_count(1, timeout=8000)
            expect(bob_inbox).to_contain_text("报告.zip")
            expect(bob_inbox).to_contain_text("还可下载 2 次")
            expect(bob_inbox).to_contain_text("直到服务器关闭")
            expect(bob.locator("#inboxCount")).to_have_text("1")
            zip_path = download_from(bob, bob_inbox.locator("a.chip-btn", has_text="下载 ZIP"), "client-share.zip")
            with zipfile.ZipFile(zip_path) as archive:
                assert archive.testzip() is None
                names = archive.namelist()
                assert "报告/第一份.txt" in names and "报告/子目录/第二份.txt" in names, names
                assert "第一份文件内容" in archive.read("报告/第一份.txt").decode("utf-8")
                assert "second file" in archive.read("报告/子目录/第二份.txt").decode("utf-8")
            expect(bob_inbox).to_contain_text("还可下载 1 次", timeout=5000)
            expect(s1_card).to_contain_text("已下载 1 次 / 最多 2 次", timeout=5000)

            # B: phone folder ZIP defaults - client packager, no compression.
            bob.locator("#folderInput").set_input_files(str(src / "手机相册"))
            expect(bob.locator("#queue .queue-item")).to_have_count(1)
            expect(bob.locator("#zipToggle")).to_be_checked()
            expect(bob.locator("#compressSelect")).to_have_value("store")
            expect(bob.locator("#zipHint")).to_contain_text("由本机")
            bob.locator("#clearQueueBtn").click()
            expect(bob.locator("#queue")).to_be_hidden()

            # ----------------------- B: plain files -> no ZIP, unlimited quota
            bob.locator("#fileInput").set_input_files([str(src / "desktop" / "手机A.txt"), str(src / "desktop" / "手机B.txt")])
            expect(bob.locator("#queue .queue-item")).to_have_count(2)
            expect(bob.locator("#zipToggle")).not_to_be_checked()
            expect(bob.locator("#compressField")).to_be_hidden()
            expect(bob.locator("#targetContent")).to_contain_text("Alice 的电脑")
            bob.locator("#sendBtn").click()
            expect(bob.locator("#queue")).to_be_hidden(timeout=10000)
            expect(bob.locator("#sentCount")).to_have_text("1")
            s2_card = bob.locator("#transferList .batch", has_text="分享给指定设备")
            expect(s2_card).to_contain_text("逐个文件")
            expect(s2_card).to_contain_text("已下载 0 次 · 不限次")
            expect(s2_card).to_contain_text("手机A.txt")

            expect(alice.locator("#inboxCount")).to_have_text("1", timeout=8000)
            expect(alice.locator("#tabInbox")).to_have_class("tab has-new")
            alice.locator("#tabInbox").click()
            a_s2 = alice.locator("#transferList .batch", has_text="来自 小明的手机")
            expect(a_s2.locator(".file-row")).to_have_count(2)
            expect(a_s2).to_contain_text("不限次下载")
            file_path = download_from(alice, a_s2.locator("a.icon-btn").first, "phone-file.txt")
            assert "phone file" in file_path.read_text(encoding="utf-8")
            expect(s2_card).to_contain_text("已下载 1 次 · 不限次", timeout=5000)

            # ------------------- C joins later; old selected shares stay hidden
            carol = new_page("desktop", 1280, 900, init_script="window.__LANDROP_CLIENT_ZIP_LIMIT__ = 1;", label="Carol")
            expect(carol.locator(".device-card", has_text="Alice 的电脑")).to_have_count(1, timeout=5000)
            expect(carol.locator(".empty-state")).to_contain_text("还没有收到分享")
            expect(carol.locator("#inboxCount")).to_have_text("0")
            rename(carol, "Carol 的电脑")
            expect(alice.locator(".device-card", has_text="Carol 的电脑")).to_have_count(1, timeout=5000)
            expect(bob.locator(".device-card", has_text="Carol 的电脑")).to_have_count(1, timeout=5000)

            # C: all visible + folder ZIP forced to host packaging, quota 1
            carol.locator(".audience-all").click()
            expect(carol.locator("#targetContent")).to_contain_text("所有人可见")
            carol.locator("#folderInput").set_input_files(str(src / "资料"))
            expect(carol.locator("#queue .queue-item")).to_have_count(2)
            expect(carol.locator("#zipToggle")).to_be_checked()
            expect(carol.locator("#compressSelect")).to_have_value("compress")
            expect(carol.locator("#zipHint")).to_contain_text("由主机")
            expect(carol.locator("#cacheHint")).to_contain_text("服务器压缩需同时保留原始文件与压缩结果")
            # Host ZIP-store needs two copies of the data too, but its hint must
            # explain the 2x reservation, not the compression-only half rule.
            carol.locator("#compressSelect").select_option("store")
            expect(carol.locator("#cacheHint")).to_contain_text("需预留两倍上传空间")
            expect(carol.locator("#cacheHint")).not_to_contain_text("一半")
            carol.locator("#compressSelect").select_option("compress")
            carol.locator("#quotaMode").select_option("limited")
            carol.locator("#quotaInput").fill("1")
            carol.locator("#sendBtn").click()
            expect(carol.locator("#queue")).to_be_hidden(timeout=15000)
            expect(carol.locator("#sentCount")).to_have_text("1")
            c_card = carol.locator("#transferList .batch", has_text="所有人可见")
            expect(c_card).to_contain_text("ZIP · 主机打包 · 已压缩", timeout=5000)
            expect(c_card).to_contain_text("资料.zip")
            expect(c_card).to_contain_text("已下载 0 次 / 最多 1 次")

            expect(alice.locator("#inboxCount")).to_have_text("2", timeout=8000)
            expect(bob.locator("#inboxCount")).to_have_text("2", timeout=8000)

            # D joins after the all-visible share: it must see only that share.
            dave = new_page("desktop", 1280, 900, label="Dave")
            expect(dave.locator("#connPill")).to_have_attribute("data-state", "online", timeout=8000)
            expect(dave.locator("#inboxCount")).to_have_text("1", timeout=8000)
            d_card = dave.locator("#transferList .batch", has_text="来自 Carol 的电脑")
            expect(d_card).to_contain_text("所有人可见")
            expect(d_card).to_contain_text("资料.zip")
            expect(dave.locator("#transferList .batch", has_text="来自 Alice 的电脑")).to_have_count(0)
            expect(dave.locator("#transferList .batch", has_text="来自 小明的手机")).to_have_count(0)
            rename(dave, "Dave 的电脑")
            expect(alice.locator(".device-card", has_text="Dave 的电脑")).to_have_count(1, timeout=5000)

            # Screenshots of a representative live state.
            alice.locator("#tabInbox").click()
            alice.evaluate("window.scrollTo(0, 0)")
            remove_toasts(alice)
            alice.wait_for_timeout(350)
            alice.screenshot(path=str(SHOTS / "desktop.png"), full_page=True)
            bob.locator("#tabInbox").click()
            bob.evaluate("window.scrollTo(0, 0)")
            remove_toasts(bob)
            bob.wait_for_timeout(350)
            bob.screenshot(path=str(SHOTS / "mobile.png"), full_page=True)

            # A downloads C's host-packaged ZIP; quota 1 ends the share everywhere.
            a_s3 = alice.locator("#transferList .batch", has_text="来自 Carol 的电脑")
            expect(a_s3).to_contain_text("还可下载 1 次")
            host_zip = download_from(alice, a_s3.locator("a.chip-btn", has_text="下载 ZIP"), "host-share.zip")
            with zipfile.ZipFile(host_zip) as archive:
                assert archive.testzip() is None
                names = archive.namelist()
                assert "资料/规格.txt" in names and "资料/说明.md" in names, names
                assert "主机打包的资料文件" in archive.read("资料/规格.txt").decode("utf-8")
            expect(carol.locator("#sentCount")).to_have_text("0", timeout=5000)
            expect(carol.locator("#transferList .empty-state")).to_contain_text("还没有创建分享")
            expect(alice.locator("#inboxCount")).to_have_text("1", timeout=5000)
            expect(bob.locator("#inboxCount")).to_have_text("1", timeout=5000)
            expect(dave.locator("#inboxCount")).to_have_text("0", timeout=5000)

            # -------------------------- B edits S2: all visible, quota 2, until shutdown
            bob.locator("#tabSent").click()
            expect(bob.locator("#transferList .batch")).to_have_count(1)
            bob.locator("#transferList .batch button", has_text="编辑").click()
            expect(bob.locator("#editDialog")).to_have_attribute("open", "")
            bob.locator("#editAudienceGrid .audience-all").click()
            expect(bob.locator("#editAudienceGrid .audience-all")).to_have_attribute("aria-pressed", "true")
            bob.locator("#editQuotaMode").select_option("limited")
            bob.locator("#editQuotaInput").fill("2")
            bob.locator("#editExpirySelect").select_option("until_shutdown")
            bob.locator("#editSaveBtn").click()
            expect(bob.locator("#editDialog")).not_to_have_attribute("open", "")
            bob_edited = bob.locator("#transferList .batch")
            expect(bob_edited).to_contain_text("所有人可见", timeout=5000)
            expect(bob_edited).to_contain_text("已下载 1 次 / 最多 2 次")
            expect(bob_edited).to_contain_text("直到服务器关闭")
            expect(dave.locator("#inboxCount")).to_have_text("1", timeout=8000)
            d_s2 = dave.locator("#transferList .batch", has_text="来自 小明的手机")
            expect(d_s2).to_contain_text("还可下载 1 次")
            expect(d_s2).to_contain_text("直到服务器关闭")
            a_s2 = alice.locator("#transferList .batch", has_text="来自 小明的手机")
            expect(a_s2).to_contain_text("所有人可见")
            expect(a_s2).to_contain_text("还可下载 1 次")

            # Dave downloads one file: count reaches 2, share ends.
            d_file = download_from(dave, d_s2.locator("a.icon-btn").first, "dave-file.txt")
            assert "phone file" in d_file.read_text(encoding="utf-8")
            expect(bob.locator("#sentCount")).to_have_text("0", timeout=5000)
            expect(dave.locator("#inboxCount")).to_have_text("0", timeout=5000)
            expect(alice.locator("#inboxCount")).to_have_text("0", timeout=5000)
            expect(alice.locator("#transferList .empty-state")).to_contain_text("还没有收到分享")
            expect(dave.locator("#transferList .empty-state")).to_contain_text("还没有收到分享")

            # --------------------------- A creates a second plain-file share S4
            expect(alice.locator("#targetContent")).to_contain_text("小明的手机")
            alice.locator("#fileInput").set_input_files([str(src / "desktop" / "短讯.txt")])
            expect(alice.locator("#queue .queue-item")).to_have_count(1)
            expect(alice.locator("#zipToggle")).not_to_be_checked()
            alice.locator("#sendBtn").click()
            expect(alice.locator("#queue")).to_be_hidden(timeout=10000)
            expect(alice.locator("#sentCount")).to_have_text("2")
            expect(bob.locator("#inboxCount")).to_have_text("2", timeout=8000)

            # -------------------------------------------------------- admin
            admin_ctx = browser.new_context(viewport={"width": 1366, "height": 950}, locale="zh-CN", accept_downloads=True)
            admin = admin_ctx.new_page()
            admin.on("pageerror", lambda exc: errors.append(f"admin pageerror: {exc}"))
            admin.on("console", lambda msg: errors.append(f"admin console: {msg.text}") if msg.type == "error" else None)
            admin.on("dialog", lambda dialog: _accept(dialog))
            admin.goto(f"{live.base}/admin", wait_until="domcontentloaded")
            expect(admin.locator("#adminLogin")).to_be_visible()
            expect(admin.locator("#adminDashboard")).to_be_hidden()
            expect(admin.locator("#shutdownBtn")).to_be_hidden()
            expect(admin.locator("#adminTopActions")).to_be_hidden()
            admin.locator("#adminKeyInput").fill("wrong-key")
            admin.locator("#adminLoginBtn").click()
            expect(admin.locator("#adminLoginError")).to_be_visible(timeout=5000)
            expect(admin.locator("#shutdownBtn")).to_be_hidden()
            admin.locator("#adminKeyInput").fill(live.app.admin_key)
            admin.locator("#adminLoginBtn").click()
            expect(admin.locator("#adminDashboard")).to_be_visible(timeout=5000)
            expect(admin.locator("#shutdownBtn")).to_be_visible()
            expect(admin.locator("#adminTaskList .admin-task")).to_have_count(2, timeout=5000)
            expect(admin.locator("#adminTaskList .admin-task", has_text="报告.zip")).to_have_count(1)
            expect(admin.locator("#adminTaskList .admin-task", has_text="短讯.txt")).to_have_count(1)
            expect(admin.locator("#adminTaskList a")).to_have_count(0)
            expect(admin.locator("#adminTaskList button", has_text="下载")).to_have_count(0)
            expect(admin.locator("#statShares")).to_have_text("2")
            expect(admin.locator("#statOnline")).to_have_text("4")
            expect(admin.locator("#adminClosed")).to_be_hidden()

            # Cache limit: 20 -> 25 GB, persisted.
            admin.locator("#cacheLimitInput").fill("25")
            admin.locator("#cacheSaveBtn").click()
            expect(admin.locator("#cacheLimitInput")).to_have_value("25.0", timeout=5000)
            assert live.app.max_total_bytes == 25 * 1024 ** 3
            admin.evaluate("document.querySelectorAll('.toast').forEach((node) => node.remove())")
            admin.screenshot(path=str(SHOTS / "admin.png"), full_page=True)

            # Stop the client-ZIP share S1 specifically.
            admin.locator("#adminTaskList .admin-task", has_text="报告.zip").locator("button", has_text="中断").click()
            expect(admin.locator("#adminTaskList .admin-task")).to_have_count(1, timeout=5000)
            expect(alice.locator("#sentCount")).to_have_text("1", timeout=5000)
            expect(bob.locator("#inboxCount")).to_have_text("1", timeout=5000)

            # Stop all remaining tasks.
            admin.locator("#stopAllBtn").click()
            expect(admin.locator("#adminTaskList .admin-task")).to_have_count(0, timeout=5000)
            expect(admin.locator("#adminTaskList .empty-state")).to_be_visible()
            expect(admin.locator("#statShares")).to_have_text("0")
            expect(alice.locator("#sentCount")).to_have_text("0", timeout=5000)
            expect(bob.locator("#inboxCount")).to_have_text("0", timeout=5000)
            assert not [p for p in live.app.cache_dir.rglob("*") if p.is_file()]
            assert live.app.used_bytes == 0 and live.app.reserved_bytes == 0

            # Shut down and exit: cache must be empty, admin overlay visible, clients notified.
            admin.locator("#shutdownBtn").click()
            expect(admin.locator("#adminClosed")).to_be_visible(timeout=8000)
            expect(admin.locator("#adminClosedTitle")).to_have_text("服务器已关闭")
            live.thread.join(timeout=5)
            assert not live.thread.is_alive(), "server thread should stop after shutdown"
            assert live.app.shutting_down
            assert not [p for p in live.app.cache_dir.rglob("*") if p.is_file()]
            assert live.app.used_bytes == 0 and live.app.reserved_bytes == 0
            expect(alice.locator("#fatal")).to_be_visible(timeout=5000)
            expect(alice.locator("#fatalTitle")).to_have_text("主机已关闭分享服务")
            expect(bob.locator("#fatal")).to_be_visible(timeout=5000)
            expect(alice.locator("#retryBtn")).to_be_hidden()

            # Admin polling may race with the intentional shutdown; ignore only
            # that network log line, never page errors or other console errors.
            real_errors = [
                line for line in errors
                if not (line.startswith("admin console:") and "Failed to load resource" in line)
            ]
            if real_errors:
                raise AssertionError("Browser errors:\n" + "\n".join(real_errors))
            browser.close()
        print("E2E UI flow passed.")
        print("Screenshots:", SHOTS / "desktop.png", SHOTS / "mobile.png", SHOTS / "admin.png")
        return 0
    finally:
        try:
            live.close()
        except Exception:
            pass
        if errors:
            print("Browser errors (raw):")
            for line in errors:
                print("  ", line)


if __name__ == "__main__":
    raise SystemExit(main())
