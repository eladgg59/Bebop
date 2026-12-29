@echo off
rem The real start of Bebop. "start Bebop.bat" in the main folder opens this one, after looking for an update.
cd /d "%~dp0.."
if exist "app\env\ready.txt" goto voice
echo First start: getting Bebop ready. This happens one time only.
echo It downloads several hundred MB and can take some minutes.
echo.
py -3.11 -c "import struct,sys; sys.exit(struct.calcsize('P') != 8)" 2>nul
if errorlevel 1 goto nopython
if not exist "app\env\Scripts\python.exe" py -3.11 -m venv "app\env"
if errorlevel 1 goto bad
"app\env\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto bad
echo ok> "app\env\ready.txt"
:voice
if exist "env\ready.txt" goto ask
echo.
echo Getting the parts for hearing and talking.
if not exist "env\Scripts\python.exe" py -3.11 -m venv env
if errorlevel 1 goto novoice
"env\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements-voice.txt
if errorlevel 1 goto novoice
echo ok> "env\ready.txt"
goto ask
:novoice
echo That did not work, so you can only type to Bebop for now. He tries again next time.
:ask
if not exist "app\my settings.txt" "app\env\Scripts\python.exe" "app\yours.py"
cd app
start "" "env\Scripts\pythonw.exe" "bebop_hud.py"
exit /b 0
:nopython
echo Bebop needs Python 3.11, 64-bit. Open a Command Prompt and type:
echo.
echo     winget install -e --id Python.Python.3.11
echo.
echo Then open this file again.
pause
exit /b 1
:bad
echo.
echo Something went wrong. The lines above say what. README.md has a part about problems.
pause
exit /b 1
