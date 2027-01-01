@echo off
chcp 65001 >nul
title Sakura no Uta hook bridge
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_bridge.ps1" %*
echo.
echo Done. You can close this window.
pause
