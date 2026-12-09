@echo off
chcp 65001 >nul 2>&1
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set PYTHONUNBUFFERED=1
setlocal enabledelayedexpansion

set "SCRIPT_DIR=%~dp0"
cd /d "%SCRIPT_DIR%"

set "PY_CMD="
if exist "%SCRIPT_DIR%.venv\Scripts\python.exe" (
    set "PY_CMD=%SCRIPT_DIR%.venv\Scripts\python.exe"
) else (
    for %%P in (
        "%LocalAppData%\Programs\Python\Python313\python.exe"
        "%LocalAppData%\Programs\Python\Python312\python.exe"
        "%LocalAppData%\Programs\Python\Python311\python.exe"
        "%LocalAppData%\Programs\Python\Python310\python.exe"
        "C:\Program Files\Python313\python.exe"
        "C:\Program Files\Python312\python.exe"
        "C:\Program Files\Python311\python.exe"
        "C:\Program Files\Python310\python.exe"
    ) do (
        if "!PY_CMD!"=="" if exist %%P set "PY_CMD=%%~P"
    )
    if "!PY_CMD!"=="" (
        py -3 -c "import sys" >nul 2>&1
        if !errorlevel! equ 0 (
            for /f "delims=" %%I in ('py -3 -c "import sys; print(sys.executable)" 2^>nul') do set "PY_CMD=%%I"
        )
    )
    if "!PY_CMD!"=="" (
        for /f "delims=" %%I in ('where python 2^>nul') do (
            if "!PY_CMD!"=="" (
                echo "%%I" | findstr /I "WindowsApps" >nul
                if !errorlevel! neq 0 set "PY_CMD=%%I"
            )
        )
    )
)

if "!PY_CMD!"=="" (
    echo [ERROR] Python environment not found. Please run install-instagram.bat first.
    exit /b 1
)

"!PY_CMD%" "%SCRIPT_DIR%cli.py" %*
exit /b !errorlevel!
