@echo off
chcp 65001 >nul
rem ERHAN AI — tek tikla baslat. Ilk acilista kurulumu kendisi yapar.
rem Ek bayrak: RUN.bat --agent-selftest  (bilgisayar kontrol motoru tanisi)
call "%~dp0BASLAT.bat" %*
