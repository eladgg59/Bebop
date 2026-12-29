@echo off
title Bebop hand test
cd /d "%~dp0"
if exist "env\ready.txt" goto run
echo First start: getting hand tracking ready.
echo This downloads a few hundred MB, one time only.
echo.
set "PY=%~dp0..\..\env\Scripts\python.exe"
if not exist "%PY%" set "PY=py"
"%PY%" -m venv env
if errorlevel 1 goto bad
"env\Scripts\python.exe" -m pip install --disable-pip-version-check PySide6-Essentials==6.12.1 mediapipe==1.5.0
if errorlevel 1 goto bad
echo ok> "env\ready.txt"
:run
if not exist "hand_landmarker.task" curl.exe -fL -o "hand_landmarker.task" https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task
if errorlevel 1 goto bad
start "" "env\Scripts\pythonw.exe" "air.py"
exit /b 0
:bad
echo.
echo Something went wrong. Take a picture of this window and look in README.md.
pause
exit /b 1
