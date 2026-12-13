@echo off
chcp 65001 >nul
title SARI
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0BASLAT.ps1" %*
if errorlevel 1 (
    echo.
    echo SARI beklenmedik sekilde kapandi.
    pause
)
