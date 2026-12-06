@echo off
rem Double-click to install TV Converter from this folder (no admin rights needed).
title TV Converter setup
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\setup.ps1"
if errorlevel 1 (echo.& echo Setup failed. See the message above.) else (echo.& echo You can close this window.)
pause
