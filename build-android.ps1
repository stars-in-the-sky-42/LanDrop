# Build the Android host APK with the workspace-local JDK, Android SDK and
# Gradle toolchain.  No global Java/SDK installation is used.
$ErrorActionPreference = 'Continue'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$Jdk = Join-Path $Root '.tools\jdk-17'
$Sdk = Join-Path $Root '.tools\android-sdk'
$GradleHome = Join-Path $Root '.cache\gradle'
$AndroidUserHome = Join-Path $Root '.cache\android-user-home'
$TempDir = Join-Path $Root '.cache\tmp'
$PipCache = Join-Path $Root '.cache\pip'
$Keystore = Join-Path $Root '.tools\android-keystore\landrop-release.jks'
$KeystoreProps = Join-Path $Root '.tools\android-keystore\keystore.properties'

foreach ($path in @('.tools\jdk-17', '.tools\android-sdk',
        '.venv\Scripts\python.exe', 'android\gradlew.bat')) {
    if (-not (Test-Path (Join-Path $Root $path))) {
        throw "Missing Android build prerequisite: $path"
    }
}
if (-not (Test-Path $Keystore) -or -not (Test-Path $KeystoreProps)) {
    throw 'Missing release keystore. See docs/ANDROID_HOST.md for the signing setup.'
}
foreach ($dir in @($GradleHome, $AndroidUserHome, $TempDir, $PipCache)) {
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
}

# Windows AAPT2 and the Python build environment dislike the Chinese workspace
# path.  Build through an ASCII subst drive whose target is still this workspace.
$Drive = 'X:'
$CreatedMapping = $false
if (-not (Test-Path "$Drive\")) {
    subst $Drive $Root
    if ($LASTEXITCODE -ne 0) { throw 'Could not create ASCII drive mapping' }
    $CreatedMapping = $true
}

$env:JAVA_HOME = "$Drive\.tools\jdk-17"
$env:ANDROID_HOME = "$Drive\.tools\android-sdk"
$env:ANDROID_SDK_ROOT = $env:ANDROID_HOME
$env:ANDROID_USER_HOME = "$Drive\.cache\android-user-home"
$env:GRADLE_USER_HOME = "$Drive\.cache\gradle"
$env:TEMP = "$Drive\.cache\tmp"
$env:TMP = $env:TEMP
$env:PIP_CACHE_DIR = "$Drive\.cache\pip"

$BuildLog = Join-Path $Root '.cache\build-android.log'
try {
    & "$Drive\android\gradlew.bat" -p "$Drive\android" --no-daemon --console=plain :app:assembleRelease *> $BuildLog
    $buildCode = $LASTEXITCODE
    if ($buildCode -ne 0) {
        Get-Content $BuildLog -Tail 80
        throw "Android build failed (exit $buildCode)"
    }
} finally {
    if ($CreatedMapping) {
        subst $Drive /D | Out-Null
    }
}

$ReleaseApk = Join-Path $Root 'android\app\build\outputs\apk\release\app-release.apk'
if (-not (Test-Path $ReleaseApk)) { throw 'app-release.apk was not created' }

$versionLine = Select-String -Path (Join-Path $Root 'server.py') -Pattern '^VERSION\s*=\s*"([^"]+)"' | Select-Object -First 1
$version = if ($versionLine) { $versionLine.Matches[0].Groups[1].Value } else { 'dev' }
$Dist = Join-Path $Root 'dist'
New-Item -ItemType Directory -Force -Path $Dist | Out-Null
$OutApk = Join-Path $Dist "LanDrop-Android-$version.apk"
Copy-Item -LiteralPath $ReleaseApk -Destination $OutApk -Force

$hash = (Get-FileHash $OutApk -Algorithm SHA256).Hash
$size = [math]::Round((Get-Item $OutApk).Length / 1MB, 1)
Write-Host ''
Write-Host "Built $OutApk ($size MiB)"
Write-Host "SHA256 $hash"
