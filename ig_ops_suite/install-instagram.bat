@echo off
chcp 65001 >nul 2>&1
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set PYTHONUNBUFFERED=1
setlocal enabledelayedexpansion

set "SCRIPT_DIR=%~dp0"
cd /d "%SCRIPT_DIR%"
title Kestrel Instagram Suite - Installer

echo ==================================================================
echo   KESTREL INSTAGRAM SUITE - WINDOWS INSTALLER
echo ==================================================================
echo Folder: %SCRIPT_DIR%
echo.

echo "%SCRIPT_DIR%" | findstr /I "OneDrive" >nul
if !errorlevel! equ 0 (
    echo [NOTE] Running inside OneDrive folder. If setup feels slow or files lock,
    echo        move Kestrel Ops_Instagram_Suite to C:\Kestrel Ops_Instagram_Suite or Desktop.
    echo.
)

set "PY_CMD="

REM 1. Check already-installed .venv first
if exist "%SCRIPT_DIR%.venv\Scripts\python.exe" (
    "%SCRIPT_DIR%.venv\Scripts\python.exe" -c "import sys; raise SystemExit(0 if sys.version_info >= (3,9) else 1)" >nul 2>&1
    if !errorlevel! equ 0 set "PY_CMD=%SCRIPT_DIR%.venv\Scripts\python.exe"
)

REM 2. Check standard Python locations (avoids Microsoft Store WindowsApps stub)
if "!PY_CMD!"=="" (
    for %%P in (
        "%LocalAppData%\Programs\Python\Python313\python.exe"
        "%LocalAppData%\Programs\Python\Python312\python.exe"
        "%LocalAppData%\Programs\Python\Python311\python.exe"
        "%LocalAppData%\Programs\Python\Python310\python.exe"
        "%LocalAppData%\Programs\Python\Python39\python.exe"
        "C:\Program Files\Python313\python.exe"
        "C:\Program Files\Python312\python.exe"
        "C:\Program Files\Python311\python.exe"
        "C:\Program Files\Python310\python.exe"
    ) do (
        if "!PY_CMD!"=="" if exist %%P (
            %%P -c "import sys; raise SystemExit(0 if sys.version_info >= (3,9) else 1)" >nul 2>&1
            if !errorlevel! equ 0 set "PY_CMD=%%~P"
        )
    )
)

REM 3. Check py launcher or python on PATH and verify it is NOT the Store stub
if "!PY_CMD!"=="" (
    py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3,9) else 1)" >nul 2>&1
    if !errorlevel! equ 0 (
        for /f "delims=" %%I in ('py -3 -c "import sys; print(sys.executable)" 2^>nul') do set "PY_CMD=%%I"
    )
)

if "!PY_CMD!"=="" (
    for /f "delims=" %%I in ('where python 2^>nul') do (
        if "!PY_CMD!"=="" (
            echo "%%I" | findstr /I "WindowsApps" >nul
            if !errorlevel! neq 0 (
                "%%I" -c "import sys; raise SystemExit(0 if sys.version_info >= (3,9) else 1)" >nul 2>&1
                if !errorlevel! equ 0 set "PY_CMD=%%I"
            )
        )
    )
)

REM 4. Auto-install official Python 3.11.8 if missing
if "!PY_CMD!"=="" (
    echo [!] Python 3.9+ was not found on this Windows PC.
    echo [*] Automatically downloading and installing Python 3.11.8 ^(no admin required^)...
    echo     Please wait 1-2 minutes...
    powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri 'https://www.python.org/ftp/python/3.11.8/python-3.11.8-amd64.exe' -OutFile '%TEMP%\kestrel_py311.exe'; Start-Process -FilePath '%TEMP%\kestrel_py311.exe' -ArgumentList '/quiet InstallAllUsers=0 PrependPath=1 Include_pip=1 Include_test=0' -Wait; Remove-Item -ErrorAction SilentlyContinue '%TEMP%\kestrel_py311.exe'"

    if exist "%LocalAppData%\Programs\Python\Python311\python.exe" (
        set "PY_CMD=%LocalAppData%\Programs\Python\Python311\python.exe"
    ) else if exist "C:\Program Files\Python311\python.exe" (
        set "PY_CMD=C:\Program Files\Python311\python.exe"
    )
)

if "!PY_CMD!"=="" (
    echo.
    echo [ERROR] Python 3.9+ could not be installed automatically.
    echo Please download Python 3.11 from https://www.python.org/downloads/
    echo IMPORTANT: Check "Add python.exe to PATH" during setup.
    echo.
    pause
    exit /b 1
)

echo [+] Using Python: !PY_CMD!
"!PY_CMD%" --version
echo.

set "NO_PAUSE=0"
if /I "%~1"=="--no-pause" set "NO_PAUSE=1"

"!PY_CMD%" "%SCRIPT_DIR%installer.py"
set "INST_ERR=!errorlevel!"

echo.
if !INST_ERR! neq 0 (
    echo [ERROR] Installer finished with code !INST_ERR!.
    pause
    exit /b !INST_ERR!
)

if "!NO_PAUSE!"=="0" (
    echo Press any key to close this installer window...
    pause >nul
)
exit /b 0
