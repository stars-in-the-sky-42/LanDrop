# Android 主机 APK 开发准备（调研与实施计划）

> **状态：调研/准备文档；Android 主机 APK 首版已于 2026-12-15 实现。**
> 当前实现、构建、用法与验证记录见 [ANDROID_HOST.md](ANDROID_HOST.md)；手机上执行过的操作见 [ANDROID_PHONE_TEST_LOG.md](ANDROID_PHONE_TEST_LOG.md)。本文保留决策依据；最终实现与下文最初建议的差异（尤其是 Compose 改为 Java + framework Views）以实现文档为准。
> 调研/编写日期：2026-12-14。对应 Windows 主版本：LanDrop 2.0.0。
> 读者：下一步接手 Android 开发的开发者/智能体。开始实现前先读本文件，再读 [README.md](../README.md) 与 [ARCHITECTURE.md](ARCHITECTURE.md)。

## 0. 一页结论

| 项目 | 建议（v1 首选） |
| --- | --- |
| 核心服务 | **Chaquopy 17.2 + Python 3.14.8 直接运行现有 `server.py`**，不先重写 Kotlin/Java HTTP 服务 |
| 原生部分 | 最终实现：Java + framework Views 的轻量控制面板 + `specialUse` 前台服务；未使用 Compose/AndroidX |
| UI 形态 | 已确认：主功能在系统浏览器；APK 只做轻量控制面板 |
| 分享/管理页面 | **交给系统浏览器**（`http://127.0.0.1:<port>/`、`/admin#key=...`），v1 不在 APK 内嵌 WebView |
| 编译/目标 SDK | `compileSdk = 37`，`targetSdk = 37`；建议 `minSdk = 29`（Android 10） |
| 工具链 | AGP 9.5.x + Gradle 9.6.0 + JDK 17；无 Compose/AndroidX；全部装在 `.tools/` |
| ABI | `arm64-v8a` 发布；`x86_64` 仅用于模拟器调试；Python 3.14 仅支持 64 位 |
| 权限 | `ACCESS_LOCAL_NETWORK`（Android 17 运行时权限）、`FOREGROUND_SERVICE`/`FOREGROUND_SERVICE_SPECIAL_USE`、`POST_NOTIFICATIONS`、`INTERNET`、`WAKE_LOCK` 等；不需要存储权限 |
| 数据 | `context.filesDir/data`；服务启动清空 cache；`settings.json` 跨重启保留；**关闭系统备份** |
| 下一步 | 首版已实现；剩余验证见 [ANDROID_HOST.md](ANDROID_HOST.md) §5（Android 17 本地网络权限、同网段另一设备、手机浏览器 SAF、长时间后台/厂商保活） |

**与旧结论的差异**：此前 [方案调研.md](方案调研.md) 第 4 节倾向“原生 Kotlin 重写 HTTP 服务”。本次复核发现 Chaquopy 17.2 已支持 AGP 9.5 与 Python 3.14，而 `server.py` 只依赖标准库、没有第三方包，因此“复用 Python 核心”重新成为风险更低的路线。该判断仍需 Phase 0 实测确认；若 APK 体积、启动或稳定性不达标，再退回 Kotlin/Ktor 重写，且必须保持同一 HTTP 协议与缓存账务规则。

## 1. 工作区现状（本次重新核对）

| 项 | 现状 |
| --- | --- |
| 项目 | LanDrop 2.0.0，Windows 主机版已交付；Android 主机首版已于 2026-12-15 实现（见 ANDROID_HOST.md） |
| 服务端 | 根目录 `server.py`，约 1757 行；只用 Python 标准库 |
| 网页 | `web/index.html`、`web/admin.html` 与 `web/assets/*`；分享页和后台均已完成 |
| 测试 | `tests/test_server.py` 11 个用例；`tests/e2e_ui.py` 真实 Chrome 流程 |
| Android 代码 | **无**（没有 `android/`、Gradle 文件、AndroidManifest） |
| 本机 Java/Android 工具 | 准备阶段**未安装**：`java`、`adb` 不在 PATH，`%LOCALAPPDATA%\Android\Sdk` 等常见目录不存在（后续已安装到 `.tools`） |
| `.tools/` | 空 |
| Python | 工作区 `.venv` 为 **Python 3.14.8**，与 Chaquopy 17.2 的 Python 3.14.8 运行时一致 |
| 磁盘 | C: 约 29.8 GB 可用；D: 约 1.4 TB 可用；工作区在 D: |
| 路径风险 | 工作区真实路径为 `D:\Tool\局域网文件传输`，含中文；Android 的 AAPT2/部分构建工具在 Windows 上对非 ASCII 路径兼容性差，必须处理 |

### 1.1 `server.py` 在 Android 上的可移植性

**可以直接复用的部分**

- 导入的 `http.server`、`socket`、`threading`、`queue`、`zipfile`、`secrets`、`hmac`、`json`、`pathlib` 等都在 Python 标准库内，Chaquopy 支持；本项目没有 pip 依赖，因此“Python 3.14 的 Android wheel 少”不构成问题。
- 上传是原始二进制请求体（不是 multipart），下载是流式响应，ZIP 由 `zipfile` 生成，均不依赖桌面系统 API。
- 分享、可见性、缓存预留、下载次数、SSE、管理后台的规则都在 `server.py` 内；复用它可以避免与 Windows 版产生语义漂移。
- `web/` 是纯静态资源，Chaquopy 会自动把 Python 源码旁的 data files 在运行时解出，可以用相对 `__file__` 的路径读取（见 Chaquopy 文档）。

**必须适配的部分（不改协议/账务规则）**

1. **启动入口**：不再使用命令行 `main()`（它会阻塞并调用 `webbrowser.open`）。新增一个 Android 专用 Python 包装模块，负责创建 `App` 与 `AppServer`、暴露端口/管理密钥/LAN 地址、在后台线程运行 `serve_forever()`、响应停止请求。
2. **主机身份**：构造 `Config(host_platform="android", host_kind="phone")`，使网页默认名称、打包默认压缩策略等与 Android 主机一致。
3. **LAN 地址来源**：Android 上 `socket.gethostname()` / UDP 路由探测在热点模式可能找不到 AP 接口；改由 Kotlin 枚举 `NetworkInterface` 后传给 Python（或由 `lan_urls` 读取外部提供者），并保留多个地址。
4. **管理密钥**：`app.admin_key` 由 Python 生成；包装层把密钥交给原生界面用于“打开管理后台/复制密钥”，不得写进通知。
5. **停止/退出联动**：管理后台的 `/api/admin/shutdown` 会调用 `AppServer.request_shutdown()`；包装层在 `serve_forever()` 返回后通知前台服务停止。原生“停止服务”按钮也需要反向触发 Python 的 `begin_shutdown()`/`shutdown()`，并等待清理完成。
6. **进程退出语义**：Android 上无法可靠地“退出进程”；语义改为“停止服务器、清理缓存、停止前台服务、结束页面”，系统可以保留缓存进程。
7. **初始缓存上限**：Windows 默认 20 GB；Android 需结合可用空间选默认值（建议首版默认 `min(10GB, 可用空间的一部分)`，并在管理后台可调；最终值待确认）。缓存目录使用 `filesDir`，不能用系统可能随时回收的 `cacheDir`。
8. **数据清理**：`App` 启动时会清空 `data/cache`；Android 服务每次进程重启都走这一逻辑。`settings.json` 保留。
9. **日志**：Python 的 stdout/stderr 在 Chaquopy 下进入 logcat；调试用 `adb logcat -s python.stdout python.stderr`。

**不需要改的**：HTTP API、SSE 事件、ZIP 规则、配额/预留公式、管理后台“无下载链接”约束、`all`/`selected` 可见性规则。

## 2. 推荐架构

```text
┌──────────────────────────── Android 手机 ────────────────────────────┐
│ MainActivity（Java/framework Views 控制面板）                         │
│  · 权限引导 · 启动/停止 · 地址/二维码 · 打开分享页/管理后台           │
│  · 打开 Wi-Fi/热点设置 · 电池优化引导                                 │
│            │ bind / start / stop                                    │
│            ▼                                                         │
│ HostService（前台服务，foregroundServiceType="specialUse"）          │
│  · 通知：运行中 + 地址 + 停止动作                                     │
│  · Python 包装层（Chaquopy）                                          │
│      server.py / web/  （同一份源码，构建时同步进 APK）                │
│      App/AppServer → 监听 0.0.0.0:8787                              │
│  · 仅在服务运行期间持有 PARTIAL_WAKE_LOCK / WifiLock（待验证）          │
│            │                                                         │
│            ├── 系统浏览器（推荐 Chrome/Edge）                         │
│            │     http://127.0.0.1:8787/                             │
│            │     http://127.0.0.1:8787/admin#key=...                │
│            │     文件/文件夹选择、下载、JS 对话框由浏览器原生处理        │
│            │                                                         │
│            └── 局域网其他设备的浏览器 ──HTTP──► 手机 IP:8787            │
└─────────────────────────────────────────────────────────────────────┘
```

### 2.1 为什么 v1 用系统浏览器，而不是内嵌 WebView

| 维度 | 系统浏览器（推荐） | 内嵌 WebView |
| --- | --- | --- |
| 文件/文件夹选择 | 浏览器直接接 Android 文件选择器；新版 Chrome 已支持目录 | 必须实现 `WebChromeClient.onShowFileChooser`，目录还需处理 `MODE_OPEN_FOLDER`，旧 WebView 行为不一致 |
| 下载（主机设备“收到的”） | 浏览器下载管理器直接处理 | 必须实现 `DownloadListener`/下载落盘/通知/重名处理 |
| JS 对话框、弹窗、复制、PDF/文件打开 | 浏览器原生支持 | 需要逐个补齐 WebChromeClient 回调 |
| 明文 HTTP/本地页面 | 浏览器自己允许访问 localhost | 需要在 App 的网络策略里为 localhost 开 cleartext（Android 17 才有默认 localhost 配置） |
| WebView 版本 | 用户可更新 Chrome | 依赖系统 WebView 更新，国内 ROM 差异大 |
| 集成度 | 需要跳一次浏览器 | 完全在 App 内，体验更连贯 |
| 代码量/风险 | 低 | 明显更高 |

结论：v1 把 Android App 定位为**主机控制台**；分享/接收/管理页面继续由现有网页承担，手机用系统浏览器打开本机地址。这与 Windows 主机“浏览器访问”的产品模型一致，也保留了网页已有的下载、文件选择、SSE、对话框行为。

**浏览器要求**：建议在手机上安装/使用较新的 Chrome 或 Edge。目录选择依赖浏览器的 `webkitdirectory` 支持；不支持时网页会自动隐藏“选择文件夹”（现有逻辑），仍可选择文件。若产品要求“不跳浏览器 + 在旧浏览器上也要能选文件夹”，再考虑内嵌 WebView 或原生 SAF 桥（见 §3.6）。

### 2.2 用户操作路径

1. 打开 APK → 原生控制面板。
2. 首次运行/Android 17：请求“本地网络”权限、通知权限；可引导关闭电池优化，必要时打开 Wi-Fi/热点设置。
3. 点“启动服务” → 前台服务启动，Python 服务就绪，主界面显示局域网地址、二维码、分享页/管理后台按钮。
4. 点“打开分享页” → 系统浏览器打开 `http://127.0.0.1:8787/`；手机可在浏览器里选择文件/文件夹创建分享；其他设备用二维码或地址访问。
5. 其他设备的浏览器保持完全不变；手机也可以从其他设备接收文件（浏览器“收到的”）。
6. 管理后台可以在手机浏览器打开；在其他电脑/设备的浏览器里打开则需要从原生界面复制管理密钥/完整地址。
7. 点“停止服务”或管理后台“关闭服务器并退出” → 服务器结束、清理缓存、前台服务停止、通知消失。

### 2.3 不做的事情（v1）

- 不内嵌 WebView（保留为备选）；不做原生文件选择/原生上传。
- 不重写 HTTP 服务（保留 Kotlin/Ktor 作为 Chaquopy 不达标时的退路）。
- 不做 Wi-Fi Direct、mDNS 发现、HTTPS/TLS、云端/公网转发。
- 不做服务重启后的分享恢复；进程被杀后旧分享按既有规则失效，下次启动清缓存。
- 不自动开机启动；只在用户点“启动服务”后运行。

## 3. 关键技术决策

### 3.1 Chaquopy 复用 Python，还是原生 Kotlin 重写服务

| 方案 | 优点 | 代价/风险 |
| --- | --- | --- |
| **Chaquopy 17.2 + Python 3.14.8 复用 `server.py`（推荐）** | 协议/账务/测试完全复用；APK 只加壳；现有 11 个单测继续有效；无需重写 1700+ 行 | APK 体积增大（每个 ABI 增加数 MB + Python 运行时）；Python 启动/内存；Chaquopy 与 AGP 版本耦合；64 位限制；仍要验证 FGS 下的稳定性 |
| Kotlin/Ktor（或自写 socket）重写 HTTP 服务 | APK 更小、启动更快，可能更省电 | 需要重写路由、SSE、上传下载、缓存账务、ZIP64、配额、管理 API；必须建立两套实现的协议一致性测试，容易语义漂移；工作量大 |

**建议**：先用 Chaquopy 做 Phase 0 验证；通过后作为 v1 正式路线。若出现以下任一情况再评估 Kotlin 重写：release APK 体积不可接受、冷启动明显过长、Python 线程/FGS 在目标机型上不稳定、或 Chaquopy 无法适配下一版 AGP。重写时复用同一 HTTP 协议/测试，而不是另起一套。

依据（2026-12 核对）：

- Chaquopy 17.2 支持的 AGP 为 7.3–9.5，支持 Python 3.10–3.15，最低 Android API 24；本机 `.venv` 的 Python 3.14.8 与 Chaquopy 17.2 运行时版本一致。
- Chaquopy 自 17.0 起自身支持 16 KB 页；Python 3.12+ 只支持 64 位（`arm64-v8a`、`x86_64`），因此本项目不能覆盖 32 位老设备。
- Chaquopy 是 MIT 许可；没有付费授权限制。
- 其 Gradle 文档明确：顶层的非包 data files 会在启动时解出到文件系统，可按 `__file__` 相对路径读取；Python 代码默认预编译成 `.pyc`；`buildPython` 必须与 App 的 Python 次版本一致。

### 3.2 前台服务类型

主机必须在锁屏/切后台时继续接受局域网连接。Android 14（API 34）起前台服务必须声明类型；`dataSync` 在 Android 15+ 有“24 小时内累计 6 小时”的时限，不适合长期运行的本地文件服务器。因此选 **`specialUse`**：

- Manifest：`<uses-permission android:name="android.permission.FOREGROUND_SERVICE"/>`、`FOREGROUND_SERVICE_SPECIAL_USE`；服务声明 `foregroundServiceType="specialUse"`，并填 `android.app.PROPERTY_SPECIAL_USE_FGS_SUBTYPE` 说明“用户启动的局域网文件共享服务”。
- 运行时用 `ServiceCompat.startForeground(..., FOREGROUND_SERVICE_TYPE_SPECIAL_USE)`（API 34+）；旧系统传 0。
- 通知：常驻、低重要性（`IMPORTANCE_LOW`），标题显示“局域快传运行中”，内容含地址，带“停止”动作；点击通知回控制面板。
- Android 13+ 需要 `POST_NOTIFICATIONS` 运行时权限；**不授予也允许启动 FGS**，但通知不会显示在通知栏（任务管理器仍可见），体验/合规都要求引导授予。
- 只在用户从 Activity 点击启动时 `startForegroundService`；不要从后台/开机广播自动启动。Android 12+ 后台启动 FGS 有限制。
- 返回 `START_NOT_STICKY`：进程被系统杀掉后不悄悄重启一个丢失了全部分享状态的服务器；下次由用户手动启动，`App` 会清缓存。
- 若以后上 Google Play，需要在 Play Console 声明 `specialUse` 的前台服务理由；侧载/国内应用商店不受同一审核流程，但系统清单仍必须正确。

### 3.3 目标 SDK 与最低版本

- `compileSdk = 37`，`targetSdk = 37`：Android 17（API 37）于 2026-06-16 发布；Android 17 起，target 37 的应用必须在运行时获得 `ACCESS_LOCAL_NETWORK` 才能访问局域网（接受入站 TCP 连接也在范围内）。
- **`minSdk` 建议 29（Android 10）**：`server.py` 所需能力都有；SAF/分区存储、现代浏览器、前台服务类型（新系统）都能覆盖。若必须覆盖 Android 8/9，可降到 26，但需要额外测试旧 Chrome/WebView 的目录选择、厂商后台策略、通知行为；Chaquopy 本身最低 24。
- Python 3.14/Chaquopy 只提供 64 位，32 位设备无法安装；这是选 Python 路线的硬限制，要在发布说明中写清。
- `versionCode`/`versionName` 与 `applicationId` 在正式建工程时固定；`versionCode` 必须单调递增，签名密钥必须保留，否则无法覆盖安装升级。

### 3.4 权限清单与用途

| 权限 | 用途/备注 |
| --- | --- |
| `INTERNET` | 监听/接受局域网 HTTP（普通权限） |
| `ACCESS_NETWORK_STATE`、`ACCESS_WIFI_STATE` | 枚举网络、显示地址；WifiLock 相关 |
| `CHANGE_WIFI_STATE` | 创建 WifiLock 的常见配套权限；仅普通权限 |
| `WAKE_LOCK` | `PARTIAL_WAKE_LOCK` 和 WifiLock 所需（WifiLock 文档要求） |
| `FOREGROUND_SERVICE`、`FOREGROUND_SERVICE_SPECIAL_USE` | 前台服务 specialUse |
| `POST_NOTIFICATIONS`（Android 13+，运行时） | 显示运行通知；拒绝时 FGS 仍能启动但没有通知 |
| `ACCESS_LOCAL_NETWORK`（Android 17+，运行时） | 局域网访问/接受入站连接；target 37 必须声明并申请 |
| `REQUEST_IGNORE_BATTERY_OPTIMIZATIONS`（可选） | 引导用户加入电池优化白名单；不强制、不默认静默申请 |
| `NEARBY_WIFI_DEVICES`（可选，后续） | 仅当实现 `LocalOnlyHotspot` 等 Wi-Fi API 时；target 33+ 需要，普通文件服务不需要 |

**不要申请**：`MANAGE_EXTERNAL_STORAGE`、`READ_EXTERNAL_STORAGE`/`WRITE_EXTERNAL_STORAGE`、`ACCESS_FINE_LOCATION`（除非将来做 LocalOnlyHotspot 且系统要求）。本方案的文件选择由系统浏览器经 SAF 完成，App 自身不需要读手机存储。

### 3.5 本地网络权限（Android 17）

- target 37：在清单显式声明 `ACCESS_LOCAL_NETWORK`，首次启动服务前通过 `ActivityResultContracts.RequestPermission` 申请；它属于现有 `NEARBY_DEVICES` 权限组，用户如果已授予该组其他权限，可能不会再次弹窗，但仍要检查 `checkSelfPermission`。
- 手机浏览器访问 `http://127.0.0.1` 走 loopback，不属于被该权限拦截的局域网流量；申请权限是为了让**其他设备**能连到手机上的服务。服务运行期间回到前台也应重新检查权限，若被用户撤销则停止服务或提示重新授权。
- 被拒绝时：**不要启动服务器**，在控制面板说明“需要本地网络权限才能让其他设备访问”，提供“重新授权”和“打开应用设置”。Android 17 明确“默认阻止”，用户拒绝后接受入站连接会被拦截；错误不一定表现为绑定失败，可能是连接超时/拒绝，必须做用户可见的引导。
- 只在 `Build.VERSION.SDK_INT >= 37` 请求该权限；Android 17 之前的系统不需要它，target 37 的清单在旧系统上会忽略未知权限。此前文档中的 Android 16 临时 opt-in 方案已被官方标记为废弃。
- target 37 的包在 Android 16 及更旧系统上不会执行这套权限模型，但这是跨版本组合，仍应在设备矩阵里确认一次“不请求权限也能正常监听/下载”。
- 若将来加 `LocalOnlyHotspot`，target 33+ 另需 `NEARBY_WIFI_DEVICES`；它与 `ACCESS_LOCAL_NETWORK` 不是同一个权限，需单独走权限流程。
- 本方案不依赖 `NSD`/mDNS，不做 `.local` 域名解析，减少权限触发面。

### 3.6 如果以后要内嵌 WebView（备选，不是 v1）

如果产品决定“不跳浏览器”或必须覆盖旧 WebView 的目录选择，再考虑：

- `WebChromeClient.onShowFileChooser` 同时处理文件与 `FileChooserParams.MODE_OPEN_FOLDER`（当前 SDK 的 WebView 接口公开了该模式；Android 17 上是否默认启用、旧系统/旧 WebView 的行为都需实测）。文件夹用 `ACTION_OPEN_DOCUMENT_TREE`，取消时必须回调 `[]/null` 以免输入框卡死。
- 下载必须自己处理（`DownloadListener`、落盘到 Downloads、通知、重名）；JS 对话框用 `WebChromeClient` 回调实现。
- WebView 加载 `http://127.0.0.1`：Android 17 对 localhost 有隐式 cleartext 配置；旧系统/WebView 需要网络策略只放行 localhost，不能图省事全局放开明文。
- 只加载本机地址，限制导航；不要打开 `file://` 或任意外部 URL；`allowFileAccess` 保持关闭。
- 内嵌 WebView 方案要额外实现原生下载和 SAF 桥，工作量明显高于“系统浏览器”方案。

## 4. Android 平台约束清单

### 4.1 后台与锁屏

- FGS + 常驻通知是基础；但 Doze/App Standby 仍可能限制 CPU/网络，不能只靠 FGS 就承诺“锁屏必达”。
- 建议服务运行期间持有 `PowerManager.PARTIAL_WAKE_LOCK` 和 `WifiManager.WifiLock`（WifiLock 需要 `WAKE_LOCK`；`WIFI_MODE_FULL_HIGH_PERF` 在 API 34 已废弃并会被替换为低延迟模式）。这能显著提高锁屏可用性，但会耗电；是否“始终持有”还是“有活跃分享/传输时才持有”需要在真机测量后决定。
- 引导用户把 App 加入电池优化白名单；小米/华为/OPPO/vivo 等还有自启动/后台运行/省电策略，需要逐机测试。不要假设 AOSP 行为等于厂商 ROM 行为。
- 仅在服务运行期间持锁，停止服务时释放；异常退出也要在 `onDestroy` 兜底。
- Wi-Fi 没有互联网时，部分手机会自动切回移动数据/断开 Wi-Fi；Wi-Fi 休眠/智能切换会直接导致局域网地址失效。真机测试必须覆盖；必要时提示用户关闭“智能切换网络”，或改用手机热点。

### 4.2 地址、Wi-Fi 与热点

- 首版由用户手动打开系统热点/连接同一 Wi-Fi；App 显示当前可用的 IPv4 地址（可多个）。系统不允许普通 App 随意打开/关闭常规热点。
- 后续可评估 `ConnectivityManager.startLocalOnlyHotspot`：这是本地专用热点（无互联网），target 33+ 需要 `NEARBY_WIFI_DEVICES`，还可以把 Wi-Fi 凭证放进二维码；但它会占用 Wi-Fi、体验和权限复杂，v1 不做。
- `0.0.0.0` 监听 + 端口 8787（占用时自动递增）；所有网卡都能接受连接，热点接口也可用。IPv6-only 网络不在当前范围内（现有 Windows 版也以 IPv4 为主）。
- 显示地址时过滤 loopback/link-local；允许“其他可用地址”切换；VPN/多网卡场景注明可能不在同一网段。
- Android 没有 Windows 防火墙弹窗；但厂商“联网控制”、访客 Wi-Fi 的 AP 隔离、路由器客户端隔离仍会导致访问失败，排查文档需覆盖。

### 4.3 文件选择与存储

- 本方案不在 App 内读文件；手机浏览器通过系统文件选择器（SAF/content URI）读取。浏览器自己会拿临时读权限，上传到本机 Python 服务。
- 若使用 WebView/原生 SAF 桥，选择文件夹用 `ACTION_OPEN_DOCUMENT_TREE`，枚举文件用 `DocumentsContract`；Android 11+ 不允许选择 `Android/data`、`Android/obb` 等受限目录，这是系统限制，不是 App bug。
- 浏览器支持文件夹时，网页会拿到相对路径并保留目录结构；不支持时现有页面会隐藏“选择文件夹”。请在发布说明中写清“手机主机若要在手机浏览器分享文件夹，请使用较新的 Chrome/Edge”。
- 取消选择、选择 0 个文件、同名文件、超过 1000/5000 个条目、单文件 >5GB、ZIP >4GB（ZIP64）都要测。浏览器端队列 1000 个、服务端清单 5000 个的限制沿用现有实现。

### 4.4 数据、备份与缓存

- 数据放在 `filesDir/data`（不是 `cacheDir`，避免系统在存储紧张时清掉正在用的分享缓存）。
- `android:allowBackup="false"`，并按需配置 `dataExtractionRules`；临时分享文件不应被系统自动备份到云端/换机迁移。设置 `settings.json` 是否需要备份也可单独决定，但缓存绝不应备份。
- `App` 启动清空 cache；正常停止/管理后台关闭清空 cache；异常进程死亡后的遗留由下次启动清理。
- 初始缓存上限不要直接沿用 Windows 的 20 GB；建议首版取 `min(10GB, 可用空间的一部分)`，并可在管理后台调。待确认具体值。
- 浏览器下载到手机自己的 Downloads/文件管理器，由浏览器负责；Python 服务的缓存不包含接收方下载后的文件。

### 4.5 安全与隐私

- 和 Windows 版一样：局域网 **HTTP 明文**、无账号、只适合可信网络；不要把端口映射到公网。Android 不会自动让手机暴露到互联网，但用户仍可能误用。
- 管理密钥每次服务启动随机生成；原生界面显示/复制，通知不显示。管理 API 不返回下载链接的既有约束必须保持。
- App 自己只加载本机；如果未来内嵌 WebView，限制到 localhost，禁用文件访问/外部导航，并只对 localhost 放行 cleartext。
- 不申请存储/位置等无关权限；`.venv`/构建工具链不进入 APK。
- 关闭自动备份，避免把缓存文件、管理密钥（若误持久化）同步到云端。

### 4.6 Android 17 的大屏/方向变化

Android 17 target 37 会忽略大屏设备的传统方向/调整大小限制。最终控制面板使用可滚动 Views + window insets 自适应布局（网页本身是响应式的）；不要把界面锁死为竖屏；平板/折叠屏上要能正常显示。真机验证横竖屏、分屏、旋转后服务状态和地址不丢。

## 5. Python 包装层设计（实现阶段才写）

建议新增 `android_host.py`（仅 Android 构建包含），**不改 `server.py` 的协议与账务逻辑**：

```text
init(data_dir, web_dir, port, lan_ips, initial_max_total_bytes)
    -> {version, port, adminKey, urls, ...}     # 构造 App/AppServer，绑定端口，返回信息
serve()                                           # 阻塞：httpd.serve_forever()
stop()                                            # 触发 begin_shutdown/shutdown，等待清理
shutting_down() / admin_key / urls ...            # 供原生/轮询使用
```

要点：

- 使用 `server.Config`、`server.App`、`server.bind_server`，而不是 `server.main()`；`main()` 的自动打开浏览器、Ctrl+C、进程退出语义不适用于 Android。
- 设置 `host_platform="android"`、`host_kind="phone"`；`web_dir` 指向 Chaquopy 解出的 `web/`；`data_dir` 指向 `filesDir/data`。
- LAN 地址由 Kotlin 传入；必要时给 `server.Config`/`App.lan_urls` 增加一个“外部地址提供者”小钩子，避免在 Android 上依赖 DNS/UDP 探测。
- 管理后台触发关闭时，`serve_forever()` 返回；包装层完成 `app.stop()`/`server_close()` 后通知原生服务停止。原生停止时反向调用 `begin_shutdown()`，若已关闭则忽略 409。
- 初始缓存上限/可用磁盘检查沿用现有逻辑；Android 只改变初始值来源。`server.py` 的启动清 cache、预留守恒、延迟清理 `retired_shares` 等不变。
- Chaquopy 的 `buildPython` 指向 `.venv\Scripts\python.exe`（3.14.8）；`pip` 块为空。`server.py` 与 `web/` 通过 Gradle 同步任务进入 Python 源集，**不要手工复制后分别维护**。
- Python 代码和数据的打包方式会影响 `__file__`/`asset_root()` 路径；Phase 0 必须验证源码树、release APK、升级后三种情况下的路径。
- 日志输出到 logcat；`LANDROP_DEBUG` 可开启请求日志。

## 6. 工具链与构建准备（本轮未安装，下一步执行）

### 6.1 版本基线

| 组件 | 版本/选择 | 依据 |
| --- | --- | --- |
| 编译/目标 API | 37（Android 17） | Android 17 稳定版 2026-06 发布；AGP 9.5 最高支持 API 37 |
| 最低 API | 29（建议） | 见 §3.3 |
| Android Gradle Plugin | 9.5.x（当前 2026-10 发布） | AGP 9.5 要求 JDK 17；最低 Gradle 9.6.0 |
| Gradle | 9.6.0（wrapper） | AGP 9.5 的官方最低版本 |
| JDK | 17（Temurin/OpenJDK 17 LTS） | AGP 9.5 最低/默认 JDK 17；不需要 Android Studio |
| Kotlin | AGP 9.5 内置 Kotlin（KGP），不单独应用 `org.jetbrains.kotlin.android` | AGP 9.0+ 内置 Kotlin；单独应用旧插件会冲突/不再需要 |
| 语言/UI | **最终实现为 Java + framework Views，未使用 Compose/AndroidX** | 为控制 APK 体积、减少 SDK 依赖；AGP 9.5 仍自动带入 kotlin-stdlib 2.2.10 |
| Chaquopy | 17.2.0 | 支持 AGP 9.5；Python 3.10–3.15；最低 API 24；MIT |
| Python | 3.14（Chaquopy 运行时 3.14.8），`buildPython` 用工作区 `.venv` | 与 `.venv` 完全一致；项目无 pip 依赖 |
| Android SDK 包 | `platform-tools`、`platforms;android-37`、`build-tools;37.x.x` | Android 17 SDK 安装文档 |
| ABI | release `arm64-v8a`；模拟器调试 `x86_64` | Chaquopy/Python 3.14 不支持 32 位 |

> 版本号以实际可用仓库为准；上面是“调研时官方/上游最新基线”，建工程时锁定到具体小版本，不要使用浮动版本。

### 6.2 工作区内目录规划

```text
D:\Tool\局域网文件传输\
├─ android\                    # 新建 Android Gradle 工程（本轮尚未创建）
│  ├─ settings.gradle.kts
│  ├─ build.gradle.kts
│  ├─ gradle\wrapper\...
│  └─ app\
│     ├─ build.gradle.kts
│     └─ src\main\...
├─ .tools\
│  ├─ jdk-17\                  # 工作区 JDK
│  ├─ android-sdk\             # cmdline-tools / platform-tools / platforms / build-tools
│  └─ android-keystore\        # release keystore（不提交）
├─ .cache\
│  ├─ gradle\                  # GRADLE_USER_HOME
│  ├─ android-user-home\       # ANDROID_USER_HOME（debug keystore 等）
│  ├─ android-gradle\...       # 构建缓存/下载
│  └─ tmp\                     # TEMP/TMP
└─ docs\ANDROID_HOST_PREP.md   # 本文件
```

**不要安装 Android Studio**：当前机器没有 Java/Android SDK，Android Studio 会带来大型 IDE、独立 SDK/JDK 和用户目录缓存。仅用 SDK command-line tools + Gradle wrapper 更符合“所有工具在工作区”的约束；如以后需要 IDE，再单独评估。

### 6.3 中文路径问题（必须先验证）

工作区路径含中文 `局域网文件传输`。Windows 上 AAPT2/Android 构建工具链对非 ASCII 路径有已知兼容性问题，Chaquopy 的 `buildPython`/pip 也可能受影响。建议：

1. 在构建时通过 `subst X: "D:\Tool\局域网文件传输"` 建立工作区的 ASCII 盘符视图，从 `X:\android` 执行 Gradle，`JAVA_HOME`/`ANDROID_HOME`/`buildPython`/SDK 路径都使用 `X:\...`；文件仍然真实存在于工作区，不复制到工作区外。关闭构建会话时可 `subst X: /D`，但不能在构建期间删除映射。
2. 该映射已确认可在本机建立（`subst` 无需管理员权限，Python 通过 `X:\` 能读到文件）；**Android 构建链是否全程兼容仍需 Phase 0 实测**。
3. 若映射仍不能解决：不要擅自把工程/SDK 移到工作区外；应先向用户说明冲突并确认替代路径方案。

### 6.4 环境变量（在构建脚本/会话内设置，不改系统环境）

```powershell
subst X: "D:\Tool\局域网文件传输"
$env:JAVA_HOME       = "X:\.tools\jdk-17"
$env:ANDROID_HOME    = "X:\.tools\android-sdk"
$env:ANDROID_SDK_ROOT= "X:\.tools\android-sdk"
$env:GRADLE_USER_HOME= "X:\.cache\gradle"
$env:ANDROID_USER_HOME="X:\.cache\android-user-home"
$env:TEMP = "X:\.cache\tmp"; $env:TMP = "X:\.cache\tmp"
$env:PIP_CACHE_DIR   = "X:\.cache\pip"
# Chaquopy buildPython（3.14.8）
# 在 app/build.gradle.kts 的 chaquopy.defaultConfig 中指向 X:\.venv\Scripts\python.exe
```

- `.tools\android-sdk\cmdline-tools\latest` 用官方 command-line tools 解压；用工作区 JDK 运行 `sdkmanager.bat --licenses`，接受许可后安装上述包。
- `GRADLE_USER_HOME` 决定 Gradle 下载/缓存位置；`ANDROID_USER_HOME` 决定 debug keystore、AVD 等位置；不要依赖 `~/.gradle` 或 `~/.android`。
- `local.properties` 的 `sdk.dir` 可用 `X:\.tools\android-sdk`；更推荐由环境变量提供，避免把机器路径提交进仓库。
- Gradle wrapper 的分发包也落在 `GRADLE_USER_HOME`；`build.ps1` 未来应检查这些路径是否都在工作区内再执行。

### 6.5 签名、版本与发布

- debug 用 AGP 自动生成的位置（位于 `ANDROID_USER_HOME`）。
- release 用工作区内 keystore（如 `.tools\android-keystore\landrop-release.jks`）；密码放在工作区内未提交文件或交互输入，不要写进 `build.gradle`。keystore 丢失后无法覆盖安装。
- 固定 `applicationId`（待定，建议类似 `com.landrop.host`）、应用名、图标、`versionName`/`versionCode`；每次发布递增 `versionCode`。
- APK 按 ABI 拆分或只出 `arm64-v8a`；不会把 `x86_64` 模拟器库塞进最终手机包。
- 发布检查：`apksigner verify --verbose`、`aapt2 dump badging`、检查权限列表、16 KB 页对齐（`zipalign -c -P 16` 或等价检查）、安装/覆盖安装/卸载。
- Chaquopy 的 minify/混淆需要谨慎（Python 运行时/proxy 类）；v1 建议先关闭 minify，等功能稳定再评估，避免把运行时类裁掉。
- 最终实现新增的第三方许可（Chaquopy MIT、Python PSF、Kotlin stdlib/ZXing Apache-2.0 等）已补入 `THIRD_PARTY_NOTICES.md`。

## 7. 测试与验收

### 7.1 测试层次

1. **现有 Python 单测**：`.\.venv\Scripts\python.exe -m unittest discover -s tests -v` 必须保持 11 个全过；这验证复用的服务端逻辑没有随 Android 包装层退化。
2. **HTTP 黑盒一致性**：建议把现有 `test_server.py` 的核心用例改造成“针对给定 base URL”的测试（不直接 import `App`），用 `adb forward tcp:8787 tcp:8787` 在 PC 上访问手机服务。这样同一套测试可测源码 Windows、exe 和 Android。**注意：adb forward 只验证 loopback，不能验证 `ACCESS_LOCAL_NETWORK` 的局域网权限。**
3. **Playwright/真实浏览器 E2E**：类似现有 `e2e_ui.py`，把 base URL 指向 adb forward；验证分享页/管理页在 Android 服务上的 HTTP/SSE 行为。手机浏览器中的文件选择、下载需人工或设备端自动化补测。
4. **Android 专项**：权限、前台服务、锁屏、热点、厂商保活、APK 安装/升级。
5. **人工/真机**：不要只依赖模拟器，尤其本地网络权限、厂商杀后台和热点。

### 7.2 设备矩阵

| 维度 | 建议覆盖 |
| --- | --- |
| Android 版本 | 17（必测，权限）、16、14/13、10（最低）；至少一台真机 |
| 设备类型 | 手机为主；平板/折叠屏验证 Android 17 大屏自适应 |
| 浏览器 | 最新 Chrome/Edge（含文件夹）；系统自带浏览器（至少验证文件分享/下载） |
| 网络 | 同一 Wi-Fi；手机开热点；Wi-Fi 无互联网；AP 隔离网络（应失败并给出排查） |
| 场景 | 锁屏 30 分钟、切后台、App 划掉、系统杀进程、重启、升级覆盖安装、卸载 |
| 文件 | 中文/空格/长文件名；空文件；1000 文件/5000 清单；>4GB ZIP64；并发下载；取消提交 |
| 权限 | Android 17 首次允许/拒绝/拒绝后进设置；Android 13+ 通知允许/拒绝；电池优化 |

### 7.3 v1 验收标准（建议）

- Android 17 真机：管理权限提示清晰；拒绝后无法启动并有引导；允许后其他 LAN 设备能打开分享页。
- 服务启动后通知出现；锁屏/后台期间（按 §4.1 保活策略）另一设备能完成一次上传和一次下载。
- 手机浏览器可创建文件/文件夹分享；其他设备下载内容完整；现有 11 个协议用例通过（以黑盒形式对 Android 服务）。
- 管理后台仅展示元数据；未登录不显示管理操作按钮；`/admin` 关闭服务器后服务停止、通知消失、缓存清空。
- 停止服务、划掉任务、进程被杀后重新启动，cache 为空；`settings.json` 仍保留（如适用）。
- 关闭系统备份；权限列表没有存储/位置等无关权限；release APK 签名可验证，16 KB 对齐检查通过。
- 记录基线：release APK 大小（arm64）、冷启动到服务就绪时间、1 GB 局域网传输耗时/CPU/电量；后续改动不得明显退化。

## 8. 实施阶段

> 2026-12-15 更新：Phase 0 与 Phase 1 已落地为首版（见 [ANDROID_HOST.md](ANDROID_HOST.md)）；Phase 2 的稳定性/真机矩阵仍待补。以下保留原计划，作为后续对照。

### Phase 0：风险验证（下一步，不到业务代码）

目的是证明“Chaquopy + Python 服务 + 前台服务 + 系统浏览器”在本机工具链和 Android 17 真机上可行。建议产出一个最小验证 APK 即可：

1. 在工作区安装 JDK 17、Android SDK 37、Gradle 9.6，用 `subst` ASCII 路径成功构建最小 Activity 工程并安装到真机/模拟器。
2. 加 Chaquopy 17.2：从 Python 调用现有 `server.py` 启动一个最小实例，`adb forward` 后访问 `/api/health` 与分享页；验证 `web/` 资源路径、管理密钥获取、停止/清理。
3. 加 `specialUse` 前台服务 + 通知；锁屏 10–30 分钟，另一设备访问；观察是否需要 wake lock/WifiLock/电池白名单。
4. Android 17 真机：`ACCESS_LOCAL_NETWORK` 允许/拒绝；验证拒绝后是否真的被阻断、给出什么错误。
5. 手机 Chrome 打开本机分享页：选文件、选文件夹、上传、下载；确认文件夹支持度和 WebView 无关。
6. 记录 APK 体积（arm64）、冷启动、Python 初始化时间、内存、1 GB 传输；检查 16 KB 对齐。

**Go/No-Go**：若上述全部通过（体积/启动在可接受范围），进入 Phase 1；若 Chaquopy 路线因体积/启动/稳定性失败，改用 Kotlin+Ktor 重写服务并重新设计 — 但仍复用协议测试。

### Phase 1：Android 主机 MVP

- 建立正式 `android/` 工程、签名/版本配置、Gradle 同步 `server.py`/`web/`。
- 完成 `android_host.py` 生命周期包装层、LAN 地址传入、管理密钥/停止联动、初始缓存上限。
- 轻量控制面板：权限引导、启动/停止、地址 + 二维码、打开分享页/管理后台、复制管理密钥、电池/热点引导、通知。
- 二维码可在原生界面用 ZXing core（Apache-2.0）生成，或第一版先复用网页分享页里的二维码；不要在通知里放管理密钥。
- 系统浏览器打开本机页面；确认主机在浏览器中分享/接收的完整流程。
- 加入基本测试与黑盒协议测试；更新 README/ARCHITECTURE/方案调研（标注 Android 已实现的范围）。

### Phase 2：稳定性与发布

- 锁屏/后台/厂商保活/热点/无互联网 Wi-Fi 的实机矩阵与修复。
- 安装/升级/卸载、进程被杀、缓存清理、大文件/ZIP64、并发。
- Release 签名、16 KB 对齐、权限审计、关闭备份、许可清单、体积/启动基线。
- 更新问题排查文档；确认 2027 开发者验证/分发方式。

### 可选 Phase 3：内嵌 WebView / 原生分享

仅当用户明确需要“不跳浏览器”，或必须覆盖旧浏览器文件夹选择时再做；按 §3.6 处理文件/文件夹选择、下载、对话框、cleartext。不要把这项混入 v1。

## 9. 风险、备选与待确认

### 9.1 主要风险

| 风险 | 影响 | 缓解 |
| --- | --- | --- |
| 中文工作区路径导致 AAPT2/Gradle/Chaquopy 失败 | 无法构建 | `subst` ASCII 盘符并做 Phase 0 实测；不行先与用户确认路径方案，不擅自移出工作区 |
| Chaquopy/AGP/Python 版本耦合 | 升级或构建失败 | 锁定 Chaquopy 17.2 + AGP 9.5.x + Python 3.14.8；每次升级先跑最小工程；保留 Kotlin 重写退路 |
| APK 体积/启动/内存高于预期 | 体验差 | Phase 0 实测；按 ABI 拆分、关闭无用资源；必要时改用 Kotlin 服务 |
| Python GIL 影响并发/ZIP 吞吐 | 多文件/大 ZIP 时变慢 | Phase 0 测并发与 1 GB 传输；文件 I/O 会释放 GIL，若仍成瓶颈则把热点移到 Kotlin 或重写服务 |
| Android 17 本地网络权限被拒/不再弹窗 | 服务无法被局域网访问 | 启动前检查/申请；拒绝时阻止启动并提供设置入口；真机覆盖拒绝/重新授权 |
| FGS 被厂商杀掉或锁屏断网 | 传输中断 | specialUse + 通知；wake/wifi lock；电池白名单/OEM 指引；真机矩阵；不承诺绝对保活 |
| 手机浏览器不支持目录选择 | 手机不能分享文件夹 | 发布说明要求新版 Chrome/Edge；v1 运行说明；必要时 Phase 3 WebView/SAF |
| 系统自动备份缓存文件 | 隐私/流量问题 | `allowBackup=false` + 备份规则；缓存放 `filesDir` 而不是 `cacheDir` |
| 2027 年 Android 开发者验证/侧载限制 | 朋友安装 APK 可能更麻烦 | 现在固定包名/签名；关注官方时间线；开发期 ADB 不受影响；需要时走注册/advanced flow |
| Wi-Fi 无互联网时自动切移动数据、AP 隔离 | 对手设备连不上 | 排查文档、提示关闭智能切网/使用热点；不要改系统设置 |
| HTTP 明文/管理密钥 | 可信局域网内风险 | 保持产品既有安全说明；不暴露公网；不把密钥放通知/日志 |
| 无法确认测试设备 | 权限/保活无法收尾 | 明确需要至少一台 Android 17 真机；模拟器只做基础验证 |
| 包名/签名丢失 | 无法覆盖安装 | 固定 applicationId；keystore 与密码在工作区保留并备份 |

### 9.2 已确认/实施决策（2026-12-15）

用户已确认并在首版落实：

1. **UI 形态**：主功能放系统浏览器，APK 尽量轻量；原生只做轻量控制面板（最终为 Java + framework Views，无 Compose/AndroidX）。
2. **设备范围**：保持 64 位（`arm64-v8a`），不兼容过早设备；首版 `minSdk 29`。
3. **应用标识**：`applicationId = "com.landrop.host"`，应用名“局域快传”，`versionName 2.0.0`、`versionCode 1`；release keystore 生成在 `.tools/android-keystore/`。
4. **缓存上限**：默认 10 GB。
5. **测试设备**：使用用户的 HONOR Android 13 真机；每步操作与清理见 [ANDROID_PHONE_TEST_LOG.md](ANDROID_PHONE_TEST_LOG.md)；测试阶段卸载清理后，已按用户要求重新安装最终 release APK 供其试用。

仍未确认/未完成：

1. **分发方式**：仅自用/朋友侧载，还是准备上应用商店？这会影响开发者验证、商店对前台服务的声明与后续维护。
2. **Android 17 真机/模拟器验证**：当前测试机为 Android 13，`ACCESS_LOCAL_NETWORK` 授权路径尚未真实执行。
3. **同网段另一设备验证、手机浏览器 SAF 选择、锁屏/热点/厂商保活**：见 [ANDROID_HOST.md](ANDROID_HOST.md) §5。

## 10. 参考来源

以下链接访问/核对时间为 2026-12-14。外部事实以官方文档为主；WebView 目录模式等细节已在文中标注需实测。

- Android 17 发布：<https://android-developers.googleblog.com/2026/06/Android-17.html>
- Android 17 SDK 设置（Build-Tools 37.x.x）：<https://developer.android.com/about/versions/17/setup-sdk>
- 本地网络权限（ACCESS_LOCAL_NETWORK、target 37、入站 TCP）：<https://developer.android.com/privacy-and-security/local-network-permission>
- 前台服务类型（specialUse）：<https://developer.android.com/develop/background-work/services/fg-service-types>
- 前台服务超时（dataSync 6 小时/24 小时）：<https://developer.android.com/develop/background-work/services/fgs/timeout>
- LocalOnlyHotspot 与 NEARBY_WIFI_DEVICES：<https://developer.android.com/develop/connectivity/wifi/localonlyhotspot>
- 网络安全配置 / localhost 明文（Android 17 隐式配置）：<https://developer.android.com/privacy-and-security/security-config>
- WebView 文件选择与 `MODE_OPEN_FOLDER`：<https://developer.android.com/reference/android/webkit/WebChromeClient.FileChooserParams>
- `WifiManager.WifiLock`（WAKE_LOCK 要求）：<https://developer.android.com/reference/android/net/wifi/WifiManager.WifiLock>
- Doze/App Standby：<https://developer.android.com/training/monitoring-device-state/doze-standby>
- 自动备份与 dataExtractionRules：<https://developer.android.com/identity/data/autobackup>
- AGP 9.5 发布说明（API 37、JDK 17）：<https://developer.android.com/build/releases/agp-9-5-0-release-notes>
- AGP 与 Gradle 版本要求（AGP 9.5 需 Gradle 9.6.0）：<https://developer.android.com/build/releases/about-agp>
- AGP 内置 Kotlin 迁移：<https://developer.android.com/build/migrate-to-built-in-kotlin>
- Kotlin 版本（2.5.0）：<https://kotlinlang.org/docs/releases.html>
- Chaquopy 版本矩阵（17.2 / AGP 7.3–9.5 / Python 3.10–3.15 / minSdk 24）：<https://chaquo.com/chaquopy/doc/current/versions.html>
- Chaquopy 变更记录（17.2 支持 AGP 9.5；17.1 的 Python 3.15；17.0 的 16 KB 页支持）：<https://chaquo.com/chaquopy/doc/current/changelog.html>
- Chaquopy Gradle 文档（buildPython、abiFilters、data files、bytecode）：<https://chaquo.com/chaquopy/doc/current/android.html>
- Chaquopy 许可（MIT）：<https://chaquo.com/chaquopy/license/>
- 16 KB 页兼容（Google Play 2025-11-01 起）：<https://android-developers.googleblog.com/2025/07/transition-to-16-kb-page-sizes-android-apps-games-android-studio.html>
- Android 开发者验证时间线（2027-01 全球七家商店；2027-03 扩展）：<https://developer.android.com/developer-verification/guides/distributor-resources>
- 开发者验证 FAQ（ADB 安装不受影响；未注册应用 advanced flow 24 小时）：<https://developer.android.com/developer-verification/guides/faq>
- Android 浏览器目录选择支持（第三方兼容表，2026-11）：<https://caniuse.com/input-file-directory>
- Windows 非 ASCII 构建路径问题（微软 .NET for Android 说明，可作为同类工具链风险参考）：<https://learn.microsoft.com/en-us/dotnet/android/messages/apt2265>
