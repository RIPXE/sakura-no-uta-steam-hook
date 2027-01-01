@echo off
chcp 65001 >nul
title Sakura no Uta hook bridge
set "nopause="
for %%A in (%*) do if /i "%%~A"=="-NoPause" set "nopause=1"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_bridge.ps1" %*
set "rc=%ERRORLEVEL%"
echo.
if "%rc%"=="0" echo Done. You can close this window.
if not "%rc%"=="0" echo Bridge failed (exit code %rc%). See the messages above.
if not "%rc%"=="0" if not defined nopause pause
exit /b %rc%
