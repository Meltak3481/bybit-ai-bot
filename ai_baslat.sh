#!/bin/bash
# AI botu başlatıcı. Mod: AI_BOT_MOD=golge|demo|canli (varsayılan golge)
cd "$(dirname "$0")"

pip3 install -q --upgrade pybit pandas numpy requests --break-system-packages 2>/dev/null \
  || pip3 install -q --upgrade pybit pandas numpy requests

if [ -z "$GEMINI_API_KEY" ]; then
  echo "GEMINI_API_KEY tanımlı değil. Ücretsiz anahtar: https://aistudio.google.com/apikey"
  echo "Örnek: export GEMINI_API_KEY=AIza..."
  exit 1
fi

export AI_BOT_MOD="${AI_BOT_MOD:-golge}"
echo "AI botu başlıyor — mod: $AI_BOT_MOD (durdurmak için Ctrl+C)"
python3 ai_bot.py "$@"
