"""
AI'ın kararlarını emre dönüşmeden önce denetleyen sabit kurallar.
AI ne derse desin buradaki limitler aşılamaz.
"""
import math
import os
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP
import ai_ayarlar as A


def adima_yuvarla(deger, adim, yuvarlama=ROUND_DOWN):
    a = Decimal(str(adim))
    return float((Decimal(str(deger)) / a).to_integral_value(rounding=yuvarlama) * a)


def genel_giris_engeli(durum, pozisyonlar):
    """Tüm coinler için yeni girişi kapatan durum varsa sebebini döndürür."""
    if os.path.exists(A.DURDUR_DOSYASI):
        return "DURDUR dosyası mevcut (acil fren)"
    zirve, bakiye = durum.get("zirve_bakiye"), durum.get("son_bakiye")
    if zirve and bakiye and (zirve - bakiye) / zirve * 100 >= A.MAX_DUSUS_YUZDE:
        return (f"Zirveden %{(zirve - bakiye) / zirve * 100:.1f} düşüş — bot kendini durdurdu. "
                f"Sebebi incelemeden devam etme (ai_durum dosyasındaki zirve_bakiye'yi düzeltince açılır)")
    limit = durum["gun_baslangic_bakiye"] * A.GUNLUK_MAX_ZARAR_YUZDE / 100
    if durum["gun_pnl"] <= -limit:
        return f"Günlük zarar limiti doldu ({durum['gun_pnl']:.2f} USDT)"
    if A.GUNLUK_MAX_ISLEM and durum["gun_islem_sayisi"] >= A.GUNLUK_MAX_ISLEM:
        return f"Günlük işlem limiti doldu ({A.GUNLUK_MAX_ISLEM})"
    if len(pozisyonlar) >= A.MAX_ACIK_POZISYON:
        return f"Maksimum açık pozisyon/bekleyen emir ({A.MAX_ACIK_POZISYON})"
    return None


def giris_denetle(karar, fiyat, atr, kural, durum, bakiye, pozisyonlar, simdi_ms):
    """Geçerse (plan, None), geçmezse (None, sebep) döndürür."""
    sembol, yon = karar["sembol"], karar["eylem"]
    sl, tp = float(karar["stop_loss"]), float(karar["take_profit"])
    limit_fiyat = float(karar.get("limit_fiyat") or 0)
    # Piyasa emri ayrıcalıktır: yalnızca yüksek güvende verilir, aksi halde limite çevrilir
    tip = "PIYASA" if (karar.get("giris_tipi") == "PIYASA" and karar["guven"] >= A.PIYASA_EMIR_MIN_GUVEN) else "LIMIT"

    engel = genel_giris_engeli(durum, pozisyonlar)
    if engel:
        return None, engel
    if sembol in pozisyonlar:
        return None, "Bu coinde zaten pozisyon var"
    if durum["bekleme"].get(sembol, 0) > simdi_ms:
        kalan = (durum["bekleme"][sembol] - simdi_ms) // 60000
        return None, f"Zararlı kapanış sonrası bekleme ({kalan} dk kaldı)"
    if karar["guven"] < A.MIN_GUVEN:
        return None, f"Güven düşük ({karar['guven']} < {A.MIN_GUVEN})"

    if tip == "LIMIT":
        if limit_fiyat <= 0:
            return None, "Limit emir için limit_fiyat verilmedi"
        # Limit girişi fiyatın iyi tarafında olmalı: LONG altında, SHORT üstünde
        if (limit_fiyat >= fiyat) if yon == "LONG" else (limit_fiyat <= fiyat):
            return None, f"Limit fiyat ({limit_fiyat:.6g}) girişin yanlış tarafında (fiyat {fiyat:.6g})"
        if atr and abs(fiyat - limit_fiyat) > A.MAX_LIMIT_MESAFE_ATR * atr:
            return None, f"Limit fiyat çok uzak ({abs(fiyat - limit_fiyat) / atr:.1f} ATR)"
        giris = adima_yuvarla(limit_fiyat, kural["tick"], ROUND_HALF_UP)
    else:
        giris = fiyat

    fiyat = giris  # Bundan sonraki tüm denetimler gerçek giriş fiyatına göre yapılır
    if karar.get("iz_suren"):  # Hedefsiz strateji: sadece stop yönü denetlenir
        if (sl >= fiyat) if yon == "LONG" else (sl <= fiyat):
            return None, f"Stop yanlış tarafta (SL {sl}, fiyat {fiyat})"
    elif yon == "LONG" and not (sl < fiyat < tp):
        return None, f"LONG için SL < fiyat < TP olmalı (SL {sl}, fiyat {fiyat}, TP {tp})"
    elif yon == "SHORT" and not (tp < fiyat < sl):
        return None, f"SHORT için TP < fiyat < SL olmalı (TP {tp}, fiyat {fiyat}, SL {sl})"

    sl_mesafe = abs(fiyat - sl)
    sl_yuzde = sl_mesafe / fiyat * 100
    if not (A.MIN_SL_YUZDE <= sl_yuzde <= A.MAX_SL_YUZDE):
        return None, f"SL mesafesi %{sl_yuzde:.2f}, izin verilen %{A.MIN_SL_YUZDE}-%{A.MAX_SL_YUZDE}"

    # İz süren stoplu stratejide sabit hedef yoktur; ödül/risk şartı uygulanmaz
    giris_maliyet = (A.KOMISYON_MAKER_YUZDE if tip == "LIMIT" else A.KOMISYON_TAKER_YUZDE + A.KAYMA_YUZDE)
    maliyet = fiyat * (giris_maliyet + A.KOMISYON_TAKER_YUZDE + A.KAYMA_YUZDE) / 100
    if karar.get("iz_suren"):
        rr = None
    else:
        rr = (abs(tp - fiyat) - maliyet) / (sl_mesafe + maliyet)
        if rr < A.MIN_RR:
            return None, f"Net ödül/risk {rr:.2f} < {A.MIN_RR}"

    risk_yuzde = A.RISK_YUZDE
    zirve = durum.get("zirve_bakiye") or bakiye
    if (zirve - bakiye) / zirve * 100 >= A.DD_RISK_YARILAMA_YUZDE:
        risk_yuzde /= 2  # Düşüşteyken küçül: kayıp serisinde hesabı korur
    gun_limit = durum["gun_baslangic_bakiye"] * A.GUNLUK_KUCULME_YUZDE / 100
    if durum["gun_pnl"] <= -gun_limit:
        risk_yuzde /= 2  # Kötü gün: durma, küçülerek devam et
    risk_yuzde *= durum.get("risk_carpani", 1.0)  # Öğrenme: genel gidişata göre boyut
    risk_usd = bakiye * risk_yuzde / 100
    miktar = risk_usd / sl_mesafe
    # Teminatın tamamı kullanılmaz; komisyon, funding ve fiyat dalgalanması için pay bırakılır
    max_deger = bakiye * A.KALDIRAC * A.TEMINAT_KULLANIM_ORANI / A.MAX_ACIK_POZISYON
    miktar = adima_yuvarla(min(miktar, max_deger / fiyat), kural["adim"])
    if miktar < kural["min_miktar"] or miktar * fiyat < kural["min_deger"]:
        return None, f"Miktar ({miktar}) borsa minimumunun altında"

    return {
        "sembol": sembol,
        "yon": yon,
        "tip": tip,
        "kurulum": karar.get("kurulum"),
        "miktar": miktar,
        "sl": adima_yuvarla(sl, kural["tick"], ROUND_HALF_UP),
        "tp": adima_yuvarla(tp, kural["tick"], ROUND_HALF_UP) if tp else 0,
        "iz_suren": bool(karar.get("iz_suren")),
        "fiyat": fiyat,
        "risk_usd": round(miktar * sl_mesafe, 2),
        "net_rr": round(rr, 2) if rr is not None else None,
        "guven": karar["guven"],
    }, None


def kilitli_sl(yon, giris, ilk_sl, mevcut_sl, en_iyi_fiyat):
    """Pozisyonun gördüğü en iyi fiyata göre SL'nin taşınacağı yeni seviye; taşınmayacaksa None."""
    r = abs(giris - ilk_sl)
    if not A.KAR_KILITLE or r <= 0:
        return None
    yonu = 1 if yon == "LONG" else -1
    max_r = (en_iyi_fiyat - giris) * yonu / r
    if max_r < A.KAR_KILIT_BASLANGIC_R:
        return None
    kilit_r = math.floor(max_r) - 1  # 1R→başabaş, 2R→+1R, 3R→+2R
    maliyet = giris * 2 * (A.KOMISYON_TAKER_YUZDE + A.KAYMA_YUZDE) / 100
    yeni = giris + yonu * (kilit_r * r + maliyet)
    return yeni if (yeni - mevcut_sl) * yonu > 0 else None
