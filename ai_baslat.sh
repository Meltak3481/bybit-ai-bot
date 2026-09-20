#!/bin/bash
# AI botu başlatıcı. Mod: AI_BOT_MOD=golge|demo|canli (varsayılan golge)
cd "$(dirname "$0")"

# Kütüphaneler yalnızca eksikse kurulur
if ! python3 -c "import pybit, pandas, numpy, requests" 2>/dev/null; then
  pip3 install -q --no-warn-script-location pybit pandas numpy requests --break-system-packages 2>/dev/null \
    || pip3 install -q --no-warn-script-location pybit pandas numpy requests
fi

if [ ! -f anahtarlar.env ]; then
  cp anahtarlar.ornek anahtarlar.env
  chmod 600 anahtarlar.env
  echo "anahtarlar.env oluşturuldu. İçine anahtarlarını yaz ve kaydet, sonra tekrar çalıştır:"
  echo "  open -e anahtarlar.env"
  exit 1
fi
chmod 600 anahtarlar.env  # Dosyayı yalnızca bu Mac kullanıcısı okuyabilir

export AI_BOT_MOD="${AI_BOT_MOD:-golge}"
echo "AI botu başlıyor — mod: $AI_BOT_MOD (durdurmak için Ctrl+C)"
python3 -u -W ignore ai_bot.py "$@"   # -u: log anında yazılsın, tamponlanmasın
