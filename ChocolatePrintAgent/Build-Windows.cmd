@echo off
setlocal
cd /d "%~dp0"
py -3.12 -m venv .venv || exit /b 1
set "PY=.venv\Scripts\python.exe"
"%PY%" -m pip install -r requirements.txt "PyInstaller>=6.16,<7" || exit /b 1
"%PY%" -m unittest -v || exit /b 1
"%PY%" -m PyInstaller --noconfirm --clean --onefile --windowed --name ChocolatePrintAgent --hidden-import pystray._win32 --collect-all pypdfium2 --collect-all pypdfium2_raw agent.py || exit /b 1
echo Built dist\ChocolatePrintAgent.exe
