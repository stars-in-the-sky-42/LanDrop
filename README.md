# 局域快传 · LanDrop 2
> 同一片 Wi-Fi，文件直达。主机跑一个 exe 或 APK，其他设备打开浏览器就能接收、下载和管理分享。

![桌面端分享页](docs/screenshots/desktop.png)

**当前版本：Windows 主机版（`LanDrop.exe`，Nuitka 编译）与 Android 主机 APK 首版（`LanDrop-Android-2.1.1.apk`，arm64-v8a，Android 10+）。** Android APK 通过内嵌 Python 服务复用同一套网页与协议；说明与已知限制见 [docs/ANDROID_HOST.md](docs/ANDROID_HOST.md)。

> **3.0 预告（规划中，尚未发布）**：下一个大版本 3.0 将围绕浏览器端压缩/加密与大文件传输做升级，并采用单次写盘保存。为支持单次写盘，3.0 对浏览器版本的要求会更高（建议较新的桌面 Chrome/Edge；Android 建议 Chrome 136 及以上）。浏览器版本较低的用户建议继续使用 2.x 稳定版；3.0 的具体功能、发布时间与兼容性以正式发布说明为准。

> **2.1.1 更新**：修正“可用缓存一半”限制的适用范围——现在只在**服务器负责 ZIP 压缩**时限制；逐文件分享、本机打包 ZIP、主机只打包不压缩不再受该额外限制，但仍按实际预留空间校验缓存是否足够。

## 下载

预编译版本见 **[GitHub Releases](https://github.com/stars-in-the-sky-42/LanDrop/releases)**：

- Windows 主机：`LanDrop.exe`（配合仓库中的 `启动快传.bat` 使用）；
- Android 主机：`LanDrop-Android-2.1.1.apk`（`arm64-v8a`，Android 10+）。

本地构建时，输出同样写入 `dist/`（`dist\LanDrop.exe`、`dist\LanDrop-Android-2.1.1.apk`），`LanDrop.exe` 会复制到仓库根目录。构建产物默认不提交进 Git。

## 它是什么

- **主机端**：运行 `LanDrop.exe`（或源码 `server.py`）的 Windows 电脑，或运行 Android APK 的 64 位手机。负责网页、在线设备、分享任务、缓存和打包。
- **分享方 / 接收方**：同一局域网里的任意手机、平板、电脑，用浏览器打开主机地址即可，**不需要安装任何东西**。
- **后台管理**：主机启动时自动打开管理页面；管理页面需要启动时生成的管理密钥。普通分享页面的“主机管理”入口只负责跳转，没有密钥进不去。
- **临时缓存**：上传的文件只保存在主机的缓存目录里（默认 `data/cache`）。分享一结束，对应缓存立即删除；关闭服务器也会清空全部缓存。客户端只在点击下载时把文件保存到自己的设备上。

> Android 主机 APK 在 Android 13 真机上完成基础验证（2.1.0 起可在手机本机浏览器点「选择文件夹」调起系统 SAF 文件夹选择器并递归导入）；Android 17 的本地网络权限、长时间锁屏/热点/厂商保活等仍未验证，见 [docs/ANDROID_HOST.md](docs/ANDROID_HOST.md)。调研与准备过程保留在 [docs/ANDROID_HOST_PREP.md](docs/ANDROID_HOST_PREP.md)。

## 功能与交互规则

### 1. 可见对象

- 设备卡片是一个大点击区 + 右侧方形勾选框，点卡片任意位置即可选中/取消。
- **“所有人可见”**：所有其他设备都能看到并下载，**包括之后才加入的设备**。
- **指定设备**：只对选中的在线设备可见；创建时未选中的设备，之后加入也看不到。
- 除自己外只有一台在线设备时，默认自动选中它；有多台时由分享方自行选择。
- 分享方可在“我分享的”里点“编辑”修改可见对象、下载次数和有效期。

### 2. 文件与打包

- 可上传单个文件、多个文件或整个文件夹（保留相对目录结构）。
- **在手机上选择文件夹（2.1.0）**：
  - 只有「Android 主机 App + 手机本机浏览器（127.0.0.1 或主机自己的局域网地址）」能直接选文件夹：点「选择文件夹」由 App 调起系统文件夹选择器（SAF，底部按钮是“使用这个文件夹”，部分系统显示“使用此文件夹”）。选中并允许访问后，App 会递归复制该文件夹下的全部文件（含子文件夹）到主机缓存，并按界面上当前的打包/压缩/有效期/下载次数设置直接创建分享；没有队列时用默认值（打包成 ZIP、不压缩、24 小时、不限次）。应用不声明存储权限，只读取你在系统选择器里授权的那个文件夹；导入完成后即释放该授权。
  - 其他情况（手机浏览器上传到电脑主机、别的 Android 设备访问手机主机等）：Android 浏览器拿不到所选文件所在的文件夹，点「选择文件夹」会弹出手机端说明——用「选择文件」进入目标文件夹后长按文件多选（不递归子文件夹），或先在系统“文件管理”里把文件夹压缩成 ZIP 再回来选这个 ZIP（先关掉“打包成 ZIP”开关）。
  - 电脑浏览器不受影响：继续用 `webkitdirectory` 整夹选择，或把文件夹拖进页面。
- **普通文件默认不打包**，可手动打开“打包成 ZIP”。
- **文件夹默认打包成 ZIP**，可手动关掉，改为保留目录结构、逐个文件下载。
- 接收方不能选择是否用 ZIP，全部由分享方在上传时的设置决定。
- **ZIP 打包优先级**：
  1. 小文件优先由**上传者的浏览器在本机打包**后作为一个 ZIP 上传（手机默认上限 128 MB，电脑默认上限 512 MB；可用 `web/assets/app.js` 顶部的常量或测试注入调整）。
  2. 超过本机上限、浏览器不支持或本机打包失败时，回退为**主机打包**：先把原始文件上传到主机，主机完成打包后删除原始暂存文件，只保留最终 ZIP。
- **ZIP 压缩**由分享方选择，默认值按“实际打包者”决定：
  - 打包者是手机：默认**不压缩**（最快）；
  - 打包者是电脑：默认**压缩**（体积更小）。
  - 实际打包者会在界面上明确显示为“本机打包”或“主机打包”。
- 主机打包使用支持 ZIP64 的 `zipfile`；本机打包使用 `client-zip`（同样支持 ZIP64），不会卡在旧版 4 GB ZIP32 限制上。

### 3. 缓存准入规则

- 创建分享时需要声明本次上传大小；**只有在主机负责 ZIP 压缩（压缩开启）时，声明上传大小不能超过当前可用缓存的一半**，否则直接拒绝，不会等到传满才报错。原因是服务器压缩阶段会同时保留原始文件和压缩结果。
  - 可用缓存 = 缓存上限 − 已用缓存 − 正在进行的上传/打包预留。
  - 主机只打包不压缩（ZIP“不压缩”）、不打包的逐文件分享和本机打包的 ZIP 上传不受“一半”限制，按实际容量检查。
  - 主机打包即使不压缩，也要同时保留原件和打包结果，仍按 `2 × 上传大小 + 256 × 文件数 + 4096` 预留；缓存不够时会提示“缓存空间不足”，而不是半数规则。
  - 本机打包时，上传大小就是生成后的 ZIP 实际大小，ZIP 生成后、上传前由主机按剩余可用缓存校验，不要求小于一半。
- 所有模式的预留都保证实际峰值不超过缓存上限；主机压缩完成后只保留 ZIP，剩余预留会自动释放。
- 上传过程中若取消、失败或被管理员中断，已上传的临时文件和预留空间都会被清理。

### 4. 有效期与下载次数

- **有效期**从分享真正可下载时开始计时，上传和打包时间不占用有效期。
  - 可选：5 分钟、1 小时、24 小时、7 天、30 天，或 **“直到服务器关闭”**（不是“永不过期”；服务器重启后所有分享仍会清空）。
- **最大下载次数**：
  - 可选“不限次”或 1–100000 的整数；
  - 按**整个分享任务**统计：每成功下载一个文件或一个 ZIP 计 1 次，达到上限后整个分享自动结束并删除缓存；
  - 下载失败/中途取消不计次数；正在下载的名额会被预留，避免并发下载超过上限；
  - 多个文件场景建议打包 ZIP，这样一次下载只计 1 次。
- 到期、达到下载上限、分享方手动停止、管理员中断、服务器关闭，都会触发**同步删除缓存**。

### 5. 编辑已创建的分享

分享方可在“我分享的”中编辑“可下载中”的任务：

- **可见对象**：可以全部改成“所有人可见”，也可以在指定设备之间增删；新增设备会立即看到分享，被移除的设备会立即失去访问权，**正在进行的下载会被中断**。
- **最大下载次数**：可调高、改为不限次；调低时不能低于“已下载 + 正在下载”的数量。若降到已经用完的数值，会提示直接使用“停止分享”。
- **有效期**：可改为“直到服务器关闭”或新的时长（从保存时重新计算）；缩短有效期会立即生效。
- 被移除权限或正在下载时分享结束的客户端，浏览器会显示下载不完整；这是有意的中断行为，之后不能继续下载。

### 6. 后台管理

启动 `LanDrop.exe` 后会自动打开管理页面，并在启动窗口打印带密钥的地址，例如：

```text
Admin page : http://localhost:8787/admin#key=xxxxxxxx
```

管理后台可以：

- 查看当前所有分享任务（上传中、主机打包中、可下载）；
- 查看任务所有者、可见对象、文件名清单、打包方式、有效期、已下载/上限、大小；
- **只查看文件名，不提供打开、预览或下载**；管理 API 不返回任何下载链接，管理页面也没有下载按钮；
- 修改**缓存区上限**（GB），保存后立即生效并写入 `data/settings.json`，**跨重启保留**；调低上限不会删除已有任务，但会导致新的分享被拒绝，直到释放空间或调高上限；
- **中断指定任务**、**中断全部任务**：同步删除对应缓存并通知相关客户端；
- **关闭服务器并退出**：停止服务、向客户端发送关闭事件、清理所有缓存、退出应用进程；
- 查看缓存已用、上传/打包预留、可用空间和在线设备数。

普通分享页的页脚有“主机管理”入口，但没有管理密钥只能看到输入密钥的登录页；**登录前不会显示“刷新”“关闭服务器并退出”等管理操作按钮**，只保留“返回分享页”和密钥输入框。密钥是每次启动随机生成的；主机浏览器会自动记住，其他设备需要从启动窗口获取。

### 7. 接收方

- 接收方只需要打开分享页面。被选中的分享会出现在“收到的”中，并显示剩余次数、到期时间、打包方式。
- ZIP 分享只有一个“下载 ZIP”按钮；非 ZIP 分享按文件逐个下载。接收方不能更改打包方式。
- 到达有效期或次数上限、分享方停止、管理员中断、主机关闭后，任务会从列表消失，再次访问下载地址会失败。

## 快速开始

1. 双击 `启动快传.bat`（或 `LanDrop.exe`）。
2. 浏览器自动打开管理后台；启动窗口会显示：
   - 本机分享页 `http://localhost:8787/`
    - 其他设备使用的局域网地址，例如 `http://192.168.1.100:8787/`
   - 带管理密钥的后台地址
3. 在管理后台点“返回分享页”，或直接打开 `http://localhost:8787/`。
4. 其他设备连接同一个 Wi-Fi，扫描分享页右侧二维码，或输入启动窗口里的局域网地址。
5. 在“可见对象”中选择“所有人可见”或点选设备，添加文件/文件夹，设置打包、有效期和最大下载次数，点击“创建分享”。
6. 接收方在“收到的”里下载；分享方在“我分享的”里编辑或停止分享。
7. 首次运行时如果 Windows 防火墙提示，请允许“专用网络”访问。若没有弹出提示，请参考下方排查。

### Android 主机（APK）

1. 从 GitHub Releases 下载 `LanDrop-Android-2.1.1.apk`（或使用本地 `dist\LanDrop-Android-2.1.1.apk`），安装到 Android 10 及以上的 64 位手机并打开“局域快传”。
2. 第一次运行授予通知权限；Android 17 及以上还会请求“本地网络”权限。首次使用可点“电池优化”把应用加入白名单。
3. 点“启动服务”；通知栏出现运行通知，界面显示局域网地址和二维码。
4. 点“打开分享页”或“管理后台”，页面会在系统浏览器中打开。手机上的文件/文件夹分享、接收文件、编辑和管理都在浏览器网页里完成；其他设备仍用浏览器扫二维码或输入地址。
5. 点“停止服务”、通知里的“停止”，或在管理后台关闭服务器；服务停止并清空缓存。Android 上“关闭服务器并退出”等价于停止服务并清缓存，系统可能保留空进程。

Android APK 只做轻量控制面板，分享/管理页面由系统浏览器承载，因此不依赖 WebView。普通文件仍由浏览器选择后上传；应用本身没有存储权限。**在手机本机浏览器里点「选择文件夹」时**，页面会请求 App 调起系统文件夹选择器（SAF）：选中文件夹并允许后，App 通过 SAF 递归读取并复制到自己的缓存，再按分享规则创建任务；完成后释放授权。选择器没弹出来时请下拉通知栏点「选择要分享的文件夹」。Android 浏览器不能像电脑那样直接读整个文件夹（见上方“在手机上选择文件夹”）。当前 APK 的已知限制、Android 17 本地网络权限说明与构建方式见 [docs/ANDROID_HOST.md](docs/ANDROID_HOST.md)。

也可以带参数启动批处理：

```powershell
.\启动快传.bat --port 9000 --no-open
```

`LanDrop.exe` 是 Nuitka 编译的单文件程序，约 7 MB，内置 Python 运行时与网页资源，**不依赖本机 Python**。Nuitka onefile 的解包缓存位于程序旁边的 `.cache\landrop-runtime`（可用时复用，以加快后续启动）；`启动快传.bat` 也会把临时目录重定向到工作区 `.cache` 下。

## 缓存、持久化与清理

| 数据 | 位置/规则 |
| --- | --- |
| 分享文件、上传暂存、最终 ZIP | Windows：`data/cache/<任务ID>/`；Android：应用内部 `files/data/cache/<任务ID>/`；分享结束、到期、管理员中断、关闭服务或下次启动时清空 |
| 运行中的会话、分享元数据 | 仅在内存中；服务重启后全部丢失 |
| 缓存上限设置 | Windows：`data/settings.json`，首次启动可用 `--max-total-gb`；Android：`files/data/settings.json`（首次默认 10 GB，可在管理后台调整）；均跨服务重启保留 |
| 默认单文件上限 | 5 GB（`--max-file-gb`） |
| 默认缓存上限 | Windows 20 GB；Android APK 10 GB（均可在管理后台修改） |
| 默认草稿超时 | 10 分钟无上传活动自动清理未完成的分享 |
| 单次队列文件数 | 浏览器端 1000 个 |
| 分享清单条目上限 | 5000 个 |

默认情况下每次启动都会清空旧缓存（即上次异常退出留下的残留也会被清理）。正常关闭（管理后台按钮、`Ctrl+C`）会立即删除所有缓存；断电或直接强杀进程时，只能依赖下次启动清理。

## 配置参数

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `--host` | `0.0.0.0` | 监听地址；只允许本机访问可设为 `127.0.0.1` |
| `--port` | `8787` | 监听端口；`0` 由系统分配；被占用时自动往后尝试 |
| `--no-open` | 关 | 不自动打开管理页面 |
| `--data-dir` | 程序旁的 `data` | 缓存和 `settings.json` 所在目录 |
| `--max-file-gb` | `5` | 单文件上限（GB） |
| `--max-total-gb` | 首次 20 | 缓存上限初始值（GB）；已有 `settings.json` 时以保存值为准 |

## 安全与隐私

- 文件只经过局域网主机，不经过互联网、云端或任何第三方服务；页面不加载 CDN 资源。
- 分享访问只由分享方按设备身份指定，或选择“所有人可见”；**不提供取件码/公开链接**。
- 不需要账号；局域网内为 **HTTP 明文传输**，只适合非敏感文件的快速流转。请只在可信 Wi-Fi 下使用，不要把端口映射到公网。
- 管理密钥等同于后台控制权；后台没有文件下载接口，但密钥泄露者可以中断任务、修改缓存上限或关闭服务。
- 下载响应强制附件下载、`application/octet-stream`、`nosniff` 与 `CSP: sandbox`；文件名和控制字符在服务端清理。
- 主机管理员后台看不到下载链接；如果主机使用者自己需要文件，应让分享方把主机浏览器作为普通接收设备选中。
- 分享结束后，已经下载到接收方设备上的文件无法收回；被中断的进行中下载可能留下不完整的本地文件。

## 已知限制

- 主机程序提供 Windows 版与 Android 版；Android APK 仅支持 `arm64-v8a` 的 Android 10+ 设备，体积约 23.5 MiB（内嵌 Python 运行时）。Android 版目前只在 Android 13 真机上做过基础验证：Android 17 本地网络权限、同网段另一设备直连、长时间锁屏/热点/厂商保活尚未实测，详见 [docs/ANDROID_HOST.md](docs/ANDROID_HOST.md)。
- 接收方身份依赖浏览器 localStorage 中的会话；清理站点数据、换浏览器或无痕窗口会变成新设备。指定可见的旧分享不再对它可见；“所有人可见”的分享仍会显示。
- 分享不持久化：服务重启、崩溃或重新打开应用后，旧分享全部失效。
- 大文件上传不支持断点续传；网络中断后需要重新创建分享。单个分享的文件/文件夹需在浏览器队列上限内。
- 主机打包耗时取决于文件数量和磁盘速度，期间界面显示“主机正在打包…”，完成后才会出现在接收方列表中。
- 极小文件、多文件目录打包时 ZIP 头开销可能让包比原始内容略大；缓存检查已计入预留空间。
- 浏览器/系统下载管理器对“取消下载”的反馈不一致：服务端按实际是否写完判定次数；已经传输完成后用户再取消，仍可能计一次。
- 极旧浏览器不支持 `CompressionStream` 等特性时会自动改用主机打包；电脑端选择文件夹依赖 `webkitdirectory`。Android 手机浏览器不提供可用的目录选择：手机主机由 App 的 SAF 选择器完成，其它情况按“在手机上选择文件夹”的说明用多选或 ZIP 代替。

## 排查

**手机打不开页面**

1. 确认手机和主机在同一个 Wi-Fi，且不是访客网络/开启了 AP 隔离的网络。
2. 使用 `http://192.168.x.x:8787/`，不是 `localhost`。
3. 首次启动防火墙选择“专用网络”并允许；或管理员 PowerShell 执行：

   ```powershell
   New-NetFirewallRule -DisplayName "LanDrop 8787" -Direction Inbound -Protocol TCP -LocalPort 8787 -Action Allow -Profile Private
   ```

4. 在手机浏览器访问 `http://<主机IP>:8787/api/health`，返回 `{"status":"ok","version":"2.1.1",...}` 说明网络通畅。
5. 关闭 VPN；检查“其他可用地址”里是否有同网段地址。

**管理后台进不去**

- 打开启动窗口里带 `#key=...` 的完整 Admin 地址；或把启动窗口打印的密钥粘贴进登录页。
- 每次重启管理密钥都会变化；主机浏览器如果此前保存过旧密钥，会提示失效，重新从启动窗口复制即可。

**提示“文件过大”或“缓存空间不足”**

- 只有主机负责 ZIP 压缩时，新分享才最多使用当前可用缓存的一半（因为要同时保留原件和压缩结果）；主机打包（即使不压缩）还需要额外临时空间，逐文件分享和本机打包只需不超过实际可用缓存。
- 删除/停止旧任务、等待正在上传的任务结束，或在管理后台调高缓存上限后再试。

**分享创建到“主机正在打包”后失败**

- 检查主机磁盘剩余空间和缓存上限；查看管理后台是否有人中断了任务。失败时草稿会被清理，不会留下半成品；重试即可。
- 如果浏览器本机打包组件加载失败，会自动回退主机打包。

**扫描二维码得到 `172.x` 或打不开**

- 页面优先使用默认路由出口 IP，通常应为 `192.168.x.x`；可在“其他可用地址”切换。

**浏览器兼容性**

- 建议使用较新的 Chrome、Edge、Safari、Firefox。本机打包需要 `ReadableStream`、`BigInt`，压缩需要 `CompressionStream('deflate-raw')`（Chrome/Edge 103+、Firefox 113+、Safari 16.4+）；不支持时自动回退主机打包。

## 构建与 Nuitka

- 本项目已按要求**放弃 PyInstaller，改用 Nuitka 4.4.3（Apache 2.0）+ Python 3.14 + 本机 MSVC**。
- `build.ps1` 以 `--onefile` 编译，输出 `dist\LanDrop.exe` 后复制为根目录 `LanDrop.exe`；网页资源内嵌在程序中，运行时解包缓存位于程序旁的 `.cache\landrop-runtime`。
- Nuitka 主要改善启动/依赖形态，不会让局域网传输吞吐明显变快（瓶颈在网络与磁盘）；单文件首次启动仍需解包，使用静态 `{PROGRAM_DIR}` 缓存目录后，后续启动复用缓存。
- 路径定位、性能取舍和工具链细节见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) 与 [docs/方案调研.md](docs/方案调研.md)。

## 构建 Android 主机 APK

- Android 首版使用 **Chaquopy 17.2 + Python 3.14.8** 复用 `server.py` 和 `web/`，原生层是 Java + framework Views 的轻量控制面板；不使用 Compose/AndroidX。
- 工具链全部在工作区：`.tools\jdk-17`、`.tools\android-sdk`（platform 37.0、build-tools 37.0.0）、Gradle 9.6 wrapper；缓存通过 `GRADLE_USER_HOME` 等重定向到 `.cache`。
- 工作区路径含中文，`build-android.ps1` 会临时建立 `X:` 盘符映射为 ASCII 视图后执行构建；真实文件仍在工作区。
- 运行 `.\build-android.ps1` 生成 release 签名 APK，输出到 `android\app\build\outputs\apk\release\app-release.apk` 并复制为 `dist\LanDrop-Android-2.1.1.apk`。签名 keystore 在 `.tools\android-keystore\`，**丢失后无法覆盖升级**。
- 详细结构、验证记录与尚未验证项见 [docs/ANDROID_HOST.md](docs/ANDROID_HOST.md)。

## 开发与验证

工作区约定见 `AGENTS.md`：所有下载、环境和缓存都在工作区内；Python 统一使用 `.venv`。

```powershell
# 接口/协议测试（14 个用例）
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

# 真实 Chrome 端到端测试（桌面 + 手机尺寸，覆盖分享/打包/下载/编辑/管理后台/关闭服务）
.\.venv\Scripts\python.exe tests\e2e_ui.py

# 重新生成图标（可选）
.\.venv\Scripts\python.exe tools\make_icon.py

# 重新编译 LanDrop.exe（Nuitka + MSVC）
.\build.ps1

# 重新编译 Android release APK（Chaquopy + 工作区 JDK/SDK + Gradle wrapper）
.\build-android.ps1
```

当前验证结果：

- 14 个服务端用例全部通过：可见范围、未来设备、主机/本机 ZIP、缓存半数准入与主机打包预留、下载次数自动结束、编辑权限/次数/有效期、过期与草稿清理、管理后台设置/中断/全部中断/关闭服务、上传校验与清理、静态资源与越权检查，以及 2.1.0 的 Android 文件夹导入（ZIP/逐文件、失败清理、并发互斥、localClient 判定）。
- Playwright 端到端流程通过：自动选中、文件夹默认 ZIP（本机打包 + 电脑默认压缩）、手机端文件夹默认不压缩、普通文件不打包、主机打包回退（含电脑默认压缩）、所有人可见与之后加入的设备、编辑可见对象/次数/有效期、ZIP/单文件下载、下载次数耗尽、管理后台登录前隐藏管理按钮、调整缓存上限、中断单个/全部中断/关闭并退出。
- 已验证 Nuitka 生成的 `LanDrop.exe` 能正常提供分享页和管理后台、完成客户端 ZIP 上传下载，并在管理后台关闭后退出进程、清空 `data/cache`。
- Android 首版已在 HONOR Android 13 真机上验证：安装、前台服务、浏览器分享页/管理后台、下载、后台 12 秒、管理后台关闭、原生停止、缓存清空和 release 安装/卸载；Android 17 本地网络权限、长时间锁屏/热点/厂商保活仍未验证。2.1.0 已在 HONOR Android 13 真机验证：手机 Chrome 本机页面点「选择文件夹」→ 系统文件夹选择器（SAF，底部“使用这个文件夹”）→ 递归导入 5 个文件（含子目录）→ 主机打包 ZIP 并可下载；Android 手机的引导弹窗用模拟为 Android UA 的桌面浏览器验证。详见 [docs/ANDROID_HOST.md](docs/ANDROID_HOST.md) 与 [docs/ANDROID_PHONE_TEST_LOG.md](docs/ANDROID_PHONE_TEST_LOG.md)。
- 2.1.1：14 个服务端用例全部通过（新增 files 可用超过一半、本机 ZIP 超半数可通过、主机 store 与主机压缩边界用例）；E2E 通过并重新生成界面截图；Windows `LanDrop.exe`（2.1.1）启动、上传下载、管理后台关闭清缓存与进程退出冒烟通过；Android APK 已重建，本次未做 Android 真机复测。

## 项目结构

```text
.
├─ server.py                  # 标准库后端：分享、缓存、上传/下载、SSE、管理 API
├─ web/
│  ├─ index.html              # 分享页
│  ├─ admin.html              # 主机管理后台
│  └─ assets/
│     ├─ style.css
│     ├─ app.js
│     ├─ admin.js
│     ├─ qrcode.js            # 本地 vendored 二维码编码器
│     ├─ client-zip.js        # 本地 vendored 浏览器端 ZIP 生成器
│     ├─ favicon.svg / icon.png / icon.ico
├─ tests/
│  ├─ test_server.py
│  └─ e2e_ui.py
├─ tools/make_icon.py
├─ android/                   # Chaquopy + Java 控制面板的 Android Gradle 工程
├─ build-android.ps1          # 构建签名 release APK（ASCII 盘符视图 + 工作区工具链）
├─ docs/
│  ├─ ARCHITECTURE.md         # 技术交接：架构、API、账务公式、易踩坑
│  ├─ 方案调研.md             # 关键决策与外部依据
│  ├─ ANDROID_HOST.md         # Android 主机 APK 使用、结构、构建与验证记录
│  ├─ ANDROID_HOST_PREP.md    # Android 调研与决策依据（首版已实现）
│  ├─ ANDROID_PHONE_TEST_LOG.md # 真机测试操作与清理清单
│  └─ screenshots/ (desktop.png, mobile.png, admin.png)
├─ LanDrop.exe                # 构建产物（Nuitka Windows 主机程序，不提交）
├─ dist/                      # 构建产物（不提交，Release 资产从这里上传）
├─ 启动快传.bat
├─ build.ps1                  # Nuitka + MSVC 构建脚本
├─ requirements-dev.txt       # 仅开发/测试/构建需要
├─ AGENTS.md / THIRD_PARTY_NOTICES.md / README.md / LICENSE
```

## 代码组织（Windows / Android）

这个项目不是两套独立实现，而是“**共享核心 + 两个平台壳**”：

| 位置 | 归属 | 说明 |
| --- | --- | --- |
| `server.py`、`web/`、`tests/`、`tools/make_icon.py` | 共享核心 | 协议、缓存、网页、测试只维护一份；Windows 直接运行，Android 由 Chaquopy 打包 |
| `build.ps1`、`requirements-dev.txt`、`启动快传.bat` | Windows 主机 | 只负责 Nuitka/启动/开发依赖；Windows 端目前没有独立业务源码，所以不另外建 `windows/` 目录 |
| `android/` | Android 主机 | 独立 Gradle 工程：Java 控制面板、前台服务、Chaquopy 包装、资源和图标 |
| `build-android.ps1` | Android 主机 | 平台构建入口，调用 `android/` 的 Gradle wrapper 并复制 release APK 到 `dist/` |
| `dist/`、`LanDrop.exe`、`android/app/build/` | 构建产物 | 默认忽略，不提交；通过 CI/本地构建或 GitHub Releases 分发 |
| `docs/` | 文档 | 用户说明、架构、Android 实现/调研、真机测试记录 |

边界约定：

- 不要复制出第二份 `server.py`/`web/`。Android 的 `syncPythonSources` 在构建时同步根目录的共享核心。
- 平台专属代码放各自区域：Android 进 `android/`；如以后 Windows 需要原生界面/服务，再新建 `windows/`，不要把平台代码塞进共享核心。
- 修改共享核心后，Windows 和 Android 都要构建验证；平台壳只做适配，不改变分享、缓存、配额、ZIP 规则。
- 预编译二进制走 GitHub Releases；仓库只保留源码和构建脚本，`LanDrop.exe`、APK、keystore、签名密码都不进入 Git。

## 文档地图

| 文档 | 读者 | 内容 |
| --- | --- | --- |
| [README.md](README.md) | 使用者 | 功能规则、快速开始、配置、安全、限制、排查、构建与测试入口 |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | 接手开发者/智能体 | 代码结构、数据模型、缓存账务、API/SSE、前端状态、不变量与易踩坑 |
| [docs/方案调研.md](docs/方案调研.md) | 决策者/接手者 | 为什么不是纯网页、ZIP/可见性/配额取舍、Android 实现、Nuitka 依据、参考链接 |
| [docs/ANDROID_HOST.md](docs/ANDROID_HOST.md) | Android 使用者/开发者 | APK 用法、实现结构、构建、验证结果、尚未验证项与已知限制 |
| [docs/ANDROID_HOST_PREP.md](docs/ANDROID_HOST_PREP.md) | 接手 Android 开发者/智能体 | Android 调研、平台约束、路线对比、版本依据与决策记录（首版实现后的差异说明） |
| [docs/ANDROID_PHONE_TEST_LOG.md](docs/ANDROID_PHONE_TEST_LOG.md) | 验收/审计 | 真机上执行过的命令、安装/启停/卸载与清理确认 |
| [AGENTS.md](AGENTS.md) | 智能体 | 工作区硬性约定（缓存位置、Python/venv、MSVC/Nuitka 基线） |
| [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) | 发布/合规 | 第三方许可 |
| [docs/screenshots/](docs/screenshots/) | 演示/验收 | 由 E2E 自动生成的当前界面截图 |

规则或接口变更时，请同步更新对应文档；不要在多处重复维护同一份细节（规则写 README，实现细节写 ARCHITECTURE，理由写方案调研）。

## 第三方与许可

- [qrcode-generator](https://github.com/kazuhikoarase/qrcode-generator) 1.4.4（MIT）：二维码生成。
- [client-zip](https://github.com/Touffy/client-zip) 2.6.0（MIT）：浏览器端流式 ZIP 生成，支持 ZIP64 与可选压缩。
- [Chaquopy](https://chaquo.com/chaquopy/) 17.2.0（MIT）与 Python 3.14.8（PSF License）：Android APK 内嵌 CPython 运行时与标准库；内含 OpenSSL、SQLite、certifi。
- [ZXing core](https://github.com/zxing/zxing) 3.5.3（Apache 2.0）：Android 控制面板二维码生成；Kotlin stdlib 2.2.10（Apache 2.0）由 AGP 带入。
- Nuitka 4.4.3（Apache 2.0）与 Playwright 1.66.0（Apache 2.0）仅用于构建与测试。
- 完整许可文本见 `THIRD_PARTY_NOTICES.md`。

## 许可

本项目自身代码采用 [MIT License](LICENSE)。第三方组件及其许可见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
