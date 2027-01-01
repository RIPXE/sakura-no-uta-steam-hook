@echo off
chcp 65001 >nul
title Sakura no Uta hook bridge
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_bridge.ps1" %*
set "rc=%ERRORLEVEL%"
echo.
if "%rc%"=="0" echo Done. You can close this window.
if not "%rc%"=="0" echo Bridge failed (exit code %rc%). See the messages above.
pause
exit /b %rc%
