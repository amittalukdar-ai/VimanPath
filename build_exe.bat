@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Please run run.bat once first, so the app's packages are installed.
    pause
    exit /b 1
)

echo Building VimanPath.exe - this takes a few minutes...
".venv\Scripts\python.exe" -m pip install pyinstaller
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --windowed ^
    --name VimanPath ^
    --icon assets\vimanpath.ico ^
    --add-data "translations;translations" ^
    --add-data "learn;learn" ^
    --add-data "data;data" ^
    --add-data "assets;assets" ^
    --add-data "LICENSE;." ^
    --add-data "THIRD_PARTY_LICENSES.txt;." ^
    main.py || goto :failed

echo.
echo Done! Your app is in:  dist\VimanPath\VimanPath.exe
echo To share it, zip the whole dist\VimanPath folder.
pause
exit /b 0

:failed
echo Build failed - scroll up to see the error.
pause
exit /b 1
