#!/bin/bash
# AI botu başlatıcı. Mod: AI_BOT_MOD=golge|demo|canli (varsayılan golge)
cd "$(dirname "$0")"

# Kütüphaneler yalnızca eksikse kurulur
if ! python3 -c "import pybit, pandas, numpy, requests" 2>/dev/null; then
  pip3 install -q --no-warn-script-location pybit pandas numpy requests --break-system-packages 2>/dev/null \
    || pip3 install -q --no-warn-script-location pybit pandas numpy requests
fi

if [ -z "$GEMINI_API_KEY" ]; then
  echo "GEMINI_API_KEY tanımlı değil. Ücretsiz anahtar: https://aistudio.google.com/apikey"
  echo "Örnek: export GEMINI_API_KEY=AIza..."
  exit 1
fi

export AI_BOT_MOD="${AI_BOT_MOD:-golge}"
echo "AI botu başlıyor — mod: $AI_BOT_MOD (durdurmak için Ctrl+C)"
python3 -W ignore ai_bot.py "$@"
