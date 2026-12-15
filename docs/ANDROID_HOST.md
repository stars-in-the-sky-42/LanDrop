# Android 主机 APK（2.0.0 首版）

> 状态：**首版已实现，可安装使用**。2026-12-15 在 HONOR MAA-AN10（Android 13 / API 33，MagicOS 7.2）上完成基础验证；尚未在 Android 17 真机上验证 `ACCESS_LOCAL_NETWORK`。
> 调研过程与平台依据见 [ANDROID_HOST_PREP.md](ANDROID_HOST_PREP.md)；手机上做过的每一步见 [ANDROID_PHONE_TEST_LOG.md](ANDROID_PHONE_TEST_LOG.md)。

## 1. 交付物

| 项 | 值 |
| --- | --- |
| APK | GitHub Releases `v2.0.0` 的 `LanDrop-Android-2.0.0.apk`；本地构建输出为 `dist/LanDrop-Android-2.0.0.apk` |
| 大小 / SHA256 | 24,565,741 字节（23.4 MiB）/ `A147425576E0A3C6EAAA68A74FE5657E404131AF39AE3A8D9229822DB4BCBE87` |
| 包名 / 应用名 | `com.landrop.host` / `局域快传` |
| 版本 | `versionCode 1`，`versionName 2.0.0` |
| 系统要求 | Android 10（API 29）+，仅 `arm64-v8a`（64 位） |
| 编译/目标 | compileSdk 37.0 / targetSdk 37 |
| 签名 | 工作区 release keystore：`.tools/android-keystore/landrop-release.jks`（密码在 `.tools/android-keystore/keystore.properties`，不要外传/提交） |
| 构建 | 根目录 `.\build-android.ps1`，产物同时复制到 `dist\LanDrop-Android-2.0.0.apk` |

APK 约 23.4 MiB，主要来自内嵌 Python 3.14 运行时与 OpenSSL/SQLite；原生部分只用了 framework Views，没有 Compose 和 AndroidX。调试包（`app-debug.apk`）体积略大，且会在 logcat 打印临时管理密钥，不用于日常分发。

## 2. 怎么用

1. 把 `dist\LanDrop-Android-2.0.0.apk` 装到 Android 10+ 的 64 位手机并打开。
2. 首次启动按提示授予通知权限；Android 17 及以上还会请求“本地网络”权限（见 §5）。
3. 点“启动服务”。通知栏出现常驻通知，界面显示局域网地址和二维码。
4. 点“打开分享页”或“管理后台”，用系统浏览器打开本机页面；手机分享文件/文件夹、接收文件和编辑分享都在浏览器里完成。
5. 其他设备扫码或在浏览器输入 `http://<手机地址>:8787/`。
6. 点“停止服务”、通知里的“停止”，或在管理后台关闭服务器；服务停止并清空缓存。缓存上限默认 10 GB，可在管理后台调整。

主界面：

- **启动/停止服务**：显示运行状态、当前局域网地址和二维码。
- **打开分享页 / 管理后台**：用系统默认浏览器打开 `127.0.0.1`；管理密钥显示在卡片里，可复制。
- **热点设置**：打开系统的无线网络/热点设置（不同 ROM 的具体页面可能不同）。
- **电池优化**：请求忽略电池优化；部分 MagicOS/厂商 ROM 还需要在“应用启动管理”里允许后台运行。
- **启动服务后**如果显示“未检测到局域网地址”，请先连接 Wi-Fi 或打开热点，然后重启服务（地址在服务启动时采集）。

手机浏览器建议使用较新的 Chrome/Edge。目录选择依赖浏览器的 `webkitdirectory` 支持；不支持时网页会自动隐藏“选择文件夹”，仍可选择文件。HTTP 是明文，仅用于可信局域网。

## 3. 实现结构

```text
android/
  settings.gradle.kts / build.gradle.kts / gradlew(.bat)
  app/
    build.gradle.kts
    src/main/
      AndroidManifest.xml
      java/com/landrop/host/
        MainActivity.java   # 轻量控制面板（framework Views，无 Compose/AndroidX）
        HostService.java    # specialUse 前台服务、通知、wake/Wi-Fi 锁、Python 生命周期
        HostState.java      # 进程内状态，驱动 Activity
      python/
        android_host.py     # Chaquopy 包装：启动/停止 server.py
      res/                  # 布局、主题、图标、字符串
```

- **复用**：`server.py` 和 `web/` 仍是唯一源码。Gradle 的 `syncPythonSources` 任务把根目录 `server.py` 和 `web/` 同步到 `app/build/generated/python`，由 Chaquopy 打包；不要手工复制。
- **Python**：`.venv` 的 Python 3.14.8 作为 `buildPython`；APK 运行时是 Chaquopy 17.2 的 Python 3.14。`server.py` 的 HTTP API、SSE、缓存账务、ZIP 规则没有改。
- **包装层**：`android_host.py` 的 `initialize()` 创建 `App`/`AppServer`；`serve()` 阻塞运行；`stop()` 触发正常的 `begin_shutdown()`/缓存清理。局域网地址来自 Android 的 `NetworkInterface`；主机身份设为 `android`/`phone`。
- **原生控制面板**：`MainActivity` 用系统浏览器打开网页，不做 WebView，也不做原生文件选择/下载，因此网页的文件选择、下载、JS 对话框行为与普通浏览器一致。manifest 没有存储权限，也无法读取手机文件。
- **前台服务**：`HostService` 启动时立即 `startForeground`；通知包含地址与“停止”动作。`dataSync` 有时限，所以使用 `specialUse`。`WAKE_LOCK` 和 `WifiLock` 只在服务运行期间持有，停止时释放。
- **后台/退出**：`START_NOT_STICKY`。服务进程被系统杀死后分享失效，下次启动清空缓存；管理后台“关闭服务器并退出”在 Android 上等价于“停服务、清缓存、停止通知”，系统可保留空进程。
- **数据**：`filesDir/data`（不是 `cacheDir`），`allowBackup=false`。`cache` 启动/正常停止清空，`settings.json` 保留。缓存默认 10 GB。
- **权限**：`INTERNET`、网络/Wi-Fi 状态、`WAKE_LOCK`、`FOREGROUND_SERVICE`、`FOREGROUND_SERVICE_SPECIAL_USE`、`POST_NOTIFICATIONS`、`ACCESS_LOCAL_NETWORK`（仅 API 37+ 请求）、`REQUEST_IGNORE_BATTERY_OPTIMIZATIONS`。没有存储/位置权限。
- **安全**：release 不打印管理密钥；debug 包会打印临时管理密钥用于测试。通知不显示密钥。管理后台仍不提供任何下载链接。

## 4. 构建与测试

工具链都在工作区：`.tools/jdk-17`、`.tools/android-sdk`（platform 37.0、build-tools 37.0.0、platform-tools 37.0.3）、Gradle 9.6 wrapper（分发缓存 `.cache/gradle`）。工作区路径含中文，脚本通过 `subst X:` 建立 ASCII 盘符视图后再构建；真实文件仍在工作区。

```powershell
# 生成 dist\LanDrop-Android-2.0.0.apk（release，已签名）
.\build-android.ps1

# 如需单独调试包（构建后位于 android\app\build\outputs\apk\debug\）
# 先按 build-android.ps1 设置 X:、JAVA_HOME、ANDROID_HOME、GRADLE_USER_HOME 等环境，
# 再执行：X:\android\gradlew.bat -p X:\android :app:assembleDebug
```

签名配置在 `android/app/build.gradle.kts` 读取 `.tools/android-keystore/keystore.properties`；keystore 丢失后无法覆盖升级。构建日志在 `.cache/build-android.log`。

已验证：

- release APK 已用 `apksigner` 验证（v2 签名，证书 DN `CN=LanDrop`），`zipalign -c -P 16` 通过，`minSdkVersion=29`、`targetSdkVersion=37`、仅 `arm64-v8a`。
- debug 与 release 都在 MAGICOS/Android 13 手机上安装、启动服务，`/api/health` 返回 `{"status":"ok","version":"2.0.0"}`。
- 用 PC 浏览器经 `adb forward` 打开分享页并创建文件分享；用独立 HTTP 会话下载校验内容；通过管理后台登录、查看任务并关闭服务器。
- 管理后台关闭后：服务停止、通知消失、`files/data/cache` 为空；再次启动可重新运行。
- 应用退到后台 12 秒后服务仍可访问；原生“停止服务”后服务停止、缓存为空。
- release APK 的 logcat 中没有管理密钥日志。

## 5. 尚未验证 / 已知限制

当前测试机是 Android 13（API 33），因此以下项目还没有真实验证，后续优先补：

1. **Android 17 `ACCESS_LOCAL_NETWORK`**：清单声明、SDK 37 条件请求和拒绝时阻止启动的代码已实现，但 API 33 不会走这条路径；需要 Android 17 真机或模拟器确认授权弹窗与拒绝后的入站 TCP 行为。
2. **从另一台设备经局域网访问**：测试时 PC 与手机处于不同网段，PC 无法直连手机的局域网地址。本机 loopback/adb forward 已验证；仍需同一 Wi-Fi/热点下用另一台设备做一次真实下载。
3. **手机浏览器中的文件/文件夹选择**：PC Chrome 的分享页流程已验证，但没有在手机上打开浏览器、调用 SAF 选择器。Chrome/Edge 较新版本支持目录；Honor 自带浏览器需实测。
4. **锁屏/长时间后台/厂商省电**：目前只验证了切后台 12 秒；Honor 的电池优化、应用启动管理、锁屏 Wi-Fi 休眠、热点模式仍需逐项验证。
5. **Android 17 大屏/分屏/旋转**：界面使用 ScrollView + insets，未实测大屏/折叠屏。
6. **服务重启后**旧分享不保留（与 Windows 一致）；地址只在服务启动时枚举，Wi-Fi IP 变化后需重启服务。
7. APK 体积约 23.4 MiB，是复用 Python 运行时的代价；若以后要求明显更小，需要评估 Kotlin/Ktor 重写服务（协议测试已具备）。

## 6. 后续可选工作

- 补 Android 17 真机/模拟器权限与局域网测试；补同网段另一设备下载、手机浏览器 SAF 目录选择、锁屏/热点/厂商保活测试。
- 如果用户需要“不跳浏览器”，再按准备文档 §3.6 做内嵌 WebView 与 SAF/下载适配；当前明确选择系统浏览器以保持 APK 轻量和行为一致。
- 做一次正式分发前检查：固定 applicationId/签名（已固定）、版本号递增、第三方许可、开发者验证（2027 年起）与分发方式。
