<#
    Build offline installer for Backup Management System (BKISO).
    Output: release\BKISO-Setup-<version>.exe
#>
param(
    [string]$Version = "",
    [string]$DbUrl = "",
    [string]$Notes = "",
    [switch]$Publish,
    [switch]$BothViews
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Definition
Set-Location $root

$parentDir = Split-Path -Parent $root
$defaultVenv = Join-Path $parentDir "venv"
$VenvDir = if ($env:BKISO_BUILDVENV) {
    $env:BKISO_BUILDVENV
} elseif (Test-Path (Join-Path $defaultVenv "Scripts\python.exe")) {
    $defaultVenv
} else {
    "C:\WND\p\buildvenv"
}
$Python = Join-Path $VenvDir "Scripts\python.exe"

if ([string]::IsNullOrWhiteSpace($Version)) {
    if (Test-Path "$root\version.txt") {
        $Version = (Get-Content "$root\version.txt" -Raw).Trim()
    } else {
        $Version = "1.0.0"
    }
} else {
    Set-Content -Path "$root\version.txt" -Value $Version -Encoding ascii
}
Write-Host "==> Building BKISO version $Version" -ForegroundColor Cyan

if (-not (Test-Path $Python)) {
    throw "Python build environment not found at $VenvDir"
}

# Locate Inno Setup compiler (ISCC.exe)
$ISCC = $null
$isccCandidates = @(
    $env:BKISO_ISCC,
    (Join-Path $parentDir "innosetup\ISCC.exe"),
    "D:\WND\innosetup\ISCC.exe",
    "C:\WND\p\innosetup\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
)
foreach ($c in $isccCandidates) {
    if ($c -and (Test-Path $c)) { $ISCC = $c; break }
}
if (-not $ISCC) {
    throw "Inno Setup compiler (ISCC.exe) not found."
}

# Step 0: Ensure app icon exists
if (-not (Test-Path "$root\assets\app.ico")) {
    Write-Host "==> Generating application icon..." -ForegroundColor Cyan
    & $Python "$root\assets\make_icon.py"
}

# Step 1: PyInstaller
Write-Host "==> Running PyInstaller..." -ForegroundColor Cyan
if (Test-Path "$root\build") { Remove-Item "$root\build" -Recurse -Force }
if (Test-Path "$root\dist")  { Remove-Item "$root\dist"  -Recurse -Force }

$piArgs = @(
    "-m", "PyInstaller", "--noconfirm", "--clean",
    "--name", "BKISO", "--windowed",
    "--icon", "assets\app.ico",
    "--add-data", "assets\app.ico;assets",
    "--add-data", "version.txt;.",
    "--add-data", "config.example.json;.",
    "--collect-submodules", "sqlalchemy",
    "--hidden-import", "bcrypt"
)

& $Python -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('psycopg2') else 1)"
if ($LASTEXITCODE -eq 0) {
    Write-Host "    psycopg2 found; PostgreSQL support bundled" -ForegroundColor DarkGray
    $piArgs += @("--hidden-import", "psycopg2", "--hidden-import", "sqlalchemy.dialects.postgresql.psycopg2")
}
& $Python -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('pyodbc') else 1)"
if ($LASTEXITCODE -eq 0) {
    Write-Host "    pyodbc found; SQL Server support bundled" -ForegroundColor DarkGray
    $piArgs += @("--hidden-import", "pyodbc", "--hidden-import", "sqlalchemy.dialects.mssql.pyodbc")
}

$piArgs += "main.py"
& $Python @piArgs
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
if (-not (Test-Path "$root\dist\BKISO\BKISO.exe")) { throw "PyInstaller output missing" }

# Step 1.5: Bake config.json from -DbUrl or deploy.json (gitignored)
$deployUrl = $DbUrl
if ([string]::IsNullOrWhiteSpace($deployUrl) -and (Test-Path "$root\deploy.json")) {
    try { $deployUrl = (Get-Content "$root\deploy.json" -Raw | ConvertFrom-Json).db_url } catch {}
}
if (-not [string]::IsNullOrWhiteSpace($deployUrl)) {
    $cfg = @{ db_url = $deployUrl } | ConvertTo-Json
    Set-Content -Path "$root\dist\BKISO\config.json" -Value $cfg -Encoding utf8
    Write-Host "    config.json baked with server db_url (isolated bkiso schema)" -ForegroundColor DarkGray
} else {
    Write-Host "    no db_url provided; installer ships without config.json" -ForegroundColor Yellow
}

# Step 2: Inno Setup
Write-Host "==> Building installer with Inno Setup..." -ForegroundColor Cyan
& $ISCC "/DMyAppVersion=$Version" "$root\installer.iss"
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }
if ($BothViews) {
    & $ISCC "/DMyAppVersion=$Version" "/DGridView=1" "$root\installer.iss"
    if ($LASTEXITCODE -ne 0) { throw "Grid installer failed" }
}

$out = "$root\release\BKISO-Setup-$Version.exe"
if (Test-Path $out) {
    $size = "{0:N1} MB" -f ((Get-Item $out).Length / 1MB)
    Write-Host ""
    Write-Host "==> Done! Installer ready ($size):" -ForegroundColor Green
    Write-Host "    $out" -ForegroundColor Green
} else {
    throw "Installer file was not produced"
}

if ($Publish -and (-not [string]::IsNullOrWhiteSpace($deployUrl))) {
    Write-Host "==> Publishing release to bkiso.bk_app_releases..." -ForegroundColor Cyan
    $env:PYTHONIOENCODING = "utf-8"
    $pubArgs = @(
        "$root\scripts\publish_release.py",
        "--version", $Version,
        "--installer", $out,
        "--db", $deployUrl
    )
    if (-not [string]::IsNullOrWhiteSpace($Notes)) {
        $pubArgs += @("--notes", $Notes)
    }
    & $Python @pubArgs
    if ($LASTEXITCODE -ne 0) { throw "Publishing release failed" }
}
