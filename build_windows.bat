@echo off
cd /d "%~dp0"
if not exist .venv ( py -3 -m venv .venv )
call .venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
pyinstaller --noconfirm --clean NTPSyncManager.spec
echo.
echo Done. Your program is: dist\NTPSyncManager.exe
pause
