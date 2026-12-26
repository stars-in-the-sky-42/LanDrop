# 项目约定（必须遵守）

本文件记录用户为本工作区（`D:\Tool\局域网文件传输`）设定的硬性约定。后续所有开发、下载、构建和运行都必须遵守。

> 公开仓库说明：本文是作者本地工作区的开发约定，其中出现的 `D:\Programming\...`、`.tools` 等路径可按自己的机器环境调整；核心原则是工具链、缓存和构建产物都放在工作区内，不依赖系统全局安装。

## 1. 一切产物留在工作区内

- 所有下载内容（安装包、压缩包、依赖源码、浏览器、运行时等）、新建环境、缓存、日志、临时文件，全部放在本工作区内，不得写入工作区以外的位置。
- 下载目录使用 `.cache\downloads\`，依赖与工具使用 `.tools\`，Python 虚拟环境使用 `.venv\`，运行数据使用 `data\` 或 `.cache\`。
- 安装依赖时显式把缓存重定向到工作区内：
  - pip：`PIP_CACHE_DIR=<工作区>\.cache\pip`
  - npm/pnpm（如使用）：`npm_config_cache=<工作区>\.cache\npm`、`PNPM_HOME=<工作区>\.tools\pnpm`
  - NuGet/.NET（如使用）：`NUGET_PACKAGES=<工作区>\.tools\nuget-packages`、`DOTNET_CLI_HOME=<工作区>\.tools\dotnet-home`
- 不修改系统环境变量、不向系统目录安装软件、不使用全局安装（如 `pip install` 不带虚拟环境、`npm install -g`）。

## 2. Python 解释器与虚拟环境

- 唯一允许用来创建虚拟环境的基础解释器：`D:\Programming\python\314\python.exe`（Python 3.14）。
- 不直接使用本机/全局 Python 环境运行项目代码或安装项目依赖；所有项目 Python 操作必须通过工作区内的虚拟环境：
  - 虚拟环境路径：`D:\Tool\局域网文件传输\.venv`
  - 解释器：`D:\Tool\局域网文件传输\.venv\Scripts\python.exe`
  - 安装依赖：`.venv\Scripts\python.exe -m pip install ...`
- 仅允许在创建虚拟环境这一步调用基础解释器（`D:\Programming\python\314\python.exe -m venv .venv`），以及在没有虚拟环境可用时重新创建它。
- 优先使用标准库；确需第三方包时先在工作区内安装并固定版本。

## 3. .NET 环境

- 本机没有安装用户可用的 .NET SDK，不得依赖本机全局 .NET 环境。
- 如项目确实需要 .NET，必须把 SDK、运行时、NuGet 缓存和所有相关文件安装/保存在工作区内（建议 `.tools\dotnet\`），并在项目脚本中显式使用工作区内的路径。
- 在标准库/Python 方案能够满足需求时，不引入 .NET 依赖。

## 4. 执行前自检

- 执行安装、构建、测试前，先确认命令的输出路径和缓存路径位于当前工作区内。
- 发现工具默认会写到工作区外时，先通过参数或环境变量重定向，再执行。

## 5. 项目基线与文档入口

- 当前版本：`LanDrop 2.1.1`。Windows 主机版（`LanDrop.exe`）与 Android 主机 APK（`dist\LanDrop-Android-2.1.1.apk`，包名 `com.landrop.host`，`arm64-v8a`，Android 10+，versionCode 3）均已实现。2.1.0 起 Android 主机本机浏览器点「选择文件夹」会调起系统 SAF 目录选择器并递归导入（见 `docs/ANDROID_HOST.md`）；Android 版在 Android 13 真机做过基础验证，Android 17 本地网络权限、同网段另一设备、长时间锁屏/保活等仍未验证，不要把“已实现”写成“全部验证通过”。
- 构建链：**Nuitka 4.4.3 + 本机 MSVC**（`D:\Programming\Microsoft Visual Studio\VS2026`，`--msvc=latest`），已放弃 PyInstaller；不要重新引入 PyInstaller。
- 接手开发前先读 `docs/ARCHITECTURE.md`（代码结构、缓存账务、API、前端状态、易踩坑）；用户规则看 `README.md`，决策依据看 `docs/方案调研.md`。改规则/接口时同步更新对应文档，避免三处重复或矛盾。
- Android 开发前读 `docs/ANDROID_HOST.md`（实现/构建/验证）与 `docs/ANDROID_HOST_PREP.md`（调研与决策依据）；真机测试记录见 `docs/ANDROID_PHONE_TEST_LOG.md`。Android 工具链在 `.tools/`（JDK 17、Android SDK 37、Gradle 9.6），构建缓存写入 `.cache/`，用 `.\build-android.ps1` 构建（脚本会建立 `X:` ASCII 盘符视图处理中文路径）。release keystore 在 `.tools/android-keystore/`，丢失将无法覆盖升级，不要删除或外传。
- 改 `server.py`、`web/` 时 Windows 与 Android 两个主机都要同步构建/验证：`.\build.ps1` 与 `.\build-android.ps1`；Android APK 复用同一份根目录源码，不含第二份副本。
- 提交前至少运行：
  - `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`
  - `.\.venv\Scripts\python.exe tests\e2e_ui.py`
  - 如果改了 `server.py`、`web/` 或图标，运行 `.\build.ps1` 重新生成 `LanDrop.exe`，并验证打包后的管理后台“关闭服务器并退出”能清理缓存并结束进程。
  - 如果改了 Android 工程、`server.py`、`web/` 或图标，运行 `.\build-android.ps1` 重新生成签名 APK；涉及服务/权限/网页的改动需在真机（或 Android 17 模拟器）上复测启动、浏览器访问、停止清理和 `docs/ANDROID_HOST.md` 中列出的已知限制项。
