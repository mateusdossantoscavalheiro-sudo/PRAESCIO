@echo off
echo === Building PRAESCIO.exe ===
py -3.14 -m pip show pyinstaller >nul 2>&1
if errorlevel 1 (
    echo Installing PyInstaller...
    py -3.14 -m pip install pyinstaller
)

py -3.14 -m PyInstaller --noconfirm --onefile --windowed ^
    --name "PRAESCIO" ^
    --icon "praescio/assets/icon.ico" ^
    --paths "praescio" ^
    --add-data "praescio/assets;assets" ^
    praescio/main.py

echo.
echo Done! Executable built at: dist\PRAESCIO.exe
pause
