@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Once kur.bat dosyasini calistir.
    pause
    exit /b 1
)
set OYUNCEVIRI_BAT=1
".venv\Scripts\python.exe" -m oyunceviri %*
if errorlevel 1 (
    echo.
    echo Program bir hatayla kapandi. Yukaridaki mesaji oku ya da hata_kaydi.txt dosyasina bak.
    pause
)
