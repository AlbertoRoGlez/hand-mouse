@echo off
title Hand Mouse
rem Extra options can be added after the file name, e.g.  "Hand Mouse.bat" --scroll-only
"%~dp0.venv\Scripts\python.exe" "%~dp0hand_mouse.py" %*
if errorlevel 1 pause
