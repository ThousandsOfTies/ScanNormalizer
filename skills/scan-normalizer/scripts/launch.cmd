@echo off
setlocal EnableExtensions DisableDelayedExpansion
rem Keep the system PATH, Python and PowerShell execution policy unchanged.
if not defined SCAN_NORMALIZER_HOME set "SCAN_NORMALIZER_HOME=%USERPROFILE%\.cache\scan-normalizer"
set "runtime=%SCAN_NORMALIZER_HOME%\python"
set "runner=%~dp0bootstrap.py"
set "python="
for /d %%D in ("%runtime%\cpython-3.11.*") do if exist "%%~fD\python.exe" set "python=%%~fD\python.exe"
if defined python goto run

rem Avoid launching the Microsoft Store's placeholder python.exe.
for /f "delims=" %%P in ('%SystemRoot%\System32\where.exe $PATH:python.exe 2^>nul ^| %SystemRoot%\System32\findstr.exe /i /v /c:"\WindowsApps"') do (
    "%%P" -I -c "import sys, ensurepip, venv; sys.exit(sys.version_info[:2] != (3,11))" >nul 2>nul
    if not errorlevel 1 (
        set "python=%%P"
        goto run
    )
)

set "arch=%PROCESSOR_ARCHITECTURE%"
if defined PROCESSOR_ARCHITEW6432 set "arch=%PROCESSOR_ARCHITEW6432%"
if /i "%arch%"=="AMD64" (
    set "target=x86_64"
    set "expected=4599e5fcab7f4eb1c1524c2ead0a95f825971b5d32015cdc22477193b4b7e27f"
) else if /i "%arch%"=="ARM64" (
    set "target=aarch64"
    set "expected=8499027486706f43a068b484e8ff22cc2eafe84d9207da46de848832544ff404"
) else (
    echo ScanNormalizer: install 64-bit Python 3.11 with venv and retry. 1>&2
    exit /b 2
)
echo ScanNormalizer: downloading verified uv and private Python 3.11... 1>&2
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -Command ^
    "$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue';" ^
    "$tmp=[IO.Path]::GetTempPath(); $dir=Join-Path $tmp ('sn-uv-'+[guid]::NewGuid().ToString('N'));" ^
    "[void][IO.Directory]::CreateDirectory($dir); try {" ^
    "$zip=Join-Path $dir 'uv.zip'; $url='https://github.com/astral-sh/uv/releases/download/0.14.0/uv-'+$env:target+'-pc-windows-msvc.zip';" ^
    "Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $zip;" ^
    "$hash=[BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([IO.File]::ReadAllBytes($zip))).Replace('-','');" ^
    "if($hash -ne $env:expected){throw 'uv SHA-256 mismatch'};" ^
    "Add-Type -AssemblyName System.IO.Compression.FileSystem; [IO.Compression.ZipFile]::ExtractToDirectory($zip,$dir);" ^
    "& (Join-Path $dir 'uv.exe') --no-config python install --no-bin --no-registry --install-dir $env:runtime 3.11;" ^
    "if($LASTEXITCODE -ne 0){throw 'Python download failed'}" ^
    "} finally { if((Split-Path $dir -Parent) -eq $tmp.TrimEnd('\') -and (Split-Path $dir -Leaf) -match '^sn-uv-[a-f0-9]{32}$'){Remove-Item -LiteralPath $dir -Recurse -Force} }"
if errorlevel 1 exit /b 2
for /d %%D in ("%runtime%\cpython-3.11.*") do if exist "%%~fD\python.exe" set "python=%%~fD\python.exe"
if not defined python (
    echo ScanNormalizer: private Python 3.11 not found. 1>&2
    exit /b 2
)
:run
"%python%" -I -B -X utf8 "%runner%" %*
exit /b %errorlevel%
