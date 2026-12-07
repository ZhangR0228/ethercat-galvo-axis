@echo off
setlocal
if exist "%~dp0release\IFOV_4slave_Console.exe" (
    start "" "%~dp0release\IFOV_4slave_Console.exe" %*
    exit /b
)
if exist "%~dp0release\IFOV_4slave_Production_Direct.exe" (
    start "" "%~dp0release\IFOV_4slave_Production_Direct.exe" %*
    exit /b
)
set "IFOV_DESKTOP_PYTHON=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if exist "%IFOV_DESKTOP_PYTHON%" (
    "%IFOV_DESKTOP_PYTHON%" "%~dp0console.py" %*
) else (
    py -3 "%~dp0console.py" %*
)
if errorlevel 1 pause
