# Build the Windows host executable with Nuitka (MSVC toolchain).
# PyInstaller is intentionally not used.
$ErrorActionPreference = 'Continue'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$VenvPython = Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path $VenvPython)) {
    Write-Host 'Creating workspace virtual environment...'
    & 'D:\Programming\python\314\python.exe' -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Could not create .venv' }
}

# Keep every cache, build artifact and temporary file inside this workspace.
$env:TEMP = Join-Path $Root '.cache\tmp'
$env:TMP = $env:TEMP
$env:PIP_CACHE_DIR = Join-Path $Root '.cache\pip'
$env:PYTHONPYCACHEPREFIX = Join-Path $Root '.cache\pycache'
$env:PYTHONUTF8 = '1'
foreach ($dir in @($env:TEMP, $env:PIP_CACHE_DIR, $env:PYTHONPYCACHEPREFIX)) {
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
}

& $VenvPython -c "import nuitka" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host 'Installing build tools into .venv...'
    & $VenvPython -m pip install -r requirements-dev.txt *> (Join-Path $Root '.cache\build-pip.log')
    if ($LASTEXITCODE -ne 0) { throw 'Could not install build requirements' }
}

if (-not (Test-Path 'web\assets\icon.ico')) {
    Write-Host 'Generating app icon...'
    & $VenvPython tools\make_icon.py
    if ($LASTEXITCODE -ne 0) { throw 'Could not generate icon' }
}

foreach ($old in @('dist\LanDrop.exe', 'LanDrop.exe', 'server.build', 'server.dist', 'server.onefile-build')) {
    if (Test-Path $old) { Remove-Item -LiteralPath $old -Recurse -Force -ErrorAction SilentlyContinue }
}

Write-Host 'Compiling with Nuitka. The first MSVC build can take several minutes...'
$IconPath = Join-Path $Root 'web\assets\icon.ico'
$WebDataPath = (Join-Path $Root 'web') + '=web'
$BuildLog = Join-Path $Root '.cache\build-nuitka.log'
$NuitkaArgs = @(
    '-m', 'nuitka',
    '--onefile',
    '--msvc=latest',
    '--assume-yes-for-downloads',
    '--output-dir=dist',
    '--output-filename=LanDrop.exe',
    "--include-data-dir=$WebDataPath",
    "--windows-icon-from-ico=$IconPath",
    '--onefile-tempdir-spec={PROGRAM_DIR}/.cache/landrop-runtime',
    '--product-name=LanDrop',
    '--file-description=LanDrop - local network temporary file sharing',
    '--file-version=2.0.0.0',
    '--product-version=2.0.0.0',
    '--remove-output',
    'server.py'
)
& $VenvPython @NuitkaArgs *> $BuildLog
$buildCode = $LASTEXITCODE
if ($buildCode -ne 0) {
    Get-Content $BuildLog -Tail 40
    throw 'Nuitka build failed'
}
if (-not (Test-Path 'dist\LanDrop.exe')) { throw 'dist\LanDrop.exe was not created' }

Copy-Item 'dist\LanDrop.exe' '.\LanDrop.exe' -Force
$hash = (Get-FileHash '.\LanDrop.exe' -Algorithm SHA256).Hash
$size = [math]::Round((Get-Item '.\LanDrop.exe').Length / 1MB, 1)
Write-Host ''
Write-Host "Built .\LanDrop.exe with Nuitka ($size MB)"
Write-Host "SHA256 $hash"
