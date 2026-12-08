@echo off
setlocal
cd /d "%~dp0\.."

set PYTHON_BIN=.venv\Scripts\python.exe
if not exist "%PYTHON_BIN%" set PYTHON_BIN=python

"%PYTHON_BIN%" -m pip install --upgrade pyinstaller || exit /b 1
"%PYTHON_BIN%" -m PyInstaller --clean --noconfirm packaging\victory_sign.spec || exit /b 1

echo Built Windows executable: dist\VictorySign.exe
endlocal
