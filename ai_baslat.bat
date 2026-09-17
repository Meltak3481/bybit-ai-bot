@echo off
REM AI botu baslatici (Windows). Mod: AI_BOT_MOD=golge|demo|canli
chcp 65001 >nul
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
cd /d "%~dp0"

python -c "import pybit, pandas, numpy, requests" 2>nul
if errorlevel 1 (
  echo Kutuphaneler kuruluyor...
  python -m pip install -q --upgrade pip
  python -m pip install -q pybit pandas numpy requests
)

if not exist anahtarlar.env (
  copy anahtarlar.ornek anahtarlar.env >nul
  echo anahtarlar.env olusturuldu. Icine anahtarlarini yaz ve kaydet, sonra tekrar calistir:
  echo   notepad anahtarlar.env
  exit /b 1
)

if "%AI_BOT_MOD%"=="" set AI_BOT_MOD=golge
echo AI botu basliyor - mod: %AI_BOT_MOD% (durdurmak icin Ctrl+C)
python -W ignore ai_bot.py %*
