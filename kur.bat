@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ================================================================
echo   turkdoc-mcp - Otomatik Kurulum ve Claude/Cursor Baglantisi
echo ================================================================
echo.

where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [HATA] Python 3.11+ bulunamadi.
    echo Lutfen https://www.python.org/downloads/ adresinden Python kurarken
    echo "Add python.exe to PATH" kutusunu isaretleyin ve bu dosyayi tekrar calistirin.
    echo.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] Sanal ortam (.venv) olusturuluyor...
    python -m venv .venv
    if %errorlevel% neq 0 (
        echo [HATA] Sanal ortam olusturulamadi.
        pause
        exit /b 1
    )
)

echo [2/3] Paketler kontrol ediliyor ve kuruluyor...
where nvidia-smi >nul 2>nul
if %errorlevel% equ 0 (
    ".venv\Scripts\python.exe" -c "import torch; assert torch.cuda.is_available()" >nul 2>nul
    if %errorlevel% neq 0 (
        echo NVIDIA GPU tespit edildi, CUDA destekli PyTorch kuruluyor...
        ".venv\Scripts\pip.exe" install torch --index-url https://download.pytorch.org/whl/cu124
    )
)

".venv\Scripts\pip.exe" install -e . --quiet
if %errorlevel% neq 0 (
    echo [HATA] Paket kurulumu basarisiz oldu.
    pause
    exit /b 1
)

echo [3/3] Kurulum sihirbazi baslatiliyor...
echo.
".venv\Scripts\turkdoc-mcp.exe" setup
echo.
pause