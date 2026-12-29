@echo off
title Bebop
rem Windows can't replace this file while it is open, so updates leave it alone. Everything that may change is in app\start.bat.
cd /d "%~dp0"
if not exist "app\bebop_hud.py" goto nozip
if exist "app\env\Scripts\python.exe" "app\env\Scripts\python.exe" -I update.py
if exist "update files\running.json" goto half
call "app\start.bat"
exit /b
:nozip
echo Unpack the whole zip first: right-click it, then Extract All. Then open this file in the new folder.
pause
exit /b 1
:half
echo Bebop's files are half new and half old now, so he can't start yet.
echo Close Bebop if he is open, then open this file again.
pause
exit /b 1
