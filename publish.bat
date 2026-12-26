@echo off
REM ============================================================
REM   Publish the latest built installer to all users
REM   (they get an in-app update notification).
REM   Run build.bat first.
REM ============================================================
setlocal
cd /d "%~dp0"
chcp 65001 >nul

set "PY=%~dp0..\venv\Scripts\python.exe"
if not exist "%PY%" set "PY=C:\WND\p\buildvenv\Scripts\python.exe"
if defined BKISO_BUILDVENV set "PY=%BKISO_BUILDVENV%\Scripts\python.exe"

set /p VERSION=<version.txt
echo Publishing version %VERSION% ...
"%PY%" "%~dp0scripts\publish_release.py" --prompt-notes
if errorlevel 1 (
    echo Publishing failed.
    pause
    exit /b 1
)

echo.
pause
endlocal
