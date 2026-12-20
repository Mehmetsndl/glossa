@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
echo === Glossa kurulumu ===

rem Tercih sirasi: Python 3.12, 3.13, 3.11, sonra herhangi bir Python 3
set "PY="
for %%V in (3.12 3.13 3.11) do (
    if not defined PY (
        py -%%V --version >nul 2>nul && set "PY=py -%%V"
    )
)
if not defined PY (
    py -3 --version >nul 2>nul && set "PY=py -3"
)
if not defined PY (
    python --version >nul 2>nul && set "PY=python"
)
if not defined PY (
    echo Python bulunamadi. https://www.python.org/downloads/ adresinden Python 3.12 kur
    echo ve kurulumda "Add python.exe to PATH" kutusunu isaretle.
    pause
    exit /b 1
)
echo Kullanilan Python: %PY%

rem Sanal ortam cok yeni bir Python ile kurulduysa (3.14+) ve uygun bir surum varsa yeniden kur
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -c "import sys; sys.exit(1 if sys.version_info >= (3, 14) else 0)"
    if errorlevel 1 (
        set "OLDPY="
        py -3.13 --version >nul 2>nul && set "OLDPY=py -3.13"
        py -3.12 --version >nul 2>nul && set "OLDPY=py -3.12"
        if defined OLDPY (
            echo Sanal ortam cok yeni bir Python ile kurulmus, uyumlu surumle yeniden kuruluyor...
            rmdir /s /q .venv
        ) else (
            echo.
            echo UYARI: Bu Python surumu cok yeni; ekran cevirisi paketleri kurulamayabilir.
            echo Cozum: komut satirina  py install 3.13  yaz, sonra kur.bat'i tekrar calistir.
            echo.
        )
    )
)

if not exist ".venv\Scripts\python.exe" (
    echo Sanal ortam olusturuluyor...
    %PY% -m venv .venv
    if errorlevel 1 (
        echo Sanal ortam olusturulamadi.
        pause
        exit /b 1
    )
)

".venv\Scripts\python.exe" -c "import sys; assert sys.version_info >= (3, 11)" 2>nul
if errorlevel 1 (
    echo Python 3.11 veya daha yenisi gerekiyor. Python 3.12 kurup .venv klasorunu silerek tekrar dene.
    pause
    exit /b 1
)

echo Paketler yukleniyor (ilk seferde birkac dakika surebilir)...
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
".venv\Scripts\python.exe" --version
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo Temel paketler kurulamadi. Cogu zaman Python surumu cok yenidir:
    echo Python 3.12 kur, bu klasordeki .venv klasorunu sil ve kur.bat'i tekrar calistir.
    pause
    exit /b 1
)

echo.
echo Windows OCR paketleri yukleniyor...
".venv\Scripts\python.exe" -m pip install -r requirements-ocr.txt
if errorlevel 1 echo UYARI: Windows OCR paketleri kurulamadi.

echo.
echo RapidOCR (istege bagli, yedek OCR) yukleniyor...
".venv\Scripts\python.exe" -m pip install rapidocr_onnxruntime
if errorlevel 1 (
    echo UYARI: RapidOCR bu Python surumunde kurulamadi. Sorun degil, Windows OCR kullanilacak.
)

".venv\Scripts\python.exe" -c "import importlib.util as u, sys; ok = u.find_spec('winrt') or u.find_spec('rapidocr_onnxruntime'); sys.exit(0 if ok else 1)"
if errorlevel 1 (
    echo.
    echo UYARI: Hicbir OCR motoru kurulamadi; ekran cevirisi calismaz ^(diger yontemler calisir^).
    echo Python 3.12 kurup .venv klasorunu silerek kur.bat'i tekrar calistirman onerilir.
)

if not exist "ayarlar.toml" copy "ayarlar.ornek.toml" "ayarlar.toml" >nul

echo.
echo Kurulum tamam. Baslatmak icin baslat.bat dosyasini calistir.
pause
