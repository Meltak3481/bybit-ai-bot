import os
import anahtarlar  # noqa: F401 — anahtarlar.env dosyasını yükler

# ========================
# BYBIT API AYARLARI
# ========================
# Anahtarlar koda yazılmaz: anahtarlar.env dosyasındaki BYBIT_API_KEY ve BYBIT_API_SECRET kullanılır
API_KEY = os.environ.get("BYBIT_API_KEY", "")
API_SECRET = os.environ.get("BYBIT_API_SECRET", "")
demo = False


# ========================
# COIN LISTESI
# ========================
COIN_LISTESI = ["BTCUSDT", "XRPUSDT", "SOLUSDT"]

# ========================
# HER COİN İÇİN OPTİMİZE PARAMETRELERi
# 30+60+180 gunluk backtest sonuclarina gore
# ========================
COIN_PARAMS = {
    "BTCUSDT": {
        "bb":   0.15,       # BB esik — alt/ust %15
        "hac":  1.5,        # Hacim carpani
        "tp":   0.020,      # TP orani (%2.0)
        "sl":   0.030,      # SL orani (%3.0)
        "macd": (5, 13, 8), # MACD fast,slow,signal
    },
    "XRPUSDT": {
        "bb":   0.15,
        "hac":  1.5,
        "tp":   0.015,      # TP orani (%1.5)
        "sl":   0.035,      # SL orani (%3.5)
        "macd": (12, 26, 9),
    },
    "SOLUSDT": {
        "bb":   0.15,
        "hac":  1.5,
        "tp":   0.020,      # TP orani (%2.0)
        "sl":   0.035,      # SL orani (%3.5)
        "macd": (5, 13, 8),
    },
}

# ========================
# İŞLEM AYARLARI
# ========================
KALDIRAC       = 10
TEMINAT_ORANI  = 0.48   # Her islemde bakiyenin %32'si
                         # 3 coin x %32 = %96 max kullanim
MAX_ACIK_ISLEM = 2       # Ayni anda max 3 acik pozisyon

LOG_DIZINI = "loglar"
