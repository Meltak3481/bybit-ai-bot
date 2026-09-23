"""
Kırılım stratejisi — 4 yıllık, 5 coinlik, eğitim/test ayrımlı testten geçen tek strateji.

Kural (backtest'te doğrulanan hâliyle):
  Giriş  : 4 saatlik mum, son 20 mumun en yükseğinin ÜSTÜNDE kapanırsa LONG
           (en düşüğün altında kapanırsa SHORT). İki filtre zorunlu:
             - Trend yönü: EMA50 > EMA200 (short için tersi)
             - Hacim teyidi: mum hacmi son 20 mum ortalamasının 1.5 katı
  Stop   : Girişten 2 ATR(4s) uzakta
  Çıkış  : Sabit hedef YOK. Stop, son 10 mumun en düşüğüne (short için en
           yükseğine) doğru sürekli çekilir. Kazanan işlem trend bitene kadar açık kalır.

Ölçülen sonuç (4 yıl, 5 coin, gerçekçi maliyetle, %1 risk):
  560 işlem | kazanma %29 | ortalama +0.259R | yıllık ~%31 | max düşüş %38.5
  Kazanma oranının düşük olması normaldir: az sayıda büyük kazanç,
  çok sayıda küçük kayıp. Sistemi bozan şey kazananları erken kapatmaktır.

Karar anı: yalnızca yeni kapanan 4 saatlik mumdan sonra. Mum ortasında sinyal
üretilmez, çünkü test edilen kural mum kapanışına dayanıyor.
"""
from datetime import datetime, timezone
import ai_ayarlar as A

MUM_MS = 4 * 3_600_000
GECERLILIK_DK = 40  # 4s mum kapanışından sonra sinyalin geçerli kalma süresi


def _yeni_mum_mu():
    """4 saatlik mum yeni mi kapandı? (Geç kalmış sinyalle işlem açılmaz.)"""
    simdi = datetime.now(timezone.utc).timestamp() * 1000
    return (simdi % MUM_MS) / 60000 <= GECERLILIK_DK


def _giris_karari(sembol, o, yeni_mum):
    d4 = o["4s"]
    ortak = {"sembol": sembol, "rejim": o.get("rejim", "belirsiz"), "giris_tipi": "PIYASA",
             "limit_fiyat": 0, "take_profit": 0, "iz_suren": True, "kurulum": "kirilim_4s"}
    kaynak = {"bollinger": d4.get("bollinger"), "donchian": d4.get("donchian")}
    if A.KIRILIM_TETIK == "ikisi":
        b, dn = kaynak["bollinger"] or {}, kaynak["donchian"] or {}
        ust = min(x for x in (b.get("ust"), dn.get("ust")) if x) if (b.get("ust") and dn.get("ust")) else None
        alt = max(x for x in (b.get("alt"), dn.get("alt")) if x) if (b.get("alt") and dn.get("alt")) else None
    else:
        secilen = kaynak.get(A.KIRILIM_TETIK) or {}
        ust, alt = secilen.get("ust"), secilen.get("alt")
    hacim = d4.get("hacim_orani")
    if not ust or not alt or not d4.get("atr"):
        return dict(ortak, eylem="BEKLE", guven=0,
                    gerekce="4 saatlik kırılım verisi eksik.", gecersiz_kilan="-")

    fiyat, trend_yukari = o["fiyat"], d4["ema50"] > d4["ema200"]
    long_ = fiyat > ust and trend_yukari
    short_ = fiyat < alt and not trend_yukari
    if not (long_ or short_):
        yon_metni = "yukarı" if trend_yukari else "aşağı"
        return dict(ortak, eylem="BEKLE", guven=0,
                    gerekce=f"Kırılım yok. Fiyat {fiyat:.6g}, {A.KIRILIM_TETIK} aralığı {alt:.6g}–{ust:.6g}, "
                            f"trend {yon_metni}.",
                    gecersiz_kilan=f"Fiyat {ust:.6g} üstünde veya {alt:.6g} altında kapanırsa sinyal doğar.")
    if A.KIRILIM_HACIM_ESIGI and (hacim or 0) < A.KIRILIM_HACIM_ESIGI:
        return dict(ortak, eylem="BEKLE", guven=0,
                    gerekce=f"Kırılım var ama hacim teyidi yok ({hacim}x, gereken "
                            f"{A.KIRILIM_HACIM_ESIGI}x). Hacimsiz kırılım genelde sahte çıkıyor.",
                    gecersiz_kilan="Hacimli bir kırılım mumu beklenir.")
    if not yeni_mum:
        return dict(ortak, eylem="BEKLE", guven=0,
                    gerekce="Kırılım şartları sağlanıyor ama 4 saatlik mum kapanışının üzerinden "
                            f"{GECERLILIK_DK} dakikadan fazla geçmiş; geç giriş yapılmaz.",
                    gecersiz_kilan="Sıradaki 4 saatlik mum kapanışında yeniden bakılır.")

    yon = "LONG" if long_ else "SHORT"
    sl = fiyat - A.KIRILIM_SL_ATR * d4["atr"] if long_ else fiyat + A.KIRILIM_SL_ATR * d4["atr"]
    return dict(ortak, eylem=yon, guven=80, stop_loss=sl,
                gerekce=f"{yon} kırılım ({A.KIRILIM_TETIK}): fiyat {fiyat:.6g}, "
                        f"{'üst' if long_ else 'alt'} sınır {ust if long_ else alt:.6g} aşıldı. "
                        f"Trend teyidi var (EMA50 {'>' if long_ else '<'} EMA200), hacim {hacim}x. "
                        f"Stop {A.KIRILIM_SL_ATR} ATR uzakta, hedef yok: stop iz sürerek takip edecek.",
                gecersiz_kilan=f"Fiyat {sl:.6g} seviyesine dönerse kırılım başarısız sayılır.")


def iz_suren_stop(p, o):
    """Açık pozisyon için yeni stop seviyesi (son 10 mumun ucu); yoksa None."""
    d = (o["4s"].get("donchian") or {})
    yeni = d.get("cikis_alt") if p["yon"] == "LONG" else d.get("cikis_ust")
    if not yeni:
        return None
    ileri = (yeni > p["sl"]) if p["yon"] == "LONG" else (yeni < p["sl"])
    return yeni if ileri else None


def karar_al(veriler, pozisyonlar, durum):
    """Yerel beyinle aynı biçimde (cikti, kullanim) döndürür."""
    yeni_mum, kararlar = _yeni_mum_mu(), []
    for sembol, o in veriler.items():
        if sembol in pozisyonlar:
            p = pozisyonlar[sembol]
            kararlar.append({
                "sembol": sembol, "rejim": o.get("rejim", "belirsiz"), "eylem": "TUT",
                "giris_tipi": "PIYASA", "limit_fiyat": 0, "guven": 60,
                "stop_loss": 0, "take_profit": 0, "kurulum": "kirilim_4s",
                "gerekce": f"Pozisyon açık. Çıkışı iz süren stop belirler (şu an {p['sl']:.6g}); "
                           f"trend sürdükçe pozisyon taşınır.",
                "gecersiz_kilan": "İz süren stop vurulduğunda pozisyon kapanır."})
        else:
            kararlar.append(_giris_karari(sembol, o, yeni_mum))

    girenler = [k["sembol"] for k in kararlar if k["eylem"] in ("LONG", "SHORT")]
    ozet = ("Kırılım taraması: " + (f"sinyal → {', '.join(girenler)}" if girenler else
            "hiçbir coinde kırılım yok") +
            ("" if yeni_mum else " | 4 saatlik mum kapanışı bekleniyor"))
    return {"piyasa_ozeti": ozet, "kararlar": kararlar}, {
        "saglayici": "yerel", "model": "kirilim_4s", "yeni_giris": True,
        "girdi_token": 0, "cikti_token": 0}
