import os
import anahtarlar  # noqa: F401 — anahtarlar.env dosyasını ortam değişkenlerine yükler

# ========================
# ÇALIŞMA MODU
# golge : AI karar verir, emir GÖNDERİLMEZ; sanal bakiyeyle simüle edilir
# demo  : Bybit demo hesabında gerçek emir (sanal para)
# canli : Gerçek para. Başlatmak için ayrıca AI_BOT_CANLI_ONAY=EVET gerekir
# ========================
MOD = os.environ.get("AI_BOT_MOD", "golge")

COINLER = ["BTCUSDT", "ETHUSDT", "XRPUSDT", "SOLUSDT", "BNBUSDT"]

# ========================
# STRATEJİ
#   kirilim   : 4 saatlik Donchian kırılımı (4 yıl / 5 coin / eğitim-test ayrımlı
#               testten geçti: ort +0.259R, yıllık ~%31, max düşüş %38)
#   kurulumlar: 15 dakikalık kurulum tarayıcı (testte negatif çıktı, arşivde duruyor)
# ========================
STRATEJI = os.environ.get("AI_BOT_STRATEJI", "kirilim")
KIRILIM_TETIK = "bollinger"    # bollinger | donchian | ikisi  (testte en tutarlısı: bollinger)
KIRILIM_GIRIS_MUM = 20         # Donchian tetiğinde kaç mumluk aralık
KIRILIM_CIKIS_MUM = 10         # İz süren stop kaç mumun ucundan hesaplanır
KIRILIM_SL_ATR = 2.0           # İlk stop mesafesi (ATR katı)
KIRILIM_HACIM_ESIGI = 0        # 0 = hacim filtresi kapalı (Bollinger tetiğinde katkı vermedi)
ANALIZ_ARALIGI_DK = 30  # Ücretsiz günlük limitlere takılmamak için 30 dk

# ========================
# ANAHTARLAR — koda yazılmaz; anahtarlar.env dosyasından (veya ortam değişkeninden) okunur
# ========================
BYBIT_API_KEY = os.environ.get("BYBIT_API_KEY", "")
BYBIT_API_SECRET = os.environ.get("BYBIT_API_SECRET", "")

# ========================
# BEYİN SEÇİMİ
#   yerel     : Karar tamamen kodun kural motorundan (kurulumlar.py + yerel_beyin.py).
#               Dış API, anahtar, kota, gecikme yok.
#   ai        : Karar dil modelinden; model cevap vermezse yerel beyne düşer.
# ========================
BEYIN = os.environ.get("AI_BOT_BEYIN", "yerel")

# ========================
# YAPAY ZEKA — ücretsiz, OpenAI uyumlu API'ler
# Sırayla denenir: biri limite takılır veya hata verirse sıradakine geçilir.
# Her Gemini modelinin ücretsiz limiti ayrıdır; bu yüzden zincir aynı anahtarla uzar.
# Anahtarı olmayan sağlayıcı atlanır.
# ========================
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
AI_SAGLAYICILAR = [
    # Sıra gerçek sonuçlara göre: 3.8 ve 3.7 sürekli yoğun (503), cevabı 3.6 veriyor.
    {"ad": "gemini", "taban_url": GEMINI_URL, "anahtar_env": "GEMINI_API_KEY",
     "model": "gemini-3.6-flash", "ekstra": {"reasoning_effort": "high"}},
    {"ad": "gemini", "taban_url": GEMINI_URL, "anahtar_env": "GEMINI_API_KEY",
     "model": "gemini-3.5-flash", "ekstra": {"reasoning_effort": "high"}},
    # DeepSeek: Gemini yoğun olduğunda devreye girer. Anahtar yoksa atlanır.
    # Yeni hesaplara 5M token hediye; sonrası ~5 $/ay. Model adı: platform.deepseek.com
    {"ad": "deepseek", "taban_url": "https://api.deepseek.com", "anahtar_env": "DEEPSEEK_API_KEY",
     "model": "deepseek-v4-flash", "ekstra": {}},
    {"ad": "gemini", "taban_url": GEMINI_URL, "anahtar_env": "GEMINI_API_KEY",
     "model": "gemini-3.7-flash", "ekstra": {"reasoning_effort": "high"}},
    {"ad": "gemini", "taban_url": GEMINI_URL, "anahtar_env": "GEMINI_API_KEY",
     "model": "gemini-3.8-flash", "ekstra": {"reasoning_effort": "high"}},
    {"ad": "gemini", "taban_url": GEMINI_URL, "anahtar_env": "GEMINI_API_KEY",
     # Lite zayıf bir yedektir: açık pozisyonları yönetir ama YENİ işlem açamaz
     "model": "gemini-3.5-flash-lite", "ekstra": {}, "yeni_giris": False},
    # İleride ek ücretsiz yedek istenirse (model adını sitesinden kontrol et):
    # {"ad": "openrouter", "taban_url": "https://openrouter.ai/api/v1", "anahtar_env": "OPENROUTER_API_KEY",
    #  "model": "<openrouter.ai/models?q=free listesinden bir model>", "ekstra": {}},
]
AI_ZAMAN_ASIMI_SN = 120   # Cevap gelmezse boşuna bekleme, sıradaki modele geç
AI_LIMIT_BEKLEME_DK = 60  # 429 (limit doldu) alan model bu süre denenmez
AI_YOGUNLUK_TEKRAR = 1    # 503 (geçici yoğunluk) alan model kaç kez yeniden denensin
AI_YOGUNLUK_BEKLEME_SN = 20  # 1. tekrar 20 sn, 2. tekrar 40 sn sonra
AI_ZINCIR_TEKRAR_SN = 120  # Tüm modeller geçici hata verdiyse zincir bu kadar sonra bir kez daha denenir

# ========================
# RİSK KALKANI — AI bunları aşamaz
# ========================
GOLGE_BASLANGIC_BAKIYE = 1000.0
RISK_YUZDE = 1.0               # İşlem başına: SL olursa bakiyenin en fazla %1'i
KALDIRAC = 5
MAX_ACIK_POZISYON = 2
TEMINAT_KULLANIM_ORANI = 0.8   # Teminatın en fazla %80'i pozisyonlara bağlanır
MIN_GUVEN = 65
MIN_RR = 1.5                   # Komisyon + kayma düşüldükten sonraki ödül/risk
MIN_SL_YUZDE = 0.4
MAX_SL_YUZDE = 8.0             # 4 saatlik ATR stopları geniştir; boyutlama zaten riski sabitler
# Kötü günde bot durmaz, küçülür: önce risk yarıya iner, ancak dip sınırda durur
GUNLUK_KUCULME_YUZDE = 3.0     # Günlük zarar bunu aşarsa işlem riski yarıya iner
GUNLUK_MAX_ZARAR_YUZDE = 8.0   # Bu dip sınırda o gün yeni giriş yapılmaz
GUNLUK_MAX_ISLEM = 0           # 0 = sınırsız. Asıl fren günlük zarar limiti
SL_SONRASI_BEKLEME_DK = 60     # Zararla kapanan coine bu süre yeniden girilmez
DD_RISK_YARILAMA_YUZDE = 10.0  # Bakiye zirveden bu kadar düşükse işlem riski yarıya iner
MAX_DUSUS_YUZDE = 20.0         # Zirveden bu kadar düşerse yeni giriş tamamen durur (elle devam)

# ========================
# GÖZCÜ — analiz turları arasında pozisyonları canlı fiyatla izler
# ========================
GOZCU_ARALIGI_SN = 60          # Kaç saniyede bir fiyat kontrolü
BORSA_ZAMAN_ASIMI_SN = 15      # Borsa isteği bu sürede cevap vermezse iptal
NABIZ_BEKCISI_DK = 6           # Nabız bu kadar süre atmazsa süreç kendini yeniden başlatır
ERKEN_ANALIZ_ATR_KATI = 1.5    # Fiyat 15dk ATR'sinin bu katı kadar oynarsa analiz öne çekilir
ERKEN_ANALIZ_MIN_ARA_DK = 10   # İki erken analiz arasında en az bu kadar süre olmalı

# Kâr kilitleme: fiyat +1R'ye ulaşınca SL başabaşa (maliyetler dahil),
# +2R'de SL +1R'ye, +3R'de +2R'ye... taşınır. Kazananlar koşar, kazanç geri verilmez.
KAR_KILITLE = True
KAR_KILIT_BASLANGIC_R = 1.0    # Kâr kilidi kaç R'den sonra devreye girsin
TEZ_BOZULDU_KAPAT = True       # Rejim ters dönünce pozisyon kapatılsın mı
KAPALI_KURULUMLAR = []         # Kalıcı olarak kapatılan kurulum adları
KOMISYON_TAKER_YUZDE = 0.055   # Piyasa emri komisyonu, tek yön
KOMISYON_MAKER_YUZDE = 0.02    # Limit emri komisyonu, tek yön (daha ucuz)
KAYMA_YUZDE = 0.02             # Piyasa emrinde kayma, tek yön (limit emirde kayma yok)

# ========================
# EMİR TİPİ
# Varsayılan limit emir: daha düşük komisyon ve daha iyi giriş fiyatı.
# Piyasa emri yalnızca AI çok güvendiğinde ve beklemenin fırsatı kaçıracağı durumlarda.
# ========================
PIYASA_EMIR_MIN_GUVEN = 80     # Bunun altında güvenle piyasa emri verilmez, limite çevrilir
EMIR_GECERLILIK_DK = 60        # Dolmayan limit emir bu süre sonunda iptal edilir
MAX_LIMIT_MESAFE_ATR = 1.5     # Limit fiyat güncel fiyattan en fazla bu kadar ATR uzakta olabilir

LOG_DIZINI = "loglar"
DURUM_DOSYASI = os.path.join(LOG_DIZINI, f"ai_durum_{MOD}.json")
KARAR_LOGU = os.path.join(LOG_DIZINI, f"ai_kararlar_{MOD}.jsonl")
ISLEM_LOGU = os.path.join(LOG_DIZINI, f"ai_islemler_{MOD}.jsonl")
DURDUR_DOSYASI = "DURDUR"      # Bu dosya varsa yeni giriş açılmaz (acil fren)
