@echo off
rem Double-click to remove a TV Converter installed with Install.bat.
title TV Converter uninstall
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\setup.ps1" -Uninstall
pause
