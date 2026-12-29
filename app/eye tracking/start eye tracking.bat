@echo off
title Bebop eye tracking
cd /d "%~dp0"
set "RUN=%~dp0..\hand test\env"
if exist "%RUN%\ready.txt" goto run
set "RUN=%~dp0env"
if exist "%RUN%\ready.txt" goto run
echo First start: getting eye tracking ready.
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
if not exist "face_landmarker.task" curl.exe -fL -o "face_landmarker.task" https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task
if errorlevel 1 goto bad
start "" "%RUN%\Scripts\pythonw.exe" "eye_tracker.py"
exit /b 0
:bad
echo.
echo Something went wrong. Take a picture of this window and look in README.md.
pause
exit /b 1
