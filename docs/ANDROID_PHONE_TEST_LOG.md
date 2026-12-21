# 手机测试操作清单（2026-12-15）

测试设备：HONOR MAA-AN10，Android 13（API 33），MagicOS 7.2.0.172（设备序列号和局域网地址已隐去）。手机已由用户解锁并授权 USB 调试。

> 结论：测试阶段结束后 `com.landrop.host` 已卸载；`/data/local/tmp` 中的临时 APK 已删除；`adb forward` 已移除；通知、服务、授予的运行时权限和应用数据均随卸载/停止清除；adb 服务已停止。没有改动系统设置、开发者选项、其他应用或手机里的文件。之后按用户要求重新安装了最终 release APK 并保留（见 §7）。

## 1. 连接与只读检查

执行的命令及效果：

1. `adb version`、`adb devices -l`
   - 启动了 adb server；手机最初为 `unauthorized`，用户点“允许 USB 调试”后变为 `device`。
2. `adb shell getprop ...`（厂商、型号、Android 版本、API、ABI、安全补丁、系统版本）
   - 结果：HONOR，MAA-AN10，Android 13（API 33），`arm64-v8a`，MagicOS `7.2.0.172`。
3. `adb shell wm size`、`wm density`
   - 结果：1224×2700，密度 530。
4. `adb shell pm list packages com.landrop.host`
   - 测试前未安装。
5. `adb shell ip -4 addr show wlan0`、`ip -4 route`
   - 只读网络信息；确认手机在同一 Wi-Fi 网段。
6. 只读状态检查：`dumpsys power`、`dumpsys window`、`dumpsys notification`、`dumpsys activity services`、`dumpsys package`、`logcat -d`、`settings list global/secure`、`run-as com.landrop.host ls files/data/cache`、`ls /data/local/tmp`。
   - 用于确认熄灭/锁屏状态、前台服务、通知、权限、缓存与清理结果；没有写入这些数据。

## 2. 安装/卸载

1. `adb install -r app-debug.apk`
   - 失败：`INSTALL_FAILED_ABORTED: User rejected permissions`；手机没有弹窗，包未安装。
   - 当时还执行过一次 `pm grant ... POST_NOTIFICATIONS`（包尚未安装，无实际效果）。
2. `adb push app-debug.apk /data/local/tmp/landrop-debug.apk`
   `adb shell pm install -r /data/local/tmp/landrop-debug.apk`
   `adb shell rm -f /data/local/tmp/landrop-debug.apk`
   - 安装 debug 包成功；临时 APK 随后删除。
3. `adb shell pm grant com.landrop.host android.permission.POST_NOTIFICATIONS`
   - 仅为测试授予通知运行时权限；随卸载清除。
4. `adb uninstall com.landrop.host`
   - 卸载 debug 包（会删除应用数据）。
5. `adb push app-release.apk /data/local/tmp/landrop-release.apk`
   `adb shell pm install -r /data/local/tmp/landrop-release.apk`
   `adb shell rm -f /data/local/tmp/landrop-release.apk`
   - 安装 release 包成功；临时 APK 随后删除。
6. 对 release 同样 `pm grant POST_NOTIFICATIONS`，测试结束后 `adb uninstall com.landrop.host`。
   - 测试清理时包列表为空，服务记录为空。

## 3. 界面/服务操作

通过 adb 输入和启动 Activity（均为测试操作）：

1. `adb shell am start -n com.landrop.host/.MainActivity`，启动应用控制面板。
2. `adb shell input tap 612 1010`，点击“启动服务”（共三轮：debug 首轮、debug 关闭后重启、release 首轮）。
3. `adb shell input keyevent KEYCODE_HOME`，把应用切到后台；12 秒后确认服务仍可访问，再用 `am start` 回到面板。
4. `adb shell input tap 612 1837`，点击“停止服务”（debug 与 release 各一次）。
5. 测试期间通过 `adb forward tcp:8787 tcp:8787` 让 PC 访问手机服务；结束后 `adb forward --remove tcp:8787`。
6. 通过 `adb exec-out screencap -p` 读取屏幕截图到工作区（没有在手机里生成文件）。
7. 测试分享：
   - `smoke.txt`（内容 `hello from the Android host`）的 API 分享（首次脚本留下过一个未完成草稿，均随服务关闭清理）；
   - `ui-smoke.txt`（内容 `hello from the phone browser UI`）的浏览器 UI 分享；
   - 这些分享及缓存都在应用 `files/data/cache` 中，服务停止/卸载后删除（已用 `run-as` 查看 cache 为空）。
8. 管理后台由 PC 浏览器经 `adb forward` 打开并点击“关闭服务器并退出”，触发手机服务停止；随后原生再启动/停止一轮验证重启与正常清理。

没有在手机上打开浏览器、打开网页或选择手机文件；浏览器 UI 流程是在 PC 上通过 adb forward 访问手机服务完成的。

## 4. 测试阶段清理确认（随后重新安装，见 §7）

- `adb shell pm list packages com.landrop.host`：空。
- `adb shell dumpsys activity services com.landrop.host`：无 ServiceRecord。
- `adb shell run-as com.landrop.host ls -la files/data/cache`（卸载前检查）：空；卸载后应用数据整体删除。
- `adb shell 'ls -la /data/local/tmp | grep -i landrop'`：无输出。
- `adb shell dumpsys notification --noredact`：服务停止后无本应用通知。
- `adb forward --remove tcp:8787` 已执行；`adb kill-server` 已执行（测试开始时由我们启动的 adb server 已停止）。

## 5. 没有做的事

- 没有修改任何系统设置、开发者选项或 USB 安装确认开关（手机原有的“指针位置”开发者选项也未改动；截图顶部红色坐标条是手机已有设置，不是 APK 的 UI）。
- 没有安装其他应用、没有卸载/修改其他应用、没有读取联系人/短信/照片/共享存储文件。
- 没有清除系统 logcat（避免删除手机其他日志）；debug 测试期间 logcat 里出现过临时管理密钥和本机地址，服务停止后密钥即失效，系统会按自己的策略轮转日志。
- 没有修改 Wi-Fi、热点、电池优化白名单或任何网络设置。
- 测试 APK 不留在 `/data/local/tmp`；测试阶段结束时手机已没有本应用（随后按用户要求安装最终版）。

## 6. 未完成的真机项

- 手机是 Android 13，无法验证 Android 17 的 `ACCESS_LOCAL_NETWORK` 运行时权限。
- 测试时 PC 和手机不在同一网段，未能从另一台设备经局域网直连手机；手机服务只通过 `adb forward` 从 PC 验证。
- 未在手机屏幕上使用浏览器真实选择文件和文件夹；未做长时间锁屏、热点和 Honor 电池策略测试。

## 7. 后续安装（按用户要求）

测试结束后用户要求把应用装回手机供自己试用：

1. `adb push dist/LanDrop-Android-2.0.0.apk /data/local/tmp/landrop-release.apk`
2. `adb shell pm install -r /data/local/tmp/landrop-release.apk` → `Success`
3. `adb shell rm -f /data/local/tmp/landrop-release.apk`
4. 确认 `com.landrop.host` 已安装：`versionCode=1`、`versionName=2.0.0`、`minSdk=29`、`targetSdk=37`。
5. 未自动启动应用，也未授予通知/本地网络权限；用户首次打开时自行授权。adb server 随后停止。

当前手机保留 **release APK 2.0.0**；未留下临时 APK。

## 8. 2026-12-21：2.1.0 手机主机 SAF 文件夹选择

设备/环境同上：HONOR MAA-AN10，Android 13 / MagicOS 7.2，Chrome 107，adb 连接。`dist/LanDrop-Android-2.1.0.apk`（versionCode 2）用 `adb install -r` 覆盖 2.0.0，保留应用数据。

1. 启动服务后 `/api/health` 返回 `{"status":"ok","version":"2.1.0"}`；手机 Chrome 打开 `http://127.0.0.1:8787/`，`/api/state` 带 `localClient: true`、`host.platform: android`，页面出现 Android 主机专属提示。
2. 点「选择文件夹」：页面先显示等待弹窗（`#folderWaitDialog`）；随后直接弹出系统文件夹选择器（`ACTION_OPEN_DOCUMENT_TREE`，包 `com.android.documentsui/.picker.PickActivity`），本次不需要通知兜底。
3. 进入 Download → ldtest → 底部「使用这个文件夹」（蓝色可点）→ 弹窗“要允许局域快传访问 ldtest 中的文件吗？”→ 允许。
4. 约 1 秒后分享创建成功：`我分享的` 里出现 `ldtest.zip`（5 个文件、520 KB、主机打包、未压缩）。目录含 `a.txt`、`c.txt`、`pic.png`、`sub/b.txt`、`sub/pic2.png`，子目录被递归包含。ZIP 内容与原始文件一致。
5. 选择完成后系统回到的是 LanDrop 主界面（不是 Chrome）；切回 Chrome 即可看到结果（页面本身已收到响应并更新）。这一点已写进页面等待弹窗文案与文档。
6. 验证收尾：删除手机上的测试目录 `/sdcard/Download/ldtest` 与临时 UI dump/截图，`adb forward` 已移除，未卸载应用（保留 2.1.0 release 供用户使用）。
