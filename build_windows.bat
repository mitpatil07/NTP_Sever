@echo off
cd /d "%~dp0"
if not exist .venv (
    py -3 -m venv .venv
    if errorlevel 1 goto :build_failed
)
call .venv\Scripts\activate
if errorlevel 1 goto :build_failed
python -m pip install --upgrade pip
if errorlevel 1 goto :build_failed
pip install -r requirements.txt
if errorlevel 1 goto :build_failed
pyinstaller --noconfirm --clean NTPSyncManager.spec
if errorlevel 1 goto :build_failed
echo.
echo Done. Your program is: dist\NTPSyncManager.exe
pause
exit /b 0

:build_failed
echo.
echo Build failed. Check the error above. If NTPSyncManager.exe is locked,
echo close the running app and retry.
pause
exit /b 1
