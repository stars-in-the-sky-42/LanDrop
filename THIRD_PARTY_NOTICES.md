# Third-Party Notices

## qrcode-generator

- Project: https://github.com/kazuhikoarase/qrcode-generator
- Version: 1.4.4
- File: `web/assets/qrcode.js`
- License: MIT

```text
Copyright (c) 2009 Kazuhiko Arase

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

The QR Code mark is a registered trademark of DENSO WAVE INCORPORATED.

## client-zip

- Project: https://github.com/Touffy/client-zip
- Version: 2.6.0
- File: `web/assets/client-zip.js`
- License: MIT (declared in the package metadata: `"license": "MIT"`, author David Junger)

```text
Copyright (c) David Junger

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Nuitka

- Project: https://nuitka.net/
- Version: 4.4.3
- License: Apache License 2.0 (standard edition)
- Use: build-time compiler only; used to produce `LanDrop.exe`. PyInstaller is
  no longer used by this project.

## Android APK runtime

The Android host APK (`dist/LanDrop-Android-2.0.0.apk`) bundles the following
runtime components in addition to the project's own code:

- **Chaquopy 17.2.0** — Python SDK for Android, MIT License.
  Project: <https://github.com/chaquo/chaquopy>. Copyright (c) 2017-2025
  Chaquo Ltd and contributors.

  ```text
  Permission is hereby granted, free of charge, to any person obtaining a copy
  of this software and associated documentation files (the "Software"), to deal
  in the Software without restriction, including without limitation the rights
  to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
  copies of the Software, and to permit persons to whom the Software is
  furnished to do so, subject to the following conditions:

  The above copyright notice and this permission notice shall be included in
  all copies or substantial portions of the Software.

  THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
  IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
  FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
  AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
  LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
  OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
  THE SOFTWARE.
  ```

- **CPython 3.14.8** (bundled by Chaquopy) — Python Software Foundation License
  Version 2. License: <https://docs.python.org/3.14/license.html>.
- **OpenSSL** (bundled by Chaquopy as `libcrypto`/`libssl`) — Apache License 2.0.
  Project: <https://www.openssl.org/>.
- **SQLite** (bundled by Chaquopy) — public domain. Project:
  <https://www.sqlite.org/copyright.html>.
- **certifi CA bundle** (bundled by Chaquopy as `cacert.pem`) — Mozilla Public
  License 2.0. Project: <https://github.com/certifi/python-certifi>.
- **Kotlin standard library 2.2.10** (brought in by the Android Gradle Plugin
  even though this app has no Kotlin sources) — Apache License 2.0. Project:
  <https://kotlinlang.org/>.
- **ZXing core 3.5.3** — Apache License 2.0; used for the control-panel QR code.
  Project: <https://github.com/zxing/zxing>.

The Android APK does not bundle Compose, AndroidX, Google Play services, or the
Android SDK.

## Build and test tools (not part of the runtime)

- Playwright 1.66.0 — Apache-2.0. Used only for automated browser tests.
- Android Gradle Plugin 9.5.0, Gradle 9.6.0, Android SDK Platform 37.0,
  Build-Tools 37.0.0 and Microsoft Build of OpenJDK 17 — build-time tools only;
  they are not included in the APK.

All other application code, UI, and artwork in this workspace were created for
this project.
