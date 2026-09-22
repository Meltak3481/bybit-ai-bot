#!/bin/bash
# Linux sunucuda (VPS) botu systemd servisi yapar: açılışta başlar, çökerse yeniden başlar.
# Kullanım:  ./servis_kur_linux.sh            (gölge mod)
#            AI_BOT_MOD=demo ./servis_kur_linux.sh
set -e
DIZIN="$(cd "$(dirname "$0")" && pwd)"
KULLANICI="$(id -un)"
MOD="${AI_BOT_MOD:-golge}"
BEYIN="${AI_BOT_BEYIN:-yerel}"
SERVIS="/etc/systemd/system/bybit-ai-bot.service"

if [ ! -f "$DIZIN/anahtarlar.env" ]; then
  echo "Önce anahtarlar.env dosyasını oluştur ve doldur: ./ai_baslat.sh --bir-kez"
  exit 1
fi
chmod 600 "$DIZIN/anahtarlar.env"

sudo tee "$SERVIS" >/dev/null <<EOF
[Unit]
Description=Bybit AI Trading Botu
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$KULLANICI
WorkingDirectory=$DIZIN
Environment=AI_BOT_MOD=$MOD
Environment=AI_BOT_BEYIN=$BEYIN
Environment=PYTHONUNBUFFERED=1
ExecStart=/usr/bin/env bash $DIZIN/ai_baslat.sh
Restart=always
RestartSec=30

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now bybit-ai-bot
echo "Servis kuruldu — mod: $MOD | beyin: $BEYIN"
echo "  Durum  : systemctl status bybit-ai-bot"
echo "  İzle   : journalctl -u bybit-ai-bot -f"
echo "  Nabız  : cat $DIZIN/loglar/nabiz_$MOD.txt"
echo "  Durdur : sudo systemctl stop bybit-ai-bot"
