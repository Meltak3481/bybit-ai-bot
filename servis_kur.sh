#!/bin/bash
# Mac'te botu arka plan servisi yapar: bilgisayar açılınca başlar, çökerse yeniden başlar.
# Kullanım:  ./servis_kur.sh          (gölge mod)
#            AI_BOT_MOD=demo ./servis_kur.sh
set -e
DIZIN="$(cd "$(dirname "$0")" && pwd)"
ETIKET="com.bybit.ai-bot"
PLIST="$HOME/Library/LaunchAgents/$ETIKET.plist"
MOD="${AI_BOT_MOD:-golge}"
BEYIN="${AI_BOT_BEYIN:-yerel}"
mkdir -p "$HOME/Library/LaunchAgents" "$DIZIN/loglar"

if [ ! -f "$DIZIN/anahtarlar.env" ]; then
  echo "Önce anahtarlar.env dosyasını oluştur ve doldur: ./ai_baslat.sh --bir-kez"
  exit 1
fi

cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$ETIKET</string>
  <key>ProgramArguments</key><array><string>/bin/bash</string><string>$DIZIN/ai_baslat.sh</string></array>
  <key>WorkingDirectory</key><string>$DIZIN</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>30</integer>
  <key>StandardOutPath</key><string>$DIZIN/loglar/bot_ekran.log</string>
  <key>StandardErrorPath</key><string>$DIZIN/loglar/bot_hata.log</string>
  <key>EnvironmentVariables</key><dict>
    <key>AI_BOT_MOD</key><string>$MOD</string>
    <key>AI_BOT_BEYIN</key><string>$BEYIN</string>
    <key>PATH</key><string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string>
  </dict>
</dict></plist>
EOF

launchctl unload "$PLIST" 2>/dev/null || true
launchctl load "$PLIST"
echo "Servis kuruldu — mod: $MOD | beyin: $BEYIN"
echo "  İzle   : tail -f $DIZIN/loglar/bot_ekran.log"
echo "  Nabız  : cat $DIZIN/loglar/nabiz_$MOD.txt"
echo "  Durdur : launchctl unload $PLIST"
