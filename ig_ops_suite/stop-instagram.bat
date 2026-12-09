@echo off
chcp 65001 >nul 2>&1
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
setlocal
set "SCRIPT_DIR=%~dp0"
cd /d "%SCRIPT_DIR%"
echo =================================================================
echo   STOPPING INSTAGRAM SUITE (WINDOWS)
echo =================================================================

call "%SCRIPT_DIR%instagram.bat" stop %*
echo.
timeout /t 3 >nul 2>nul || pause
