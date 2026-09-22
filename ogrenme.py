"""
Öğrenme katmanı — bot kendi işlem geçmişine bakarak kendini ayarlar.

Ne öğrenir:
  1. Hangi kurulum işe yarıyor  → güven puanı artar/azalır
  2. Hangi kurulum sürekli kaybettiriyor → o kurulum kapatılır (ara sıra denenir)
  3. Genel gidişat nasıl → işlem riski büyür/küçülür

Gürültüye kanmamak için kurallar:
  - Az örnekle karar verilmez (kurulum için 10, kapatma için 15 işlem)
  - Düzeltmeler sınırlıdır (güven ±15 puan, risk 0.6x–1.4x)
  - Kapatılan kurulum tamamen unutulmaz; belirli aralıkla yeniden denenir
  - Sadece son 100 işleme bakılır; eski piyasa rejimi bugünü bağlamaz
"""
import json
import os

MIN_ORNEK = 10          # Güven düzeltmesi için gereken en az işlem
MIN_KAPATMA_ORNEK = 15  # Bir kurulumu kapatmak için gereken en az işlem
KAPATMA_ORT_R = -0.25   # Bu ortalamanın altındaki kurulum kapatılır
YENIDEN_DENEME = 10     # Kapalı kurulum, her bu kadar fırsatta bir denenir
PENCERE = 100           # Son kaç işleme bakılır
RISK_MIN, RISK_MAX = 0.6, 1.4


def gecmis_yukle(yol):
    """İşlem logundan geçmişi okur (bot yeniden başlasa da hafıza kaybolmaz)."""
    if not os.path.exists(yol):
        return []
    with open(yol, encoding="utf-8") as f:
        return [json.loads(s) for s in f if s.strip()][-PENCERE:]


def istatistik(islemler):
    """Kurulum bazında performans: adet, kazanma oranı, ortalama R."""
    gruplar = {}
    for i in islemler:
        ad, r = i.get("kurulum") or "bilinmiyor", i.get("r")
        if r is None:
            continue
        g = gruplar.setdefault(ad, {"adet": 0, "toplam_r": 0.0, "kazanan": 0})
        g["adet"] += 1
        g["toplam_r"] += r
        g["kazanan"] += r > 0
    for g in gruplar.values():
        g["ort_r"] = round(g["toplam_r"] / g["adet"], 2)
        g["kazanma_yuzde"] = round(g["kazanan"] / g["adet"] * 100)
        g["toplam_r"] = round(g["toplam_r"], 1)
    return gruplar


def guven_duzeltmesi(ad, ist):
    """Kurulumun geçmiş performansına göre güven puanı düzeltmesi."""
    g = ist.get(ad)
    if not g or g["adet"] < MIN_ORNEK:
        return 0, None
    puan = max(-15, min(15, round(g["ort_r"] * 20)))
    if puan == 0:
        return 0, None
    yon = "iyi" if puan > 0 else "kötü"
    return puan, (f"{ad} geçmişte {yon}: {g['adet']} işlem, ort {g['ort_r']}R "
                  f"({puan:+d} puan)")


def kapali_mi(ad, ist, durum):
    """Sürekli kaybettiren kurulum kapatılır; belirli aralıkla yeniden denenir."""
    g = ist.get(ad)
    if not g or g["adet"] < MIN_KAPATMA_ORNEK or g["ort_r"] > KAPATMA_ORT_R:
        return False, None
    sayaclar = durum.setdefault("kurulum_deneme_sayaci", {})
    sayaclar[ad] = sayaclar.get(ad, 0) + 1
    if sayaclar[ad] >= YENIDEN_DENEME:
        sayaclar[ad] = 0
        return False, (f"{ad} kapalıydı ({g['adet']} işlem, ort {g['ort_r']}R) ama "
                       f"piyasa değişmiş olabilir; deneme işlemi")
    return True, (f"{ad} kapalı: {g['adet']} işlemde ort {g['ort_r']}R. "
                  f"{YENIDEN_DENEME - sayaclar[ad]} fırsat sonra yeniden denenecek")


def risk_carpani(islemler):
    """Genel gidişata göre işlem riskini büyüt/küçült."""
    rler = [i["r"] for i in islemler[-50:] if i.get("r") is not None]
    if len(rler) < 20:
        return 1.0, f"risk normal ({len(rler)}/20 işlem, ayarlama için yetersiz)"
    ort = sum(rler) / len(rler)
    carpan = max(RISK_MIN, min(RISK_MAX, 1 + ort))
    if abs(carpan - 1) < 0.05:
        return 1.0, f"risk normal (son {len(rler)} işlem ort {ort:+.2f}R)"
    return round(carpan, 2), (f"risk {carpan:.2f}x (son {len(rler)} işlem ort {ort:+.2f}R, "
                              f"{'iyi gidiyor' if carpan > 1 else 'kötü gidiyor'})")


def ozet(ist, carpan_notu):
    """İnsan ve log için tek satırlık öğrenme durumu."""
    if not ist:
        return f"Öğrenme: henüz kapanan işlem yok. {carpan_notu}"
    satir = ", ".join(f"{ad}: {g['adet']} işlem ort {g['ort_r']}R" for ad, g in sorted(ist.items()))
    return f"Öğrenme → {satir} | {carpan_notu}"
