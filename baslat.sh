#!/bin/bash
echo "=========================================="
echo "  🚀 VUR-KAÇ SCALPING BOTU (KURAL BAZLI)"
echo "  Sıfır Gecikme | Kesin Kurallar | ML İptal"
echo "=========================================="
echo ""

echo "📦 Kütüphaneler kontrol ediliyor..."
pip install pybit pandas numpy --break-system-packages -q 2>/dev/null
echo "✅ Kütüphaneler hazır"

echo ""
echo "=========================================="
echo "  🤖 CANLI BOT BAŞLATILIYOR"
echo "  Durdurmak için: Ctrl+C"
echo "=========================================="
echo ""
python3 canli_bot.py
