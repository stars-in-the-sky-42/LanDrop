# Android 主机 APK（2.1.1）

> 状态：**已实现并通过基础验证**。2026-12-15 在 HONOR MAA-AN10（Android 13 / API 33，MagicOS 7.2）上完成基础验证；2026-12-21 补验 2.1.0 的 SAF 文件夹选择与递归导入。2.1.1 只修正共享核心的缓存准入规则并重建 APK，**本次未重新做 Android 真机复测**。尚未在 Android 17 真机上验证 `ACCESS_LOCAL_NETWORK`。
> 调研过程与平台依据见 [ANDROID_HOST_PREP.md](ANDROID_HOST_PREP.md)；手机上做过的每一步见 [ANDROID_PHONE_TEST_LOG.md](ANDROID_PHONE_TEST_LOG.md)。

## 1. 交付物

| 项 | 值 |
| --- | --- |
| APK | GitHub Releases `v2.1.1` 的 `LanDrop-Android-2.1.1.apk`；本地构建输出为 `dist/LanDrop-Android-2.1.1.apk` |
| 大小 / SHA256 | 24,598,613 字节（23.5 MiB）/ `00F92DF732E27C7487AFB9F70E7D51298C9CAF7E68F1B1C9BDC2A1DC0DE74F3C` |
| 包名 / 应用名 | `com.landrop.host` / `局域快传` |
| 版本 | `versionCode 3`，`versionName 2.1.1` |
| 系统要求 | Android 10（API 29）+，仅 `arm64-v8a`（64 位） |
| 编译/目标 | compileSdk 37.0 / targetSdk 37 |
| 签名 | 工作区 release keystore：`.tools/android-keystore/landrop-release.jks`（密码在 `.tools/android-keystore/keystore.properties`，不要外传/提交） |
| 构建 | 根目录 `.\build-android.ps1`，产物同时复制到 `dist\LanDrop-Android-2.1.1.apk` |

APK 约 23.5 MiB，主要来自内嵌 Python 3.14 运行时与 OpenSSL/SQLite；原生部分只用了 framework Views，没有 Compose 和 AndroidX。调试包（`app-debug.apk`）体积略大，且会在 logcat 打印临时管理密钥，不用于日常分发。

## 2. 怎么用

1. 把 `dist\LanDrop-Android-2.1.1.apk` 装到 Android 10+ 的 64 位手机并打开。
2. 首次启动按提示授予通知权限；Android 17 及以上还会请求“本地网络”权限（见 §5）。
3. 点“启动服务”。通知栏出现常驻通知，界面显示局域网地址和二维码。
4. 点“打开分享页”或“管理后台”，用系统浏览器打开本机页面；手机分享文件/文件夹、接收文件和编辑分享都在浏览器里完成。
5. 其他设备扫码或在浏览器输入 `http://<手机地址>:8787/`。
6. **在手机上分享整个文件夹（2.1.0）**：用 App 里的“打开分享页”在本机浏览器打开分享页 → 选好可见对象 → 点「选择文件夹」。App 会调起**系统文件夹选择器**（SAF）：进入目标文件夹，点底部的**“使用这个文件夹”**（部分系统显示“使用此文件夹”），在“要允许局域快传访问…吗？”里点**“允许”**。App 会递归复制该文件夹下的全部文件（含子文件夹）并直接创建分享（默认：打包成 ZIP、不压缩、24 小时、不限下载次数；队列里有文件时沿用当前界面上的打包/压缩/有效期/次数选项）。
   - 页面会先提示“等待你选择文件夹”；如果系统选择器没有自动弹出，请下拉通知栏，点“选择要分享的文件夹”（后台弹出界面受限时的兜底）。
   - 选完后如果回到了“局域快传”App 主界面，切回浏览器即可在“我分享的”看到新任务。
   - 这个入口只在“Android 主机 App + 手机本机浏览器”（App 打开的 `127.0.0.1`，或手机自己的局域网地址）出现。**手机浏览器上传到电脑主机 / 别人的 Android 设备访问手机主机** 时，Android 浏览器拿不到所选文件所在的文件夹：点「选择文件夹」会弹出手机端说明——用「选择文件」进入目标文件夹后长按多选文件（不递归子文件夹），或先到系统“文件管理”里把文件夹压缩成 ZIP 再回来选这个 ZIP（并关闭“打包成 ZIP”开关）。
7. 点“停止服务”、通知里的“停止”，或在管理后台关闭服务器；服务停止并清空缓存。缓存上限默认 10 GB，可在管理后台调整。

主界面：

- **启动/停止服务**：显示运行状态、当前局域网地址和二维码。
- **打开分享页 / 管理后台**：用系统默认浏览器打开 `127.0.0.1`；管理密钥显示在卡片里，可复制。
- **热点设置**：打开系统的无线网络/热点设置（不同 ROM 的具体页面可能不同）。
- **电池优化**：请求忽略电池优化；部分 MagicOS/厂商 ROM 还需要在“应用启动管理”里允许后台运行。
- **启动服务后**如果显示“未检测到局域网地址”，请先连接 Wi-Fi 或打开热点，然后重启服务（地址在服务启动时采集）。

手机浏览器建议使用较新的 Chrome/Edge。目录选择在桌面浏览器依赖 `webkitdirectory`；Android 浏览器没有可用的目录选择（见 §2 第 6 点与 §5），**所以由 Android 主机 App 自己调起系统 SAF 目录选择器**，不依赖浏览器的目录上传能力。

## 3. 实现结构

```text
android/
  settings.gradle.kts / build.gradle.kts / gradlew(.bat)
  app/
    build.gradle.kts
    src/main/
      AndroidManifest.xml
      java/com/landrop/host/
        MainActivity.java      # 轻量控制面板（framework Views，无 Compose/AndroidX）
        HostService.java       # specialUse 前台服务、通知、wake/Wi-Fi 锁、Python 生命周期
        HostState.java         # 进程内状态，驱动 Activity
        FolderPicker.java      # 2.1.0：SAF 选夹桥（请求/通知兜底/递归复制到暂存/释放授权）
        FolderPickActivity.java# 2.1.0：透明 trampoline，拉起 ACTION_OPEN_DOCUMENT_TREE 并回传结果
      python/
        android_host.py        # Chaquopy 包装：启动/停止 server.py
        android_folder.py      # 2.1.0：Chaquopy 桥（pick_folder / on_pick_result / import_tree / release_tree）
      res/                  # 布局、主题、图标、字符串
```

- **复用**：`server.py` 和 `web/` 仍是唯一源码。Gradle 的 `syncPythonSources` 任务把根目录 `server.py` 和 `web/` 同步到 `app/build/generated/python`，由 Chaquopy 打包；不要手工复制。
- **Python**：`.venv` 的 Python 3.14.8 作为 `buildPython`；APK 运行时是 Chaquopy 17.2 的 Python 3.14。`server.py` 的 HTTP API、SSE、缓存账务、ZIP 规则没有变。
- **包装层**：`android_host.py` 的 `initialize()` 创建 `App`/`AppServer`；`serve()` 阻塞运行；`stop()` 触发正常的 `begin_shutdown()`/缓存清理。局域网地址来自 Android 的 `NetworkInterface`；主机身份设为 `android`/`phone`。
- **原生控制面板**：`MainActivity` 用系统浏览器打开网页，不做 WebView，也不做原生文件选择/下载，因此网页的文件选择、下载、JS 对话框行为与普通浏览器一致。manifest 没有存储权限，也无法读取手机文件。
- **2.1.0 文件夹选择（SAF）**：
  - 页面仅在 `host.platform == "android" && state.localClient && detected.platform == "android"` 时走原生流程；`localClient` 由 `/api/state` 根据请求来源（回环地址或主机自己的局域网 IP）计算，**其他设备无法触发手机上的选夹器**（服务端还会再校验一次 `_is_local_request()` 与 `host_platform == "android"`）。
  - 页面 `POST /api/shares/from-android-folder` → `App.import_android_folder()`（同一时间只允许一个待选请求）→ `android_folder.pick_folder(timeout=180)` → `FolderPicker.requestPick(token)` 启动 `FolderPickActivity`（透明、独立 taskAffinity）。
  - `FolderPickActivity` 调起 `ACTION_OPEN_DOCUMENT_TREE`；返回后 `takePersistableUriPermission`，并把树 URI 交回 Python（`on_pick_result`）。
  - `FolderPicker.importTreeToStaging()` 用 `DocumentsContract` 递归枚举子文档（上限 5000 个文件，跳过重复 documentId），用 `ContentResolver.openInputStream` 把每个文件复制到 `cache/.import-<token>/`，返回 `{folder, files:[{name,path,size,mime,tmp}], total}`；**大小以实际复制的字节数为准**，不信任提供方的 SIZE 列。
   - `App.import_staged_share()` 用真实总字节数调用现有的 `create_share`（同一套缓存准入/主机 ZIP 预留；仅主机开启 ZIP 压缩时受半数限制），把暂存文件 `os.replace` 进任务目录，并按“每个文件上传成功”的同一账务规则入账，最后 `finalize_share`（`zip` 模式下 `packager=host`、按 `compress` 决定是否 deflate；`files` 模式直接激活）。任何失败都会 `end_share(...,"owner_cancelled")`，暂存目录始终在 `finally` 清理，并释放 SAF 授权。
  - **后台启动兜底**：从后台 Service 直接 `startActivity` 在部分系统上会被拦截。`requestPick` 先直接启动；约 0.9 秒内 `FolderPickActivity` 没有 ack（`markActivityCreated`）就发一条高优先级通知“选择要分享的文件夹”，由用户点击通知（PendingIntent，属于允许的用户操作）启动同一个 Activity。页面上的等待弹窗会提示这一点。HONOR Android 13 真机上直接启动成功，通知兜底未触发（代码路径保留）。
  - 选择器界面（实测 MagicOS）：“…… 中的文件”列表 → 进入目标文件夹 → 底部按钮“使用这个文件夹”（蓝色可用）→ 确认弹窗“要允许局域快传访问 <文件夹> 中的文件吗？”→ 允许。根目录等不可授权的目录会显示“无法使用此文件夹 / 为保护您的隐私，请选择其他文件夹”。
- **前台服务**：`HostService` 启动时立即 `startForeground`；通知包含地址与“停止”动作。`dataSync` 有时限，所以使用 `specialUse`。`WAKE_LOCK` 和 `WifiLock` 只在服务运行期间持有，停止时释放。
- **后台/退出**：`START_NOT_STICKY`。服务进程被系统杀死后分享失效，下次启动清空缓存；管理后台“关闭服务器并退出”在 Android 上等价于“停服务、清缓存、停止通知”，系统可保留空进程。
- **数据**：`filesDir/data`（不是 `cacheDir`），`allowBackup=false`。`cache` 启动/正常停止清空，`settings.json` 保留。缓存默认 10 GB。
- **权限**：`INTERNET`、网络/Wi-Fi 状态、`WAKE_LOCK`、`FOREGROUND_SERVICE`、`FOREGROUND_SERVICE_SPECIAL_USE`、`POST_NOTIFICATIONS`、`ACCESS_LOCAL_NETWORK`（仅 API 37+ 请求）、`REQUEST_IGNORE_BATTERY_OPTIMIZATIONS`。没有存储/位置权限；SAF 授权按单个文件夹临时获取，导入完成后释放。
- **安全**：release 不打印管理密钥；debug 包会打印临时管理密钥用于测试。通知不显示密钥。管理后台仍不提供任何下载链接。

## 4. 构建与测试

工具链都在工作区：`.tools/jdk-17`、`.tools/android-sdk`（platform 37.0、build-tools 37.0.0、platform-tools 37.0.3）、Gradle 9.6 wrapper（分发缓存 `.cache/gradle`）。工作区路径含中文，脚本通过 `subst X:` 建立 ASCII 盘符视图后再构建；真实文件仍在工作区。

```powershell
# 生成 dist\LanDrop-Android-2.1.1.apk（release，已签名）
.\build-android.ps1

# 如需单独调试包（构建后位于 android\app\build\outputs\apk\debug\）
# 先按 build-android.ps1 设置 X:、JAVA_HOME、ANDROID_HOME、GRADLE_USER_HOME 等环境，
# 再执行：X:\android\gradlew.bat -p X:\android :app:assembleDebug
```

签名配置在 `android/app/build.gradle.kts` 读取 `.tools/android-keystore/keystore.properties`；keystore 丢失后无法覆盖升级。构建日志在 `.cache/build-android.log`。

已验证：

- release APK 已用 `apksigner` 验证（v2 签名，证书 DN `CN=LanDrop`），`zipalign -c -P 16` 通过，`minSdkVersion=29`、`targetSdkVersion=37`、仅 `arm64-v8a`。
- 2.0.0 时 debug 与 release 都在 MAGICOS/Android 13 手机上安装、启动服务，`/api/health` 返回 `{"status":"ok","version":"2.0.0"}`；用 PC 浏览器经 `adb forward` 打开分享页并创建文件分享；用独立 HTTP 会话下载校验内容；通过管理后台登录、查看任务并关闭服务器。
- 管理后台关闭后：服务停止、通知消失、`files/data/cache` 为空；再次启动可重新运行。
- 应用退到后台 12 秒后服务仍可访问；原生“停止服务”后服务停止、缓存为空。
- release APK 的 logcat 中没有管理密钥日志。
- **2.1.0 新增验证（2026-12-21，HONOR MAA-AN10 / Android 13，Chrome 107，`adb install -r` 覆盖 2.0.0 保留数据）**：
  - 手机 Chrome 打开 `http://127.0.0.1:8787/`，页面底部出现 Android 主机提示；`/api/state` 返回 `host={kind:phone,platform:android}` 与 `localClient:true`。
  - 点「选择文件夹」→ 等待弹窗 → 直接弹出系统文件夹选择器（SAF；`ACTION_OPEN_DOCUMENT_TREE`，未需要通知兜底）→ Download/ldtest → “使用这个文件夹” → 允许 → 页面显示“分享已创建”，`我分享的` 里生成 `ldtest.zip`（5 个文件、520 KB、主机打包、未压缩）。测试目录含 `a.txt`、`c.txt`、`pic.png`、`sub/b.txt`、`sub/pic2.png`：子目录被递归导入，ZIP 下载解压内容正确；`reserved_bytes=0`，`used_bytes == zipSize`，`.import-*` 暂存目录已清理。
  - 单元测试 14 个通过（新增 Android 导入 ZIP/逐文件、取消/超时/互斥/无效可见对象/413 清理、`localClient` 用例）；桌面 E2E 通过（`docs/screenshots/*.png` 已用 2.1.0 重新生成）。
  - Windows 侧 `server.py` / `web/` 同步构建 `LanDrop.exe`（2.1.0.0）并通过启动/关闭冒烟。
  - 说明：Android 手机的“选择文件夹”引导弹窗是用 Android UA 的桌面 Chrome 上下文对 Windows 主机验证的；荣耀/其他浏览器上的同样引导未单独实测。
- **2.1.1（2026-12-27）**：共享核心缓存准入规则修复（仅主机负责 ZIP 压缩时受“可用缓存一半”限制；逐文件、本机 ZIP、主机 store 不受该额外限制），APK 已重建为 `versionCode 3` / `versionName 2.1.1`。本次未做 Android 真机复测；桌面单测、E2E、Windows exe 启动/下载/管理后台关闭清缓存冒烟均通过。

## 5. 尚未验证 / 已知限制

当前测试机是 Android 13（API 33），因此以下项目还没有真实验证，后续优先补：

1. **Android 17 `ACCESS_LOCAL_NETWORK`**：清单声明、SDK 37 条件请求和拒绝时阻止启动的代码已实现，但 API 33 不会走这条路径；需要 Android 17 真机或模拟器确认授权弹窗与拒绝后的入站 TCP 行为。
2. **从另一台设备经局域网访问**：2026-12-21 诊断时 PC 经 `http://192.168.1.100:8787/` 访问手机主机做过上传/下载实测（该网络 Wi-Fi 吞吐偏低），但未在不同路由器/热点下复测；仍需在同一 Wi-Fi/热点下做一次完整验收。
3. **手机端文件夹分享的边界**：只在 Chrome 107 + MagicOS 7.2 上验证了 SAF 导入成功路径；荣耀浏览器、其他厂商 ROM、首次通知权限被拒、后台启动被拦截时走通知兜底、选择器返回后回到 App 主界面（实测会回到 LanDrop 主界面，需切回浏览器）等情况未逐一验证。其它 Android 浏览器/非本机访问时走引导弹窗（多选文件或 ZIP 压缩），不提供真正的文件夹选择。
4. **锁屏/长时间后台/厂商省电**：目前只验证了切后台 12 秒；Honor 的电池优化、应用启动管理、锁屏 Wi-Fi 休眠、热点模式仍需逐项验证。
5. **Android 17 大屏/分屏/旋转**：界面使用 ScrollView + insets，未实测大屏/折叠屏。
6. **服务重启后**旧分享不保留（与 Windows 一致）；地址只在服务启动时枚举，Wi-Fi IP 变化后需重启服务。
7. APK 体积约 23.5 MiB，是复用 Python 运行时的代价；若以后要求明显更小，需要评估 Kotlin/Ktor 重写服务（协议测试已具备）。

## 6. 后续可选工作

- 补 Android 17 真机/模拟器权限与局域网测试；补同网段另一设备下载、荣耀浏览器 SAF 流程、锁屏/热点/厂商保活测试。
- 如果用户需要“不跳浏览器”，再按准备文档 §3.6 做内嵌 WebView 与 SAF/下载适配；当前明确选择系统浏览器以保持 APK 轻量和行为一致。
- 做一次正式分发前检查：固定 applicationId/签名（已固定）、版本号递增、第三方许可、开发者验证（2027 年起）与分发方式。
