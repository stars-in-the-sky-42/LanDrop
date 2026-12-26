# 项目交接与技术说明（LanDrop 2.1.1）

> 面向接手的开发者/智能体。**先读本文件，再改代码。**
> 用户向说明书：[README.md](../README.md)；方案依据与调研：[方案调研.md](方案调研.md)；工作区硬性约定：[AGENTS.md](../AGENTS.md)。

## 1. 当前状态

- 版本 `2.1.1`，`server.py` 中的 `VERSION` 为唯一版本来源；Android `versionName` 也由 `android/app/build.gradle.kts` 从 `server.py` 读取，`versionCode` 单独递增（当前为 3）；网页/管理页/文档里的版本号改版时一并更新。
- 已交付：**Windows 主机版**（Nuitka 单文件 `LanDrop.exe` + `启动快传.bat` 源码回退）。
- 已交付：**Android 主机 APK 首版**（`dist\LanDrop-Android-2.1.1.apk`，包名 `com.landrop.host`，`arm64-v8a`，Android 10+）。它通过 Chaquopy 17.2 复用本文件描述的 `server.py`/`web/`，原生层是 Java 控制面板 + `specialUse` 前台服务；用系统浏览器承载分享/管理页，不内嵌 WebView。2.1.0 起 Android 主机还支持在手机本机浏览器点「选择文件夹」调起系统 SAF 目录选择器并递归导入（见 §11）。实现与构建见 [ANDROID_HOST.md](ANDROID_HOST.md)。
- Android 版在 Android 13 真机做过基础验证，2.1.0 的「选择文件夹 → 系统 SAF 目录选择器 → 递归导入 → 主机打包 ZIP」已验证；Android 17 `ACCESS_LOCAL_NETWORK`、同网段另一设备、长时间后台/厂商保活仍未验证。不要把“已实现”写成“全部验证通过”。
- 主机启动后自动打开 `/admin#key=...` 管理后台；`/` 是分享页。
- 默认端口 `8787`；数据/缓存在程序旁的 `data`，可用 `--data-dir` 覆盖。

## 2. 工作区约定（硬性，详见 AGENTS.md）

- 所有下载、缓存、临时文件、虚拟环境、构建产物必须在工作区内；用 `.cache/tmp` 作为 `TEMP/TMP`，pip 缓存用 `.cache/pip`。
- 只用 `.venv\Scripts\python.exe`；基础解释器仅用于创建/重建 `.venv`：`D:\Programming\python\314\python.exe`。
- 本机 MSVC 位于 `D:\Programming\Microsoft Visual Studio\VS2026`；Nuitka 使用 `--msvc=latest`。**不要使用 PyInstaller**（已卸载/不再是构建链）。
- 命令在 PowerShell 中执行时注意原生 stderr 在 `$ErrorActionPreference='Stop'` 下会被当成错误；`build.ps1` 已用显式退出码检查。

## 3. 运行、构建与测试

```powershell
# 源码运行（开发调试）
.\.venv\Scripts\python.exe server.py --port 8787 --no-open
# 单元/协议测试（14 个用例，约 7 秒）
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
# 真实 Chrome 端到端（约 30 秒，输出 docs/screenshots/*.png）
.\.venv\Scripts\python.exe tests\e2e_ui.py
# 重新生成图标（改 tools/make_icon.py 的 SVG 后）
.\.venv\Scripts\python.exe tools\make_icon.py
# 重新编译 LanDrop.exe（Nuitka 4.4.3 + MSVC）
.\build.ps1
# 重新编译 Android release APK（Chaquopy + 工作区 JDK/SDK + Gradle wrapper）
.\build-android.ps1
```

- 构建日志：`.cache/build-nuitka.log`；Nuitka 输出 `dist\LanDrop.exe` 后复制为根目录 `LanDrop.exe`。
- Nuitka onefile 解包目录通过 `--onefile-tempdir-spec={PROGRAM_DIR}/.cache/landrop-runtime` 固定在程序旁，并作为缓存复用； `启动快传.bat` 把临时目录指向 `.cache\tmp`。
- 图标来源：`web/assets/favicon.svg`（浏览器）、`web/assets/icon.ico/.png`（exe 与页面，均由 `tools/make_icon.py` 重新生成）；改了生成器要重跑并重编 exe，否则 exe 图标不会更新。
- 测试相关环境：`tests/e2e_ui.py` 用系统 Chrome（`channel="chrome"`），不下载浏览器；运行前建议设 `TEMP/TMP` 到工作区 `.cache/tmp`。

## 4. 运行时架构

- 单进程 `ThreadingHTTPServer`（`AppServer` + `RequestHandler`），全部逻辑在 `server.py`；无第三方运行时依赖。
- 静态资源：`web/index.html` → `/`，`web/admin.html` → `/admin`，`web/assets/{app.js,admin.js,style.css,client-zip.js,qrcode.js,...}`；白名单 `ASSETS` 控制 `/assets/` 可访问文件。
- 实时通道：每个浏览器会话通过 `/api/events?client=&token=` 建 SSE；会话离线宽限 3 秒；`App.stop()` 向所有 SSE 队列投递 `None` 关闭。
- 身份：每个浏览器一个 `Session`（localStorage `landrop.credentials.v1` 保存 `id/token`，同浏览器多标签共享；`landrop.name.v1` 保存名称）。无账号、无密码；普通请求用 `X-Client-Id/X-Client-Token` 头，SSE 和下载用查询参数 `client/token`。
- 管理员：`App.admin_key` 每次启动随机生成（`secrets.token_urlsafe(24)`），启动日志打印 `http://localhost:PORT/admin#key=...` 并自动打开；管理 API 用 `X-Admin-Key` 头；管理页把 key 存 localStorage `landrop.adminKey.v1`，读取 URL hash 后 `history.replaceState` 去掉 hash。
- 管理页在**未认证前**隐藏 `#adminTopActions`（刷新 + 关闭服务器并退出），登录/状态校验成功后才显示；该容器在 `admin.html` 中初始 `hidden`，`admin.js` 的 `showLogin()` 再次隐藏。普通访客只看到“返回分享页”。

## 5. 数据模型（`server.py`）

```text
Session: id, token, name, platform, kind, created_at, subs[], offline_timer
Share:
  id, owner_id, owner_name, visibility("all"|"selected"), recipients(set),
  mode("files"|"zip"), packager("client"|"host"|None), compressed(bool),
  upload_allowance, upload_declared, file_count_declared, expiry_seconds(None=直到服务器关闭),
  reserved_remaining, status("uploading"|"packaging"|"active"), created_at, draft_updated_at,
  directory, zip_name, files[ShareFile], uploads[ShareFile], zip_storage, zip_size,
  pending_upload_bytes, uploads_inflight, uploaded_upload_bytes,
  ready_at, expires_at, download_count, inflight, active_reads, ended, end_reason
ShareFile: name, path, size, id, mime, storage   # files 为逻辑清单；uploads 为磁盘实体
```

- `Share.files` 永远是逻辑文件清单（分享页/管理页展示用）；`uploads` 只在未打包或 files 模式时持有磁盘文件；ZIP 模式完成后 `uploads` 清空、只留 `zip_storage`。
- 收款/计数相关：`download_count` 仅在流完整写完后 +1；`inflight` 为已预留未完成的下载名额；`active_reads` 为打开的文件引用数。
- 下载成功后如果 `max_downloads > 0 && download_count >= max_downloads && inflight == 0`，`_release_download` 调 `end_share(id, "limit_reached")`；如果还有 inflight 就等它们释放。
- 失败/中止下载只释放 inflight，不计次数；下载流每写一个 chunk 前调用 `_download_allowed`，因此取消可见性/任务被中断会中止正在下载的连接。
- 结束原因：`owner_stopped`, `owner_cancelled`（草稿取消）, `admin_stopped`, `expired`, `limit_reached`, `access_revoked`（仅通知被移除者，任务本身不结束）, `shutdown`, `upload_expired`, `packaging_failed`。
- 草稿：`ready_at is None` 的 uploading/packaging 任务；无上传活动超过 `draft_idle_seconds`（默认 600s）自动 `upload_expired`。草稿不会通知接收方，只通知 owner。

## 6. 缓存计费与预留（改这里前务必看懂）

- 全局字段：`used_bytes`（磁盘/逻辑已占）、`reserved_bytes`（已承诺未使用）、`max_total_bytes`（持久化上限）；`cache_snapshot_locked()` 返回 `limitBytes/usedBytes/reservedBytes/availableBytes/fileCount`。
- `Share.used_bytes = Σ uploads[].size + (zip_size if zip_storage else 0)`；`Share.reserved_remaining` 是该任务尚未转换成 used 的预留。
- 创建任务（`create_share`）：
  - `remaining = limit - used - reserved`；
  - **仅 `mode=zip, packager=host, compressed=True`** 要求 `upload_declared <= remaining // 2`（“超过可用缓存一半”直接 413，不进入上传）；这是为了覆盖服务器压缩时同时持有原件和压缩结果的峰值。files、本机 ZIP、主机只打包不压缩（store）不受半数规则限制。判断必须用 `packager == "host" and compressed`，不要只看 `packager`。
  - files 模式或 `mode=zip, packager=client`：`need = upload_declared`；
  - `mode=zip, packager=host`（压缩与不压缩都算）：`need = 2*upload_declared + 256*file_count + 4096`（上传本身 + 打包临时空间/头开销）。所有模式统一检查 `need <= remaining`，不满足时报“缓存空间不足：本次需要预留…当前可用…”。主机压缩先查半数，再查 `need`；主机 store 只查 `need`，所以实际可上传量同样是 `(remaining - overhead) // 2`，但原因不是半数规则。
  - 成功后 `reserved_bytes += need`，任务 `reserved_remaining = need`。
- 上传每个文件成功时：`reserved_remaining -= size`、`reserved_bytes -= size`、`used_bytes += size`、`uploads.append`。上传开始只增加 `pending_upload_bytes/uploads_inflight`，不动全局账；失败/中断不动账，但必须把 pending/inflight 减回去（`accounted` 标志避免重复扣减，代码已处理）。
- 主机打包成功时：`used_bytes += zip_size - raw_total`、`reserved_bytes -= overhead_remaining`，释放剩余预留，删除原始暂存，只留 `package.zip`。
- 本机打包（client）上传的是 ZIP 本身（`uploads_inflight/expected_upload_count=1`）：`upload_declared` 就是 ZIP blob 的实际字节数；`finalize_share` 把该 upload 转为 `zip_storage/zip_size`，`files` 用创建时带来的 manifest，`uploads=[]`。
- **Android 原生文件夹导入（`import_staged_share`，2.1.0）**：不经过浏览器上传。SAF 选择器选中的文件夹先由 Java 递归复制到 `cache/.import-<token>/`（实际字节数即大小）；`create_share` 用真实总字节数走同一套准入/预留（仅本机主机开启 ZIP 压缩时才有半数限制），然后每个文件移入任务目录并像一次成功上传那样记账（`uploads`/`uploaded_upload_bytes` 增加，`reserved_remaining/reserved_bytes` 减少、`used_bytes` 增加，`pending/inflight` 保持 0），最后调用 `finalize_share`（host ZIP 打包与广播、files 模式直接激活）。失败时 `end_share(share_id,"owner_cancelled")` 清理；暂存目录在 `finally` 删除。不要另写一套账面计算。
- 结束任务（`end_share`）：扣除 `reserved_remaining` 和当前 `used_bytes`；若 `active_reads=0 && uploads_inflight=0 && pending_upload_bytes=0` 立即删目录，否则放进 `retired_shares`，等最后一个读者/上传线程在 `_finish_retired`/`_release_download` 中清目录。
- 启动：清空 `data/cache/*`；读取 `data/settings.json` 的 `maxTotalBytes` 覆盖 CLI 初始值。管理员 `PATCH /api/admin/settings` 会保存并广播 `settings` 事件。
- `begin_shutdown`：设置 `shutting_down`，广播 `server_shutdown`，结束所有任务，最多等待 3 秒让 `retired_shares` 排空，再兜底 `rmtree` 并返回。`AppServer.request_shutdown()` 在 0.35s 后线程调用 `shutdown()`，主线程退出前若尚未 shutdown 会再次 `begin_shutdown()`（覆盖 Ctrl+C）。
- **修改账务后必须跑 `tests/test_server.py` 中 `test_admission_half_cache_rule_and_host_zip_headroom`、`test_host_zip_and_client_zip`、`test_upload_validation_and_cancel_cleanup`。**

## 7. HTTP API 与 SSE 事件

认证：`C` = 会话头（或下载/SSE 的查询参数）；`A` = `X-Admin-Key`；公开 = 无。

| 方法 | 路径 | 认证 | 说明 |
| --- | --- | --- | --- |
| GET | `/api/health` | 公开 | 健康检查 |
| POST | `/api/session` | 公开 | 注册/重连会话；body `{name,platform,kind,id?,token?}` |
| PATCH | `/api/session` | C | 改名 `{name}` |
| GET | `/api/state` | C | 自己、在线设备、收到的分享（recipient 视图）、我的分享（owner 视图）、limits/cache/host/serverNow；`localClient` 表示请求来自主机本机（回环地址或主机自己的局域网 IP） |
| GET | `/api/events` | 查询 C | SSE：`presence`, `share_created`, `share_updated`, `share_removed`, `settings`, `renamed`, `server_shutdown` |
| POST | `/api/shares` | C | 创建草稿；body 见下 |
| POST | `/api/shares/from-android-folder` | C；仅本机请求且 `host_platform=android` | Android 主机专用：调起系统文件夹选择器（SAF）→ 递归导入所选文件夹 → 直接创建 active 分享；body 同创建参数（`visibility/recipients/mode(zip|files)/compress/expiresInSeconds/maxDownloads/zipName?`），返回 `{share,cache,serverNow,folder}` |
| POST | `/api/shares/<id>/files?name=&path=` | C(owner) | 原始二进制请求体上传一个文件到草稿 |
| POST | `/api/shares/<id>/complete` | C(owner) | 完成上传/主机打包，激活分享并广播 |
| PATCH | `/api/shares/<id>` | C(owner) | 编辑 active 分享：`visibility/recipients/maxDownloads/expiresInSeconds(可 null)` |
| DELETE | `/api/shares/<id>` | C(owner) | 停止 active 分享/取消草稿并删缓存 |
| GET | `/api/shares/<id>/download?client=&token=` | 查询 C | 下载 ZIP 模式成品 |
| GET | `/api/shares/<id>/files/<fileId>/download?...` | 查询 C | 下载 files 模式单个文件 |
| GET | `/api/admin/state` | A | 全部在册任务（含草稿）、cache、onlineCount；**无下载链接** |
| PATCH | `/api/admin/settings` | A | `{maxTotalBytes}`；≥1MB，保存 `settings.json` |
| POST | `/api/admin/shares/<id>/stop` | A | 中断单个（草稿/激活均可） |
| POST | `/api/admin/shares/stop-all` | A | 中断全部 |
| POST | `/api/admin/shutdown` | A | 清空并关闭服务器 |
| GET | `/`, `/admin`, `/assets/<name>` | 公开 | 静态页面与资源 |

`POST /api/shares` 的 body 关键字段：
- 公共：`visibility("all"|"selected")`, `recipients[]`, `mode("files"|"zip")`, `compress`, `uploadBytes`, `fileCount`, `expiresInSeconds`（缺省 86400，`null`=直到服务器关闭，范围 60–2592000），`maxDownloads`（0=不限次，≤100000）。
- `mode=zip` 时还必须有 `packager`、`zipName`；`packager=client` 时必须给 `manifest:[{name,path,size}]`（数量 1..5000，`uploadBytes` 是 ZIP 实际大小），`fileCount` 服务端会改为 manifest 长度；`packager=host` 时 `fileCount` 是待上传原始文件数。
- 上传结束条件：客户端打包要求恰好 1 个 upload 且大小等于 `uploadBytes`；files/host-zip 要求 upload 数量 = `fileCount` 且字节合计 = `uploadBytes`。
- 编辑可见性时 `all` 的 recipients 传 `[]`；`selected` 至少一台且必须是已存在会话（不含 owner）。修改 `maxDownloads` 时：`0<new<download_count+inflight` → 409；`new==download_count` 且 `inflight=0` → 409（提示直接停止分享）；等于 `download_count+inflight` 且 inflight>0 允许，之后等下载完成自动结束。

## 8. 前端

- `app.js` 是经典脚本，无框架；所有动态 DOM 用 `h()` + `textContent`，不要拼接用户内容到 `innerHTML`（`innerHTML` 仅用于静态 SVG/QR）。
- 主状态：`state.queue / audienceMode / selectedRecipients / zipTouched / compressTouched / uploading / phase / tab("received"|"mine") / received / mine / cache / limits / host`。
- 可见对象：`audienceMode = "all" | "selected" | "none"`；`audienceTouched=false` 且仅一台其他设备在线时自动选中；创建成功后 `resetAudienceDefaults()` 重置。`all` 不保存人员名单，由服务端动态判定。
- 打包计划在 `computePlan()` 中计算：
  - `zip = zipTouched ? zipEnabled : 队列中是否有来自文件夹的项`；`forceHostZip` 用于本机打包失败后的回退。
  - 本机打包阈值 `clientZipLimit()`：手机 128MB，其余 512MB；`window.__LANDROP_CLIENT_ZIP_LIMIT__` 是 E2E 注入的覆盖值（数字字节）。
  - `canUseClientZip(compress)` 需要 `Blob, ReadableStream, TextEncoder, BigInt`，压缩还要求 `CompressionStream('deflate-raw')`。
  - 压缩默认：实际打包者（本机打包时是上传设备，否则是 `state.host.kind`）为手机 → store，否则 compress；用户改过 `compressSelect` 后 `compressTouched=true` 固定选择。
   - 前端可上传上限与后端同源：files 为全部 `availableBytes`；主机打包为 `(availableBytes - overhead) // 2`（压缩时是半数规则，store 时是“原件 + ZIP”两份预留）；本机打包 ZIP 不预检，生成后按实际字节数交给后端检查。`maxUploadReason` 决定缓存提示文案。
   - `basePayload(plan)` 生成创建请求；`packager=client` 时必须追加 `manifest`（见 `startShare`）。
- **手机端选择文件夹（2.1.0）**：
  - `pickFolderBtn` 点击：`isAndroidHostLocal()`（`host.platform=="android" && state.localClient===true && detected.platform=="android"`）→ `startAndroidFolderShare()`：POST `/api/shares/from-android-folder`，body `{...audiencePayload(), mode: state.zipTouched?state.zipEnabled:true → "zip"|"files", compress: state.compressTouched?state.compressEnabled:false, expiresInSeconds, maxDownloads}`；等待时显示 `#folderWaitDialog`（监听 cancel 阻止 Esc 关闭）。成功后 `upsertMine`、切到“我分享的”、`resetAudienceDefaults()`，不经过 queue/XHR；失败 409 且消息含“取消”时按 info toast，其余 error。
  - 其他 Android 浏览器：点「选择文件夹」→ `openFolderGuide()` 显示 `#folderGuideDialog`（多选文件 / 先压 ZIP / 换电脑；按钮“去选择文件”关闭后 `chooseFiles(fileInput)`）；`#folderHint` 由 `renderFolderHint()` 在每次 `renderQueue` 时更新（Android host 本机 / 其他 Android 两种文案，电脑隐藏）。
  - 电脑浏览器：仍走 `chooseFiles(folderInput)` / `webkitdirectory`，不变。
- 上传流水线（`startShare`）：
  1. `phase=packaging`（仅本机打包）→ `makeLocalZip()` 用本地 `client-zip` 的 `makeZip` 生成流，手动累加为 Blob；`cancelRequested` 可中止；失败（模块加载/压缩不支持）则设 `forceHostZip` 重算计划回退主机打包。
  2. 本机打包：POST `/api/shares` → XHR 上传 ZIP → POST complete。
  3. 非 ZIP/主机打包：POST `/api/shares` → 逐文件 XHR 上传（`state.activeItemKey` 记录当前项）→ `phase=finalizing` → POST complete。
  4. 任一步失败/取消：DELETE 草稿、恢复队列状态、toast；401 触发重连。成功后清空队列、重置 audience、切到 `我分享的`。
- `renderQueue()` 同时驱动队列、选项控件、缓存提示和按钮状态；`updateQueueProgress()` 只做进度 DOM 更新（避免每 chunk 重绘整个列表）。
- 下载 URL 由前端拼 `/api/shares/.../download?...&client=&token=`；管理页没有拼下载 URL 的代码。
- 倒计时基于 `serverOffset`（收到事件时用 `serverNow` 校准）、`tickCountdowns()` 每秒刷新；不要依赖客户端时钟。
- `admin.js`：读取 `#key=` 或 `?key=` → localStorage → `adminApi`（401 清 key 回登录）；1.5s 轮询 `/api/admin/state`；任务卡仅展示文件清单、无链接；关闭服务成功后显示 `#adminClosed` 并停止轮询。

## 9. 测试与截图

- `tests/test_server.py`：14 个 `unittest`，自带 `Fixture` 启 HTTP/SSE，使用 `.cache/tests` 和临时 data dir；覆盖可见性/all、未来设备、缓存准入与预留、下载配额与并发预留逻辑、编辑、过期/草稿/后台清理、管理后台、上传校验、静态/越权、Android 文件夹导入（FakeBridge 注入，ZIP/逐文件、失败清理、超时/取消/并发互斥/413、`localClient`）。
- `tests/e2e_ui.py`：自带 `LiveServer`（端口 0，127.0.0.1），启动真实 Chrome（桌面 + Android UA 手机上下文 + 管理页），在 `docs/screenshots/` 重写 `desktop.png`、`mobile.png`、`admin.png`；`window.__LANDROP_CLIENT_ZIP_LIMIT__=1` 用来强制走主机打包路径。测试中 `page.on("dialog")` 自动接受确认框。
- 管理页登录测试会故意发一次错误密钥，浏览器控制台会有一条预期 401 网络日志；脚本在末尾只过滤该类日志，其余 console/pageerror 会导致失败。**不要为了让测试过而放宽到忽略全部 console 错误。**
- 发布前的额外人工/脚本检查：启动新 `LanDrop.exe`，用真实浏览器完成“上传→ZIP 下载→管理页登录→关闭服务器”，确认进程退出且 `data/cache` 为空；该 exe 冒烟没有固化为脚本（可参照 `tests/e2e_ui.py` 快速改一个）。
- 文档截图是测试产物：每次跑 E2E 会更新；如果改了布局/图标，需要重新跑 E2E 再提交截图。

## 10. 易踩坑/不变量（新增功能前读）

1. **查询串必须每次从 `self.path` 重新解析**。`RequestHandler` 会在同一 keep-alive 连接上处理多个请求；旧实现按实例缓存 `_query_cache`，下载请求的 `client/token` 污染了后续上传的 `to/batch`，导致 400。现 `query` 属性每次解析，勿改回缓存。
2. **JSON 响应和无 Content-Length SSE/下载响应都应关闭连接**；`send_json()` 固定 `Connection: close`，`start_download()` 也关闭。这样即使请求体未读（被拒的上传/管理请求）也不会被当成下一请求解析。
3. **`upload_share_file` 的 pending/accounted 逻辑**：成功时在锁内只扣一次，`finally` 用 `accounted` 防止二次扣减；改上传流程务必保持 `reserved_bytes/used_bytes/uploads_inflight/pending_upload_bytes` 守恒并跑测试。
4. **Nuitka 路径**：`sys.argv[0]` 是原始 exe，`__file__` 在 onefile 解包目录；`runtime_root()` 用前者定位 `data`，`asset_root()` 用 `__compiled__.containing_dir` / `__file__` 等候选定位 `web`。改路径逻辑需同时验证源码与打包 exe。
5. **管理员后台永远不导出下载链接**；不要把 `downloadUrl`/`zipUrl` 或可下载的 `id` 加进 admin 视图；不要在未登录时显示任何管理操作按钮（当前由 `#adminTopActions` 包装 refresh+shutdown，登录后显示）。`admin.html` 必须保持初始 `hidden`，避免 JS 加载前闪现。
6. **`all` 的语义**：对除 owner 外的所有会话可见，包括 `register_session` 之后才出现的新会话；`selected` 是创建时/编辑时的接收方快照。移除可见对象的通知只发给被移除者，不结束分享；owner 收到 `share_updated`。
7. **主机打包预留公式不要简化成 2×上传**，必须加上 ZIP 头开销 (`256×文件数 + 4096`)；`need > remaining` 时报的是缓存空间不足而非半数规则。压缩最终大小可能略大于原始大小（ZIP 头），不要假设 `zip_size <= raw_total`。
8. **配额/次数**：`inflight` 必须计入剩余次数的显示与编辑下限；完成 +1、失败回退不计；配额达到且 inflight=0 才自动结束。改 `serve_share_download`/`_release_download` 要保持这一语义。
9. **清理**：结束任务时若还有下载引用或上传线程，不能立刻 `rmtree` 其目录；走 `retired_shares` 与 `_finish_retired`。启动时无条件清空 cache；设置文件 `settings.json` 不能放在 cache 里被清掉。
10. **测试用 SSE/临时文件**：`SseClient.close()` 必须关闭 `resp` 与 `conn` 才能让服务端及时看到断开；测试结束要删临时 data dir，避免 `.cache/tests` 残留。
11. **图标/文档**：改 `tools/make_icon.py` 后要重跑并重编 exe；改 API/规则/文案后同步 README、ARCHITECTURE、方案调研（避免三处不一致）。已过时的描述应删除而不是保留“历史版本如何如何”。

## 11. Android 主机 APK（首版已实现）

完整说明见 [ANDROID_HOST.md](ANDROID_HOST.md)（用法、构建、验证、未验证项），调研依据见 [ANDROID_HOST_PREP.md](ANDROID_HOST_PREP.md)，真机操作清单见 [ANDROID_PHONE_TEST_LOG.md](ANDROID_PHONE_TEST_LOG.md)。

关键实现约束：

- `android/` 是独立的 Gradle 工程；`server.py` 与 `web/` 仍是根目录唯一源码，由 `app/build.gradle.kts` 的 `syncPythonSources` 同步进 Chaquopy，不要手工复制出第二份。
- `android_host.py` 包装 `server.App`/`AppServer`：`initialize()` 建服务并绑定端口，`serve()` 阻塞，`stop()` 走正常 `begin_shutdown()`/缓存清理。Android 的 LAN 地址由 `HostService` 枚举 `NetworkInterface` 传入；主机身份为 `android`/`phone`。
- 原生层是 Java + framework Views，没有 Compose/AndroidX；Service 使用 `specialUse` 前台服务、通知、`PARTIAL_WAKE_LOCK`/`WifiLock`。系统浏览器打开 `127.0.0.1`；APK 不访问手机文件，也不内嵌 WebView。
- 管理后台“关闭服务器并退出”在 Android 上停止服务并清缓存，不保证杀进程；`START_NOT_STICKY`，进程死亡后旧分享失效、下次启动清缓存。release 不打印管理密钥；debug 包会打印。
- 工具链（JDK 17、SDK 37、Gradle 9.6、Gradle wrapper）都在 `.tools`/`.cache`；工作区含中文路径，`build-android.ps1` 用临时 `subst X:` ASCII 视图构建。release keystore 在 `.tools/android-keystore/`，丢失后不能覆盖升级。
- 2.1.0 新增 `FolderPicker.java`（SAF 选夹 + 通知兜底 + 递归复制到暂存）、`FolderPickActivity.java`（透明 trampoline，manifest 里 `taskAffinity="com.landrop.host.pick"`/`excludeFromRecents`，`ACTION_OPEN_DOCUMENT_TREE`）、`python/android_folder.py`（Chaquopy 桥：`requestPick`/`on_pick_result`/`importTreeToStaging`/`releaseTree`）。页面仅在本机请求时可用；启动 Activity 先直接 `startActivity`，约 0.9 秒内 Activity 未 ack 则发高优先级通知（PendingIntent 拉起同一个 Activity）作为后台启动受限时的兜底；同一时间只允许一个待选请求（`App._android_pick_lock`）。授权读取后 Python 立即复制并 `releasePersistableUriPermission`。真机验证见 ANDROID_HOST.md；Android 17 的 `ACCESS_LOCAL_NETWORK` 权限请求、同网段其他设备访问、锁屏/热点/厂商保活仍是待测项。
