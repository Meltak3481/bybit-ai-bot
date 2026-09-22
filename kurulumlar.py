"""
Kurulum tarayıcı — trader mantığının koda dökülmüş hâli.

AI'ın "içime doğdu" diyerek işlem açmasını engeller: önce kod, göstergelerden
piyasa rejimini ve varsa bilinen kurulumları tespit eder; AI bu adayların
üzerinden karar verir. Hangi model cevap verirse versin çerçeve aynı kalır.

Tespit edilen kurulumlar:
  trend_geri_cekilme : Trendde EMA20'ye geri çekilme sonrası momentum dönüşü
  aralik_kenari      : Yatay piyasada aralığın kenarından ortaya dönüş
  sikisma_kirilim    : Daralmış bantların hacimli kırılımı
  supurme_donus      : Dip/tepe süpürüldükten sonra hacimli geri dönüş
  kalabalik_uyari    : Tek yönlü kalabalık pozisyon (bağlam, tek başına sinyal değil)
"""


def _rejim(o):
    d4, d1, d15 = o["4s"], o["1s"], o["15dk"]
    yukari = d4["ema20"] > d4["ema50"] and o["fiyat"] > d4["ema50"] and d4["arti_di"] > d4["eksi_di"]
    asagi = d4["ema20"] < d4["ema50"] and o["fiyat"] < d4["ema50"] and d4["eksi_di"] > d4["arti_di"]
    guclu = d4["adx"] >= 20 or d1["adx"] >= 25
    if d15["bb_genislik_yuzdelik"] is not None and d15["bb_genislik_yuzdelik"] <= 20:
        return "sikisma"
    if yukari and guclu:
        return "yukselis_trendi"
    if asagi and guclu:
        return "dusus_trendi"
    return "yatay"


def _yakin_seviyeler(o):
    sev = o["seviyeler"]
    direnc = (sev["direncler"] or [None])[0] or sev["yuksek_24s"]
    destek = (sev["destekler"] or [None])[0] or sev["dusuk_24s"]
    return destek, direnc


def _kurulum(ad, yon, guc, giris, sl, tp, aciklama):
    return {"ad": ad, "yon": yon, "guc": guc, "giris_capa": giris,
            "sl_capa": sl, "tp_capa": tp, "aciklama": aciklama}


def _trend_geri_cekilme(o, rejim):
    """Trend yönünde, EMA20 çevresine geri çekilip momentumu dönen fiyat."""
    if rejim not in ("yukselis_trendi", "dusus_trendi"):
        return None
    d1, d15 = o["1s"], o["15dk"]
    long_ = rejim == "yukselis_trendi"
    ema = d1["ema20"]
    if not ema or not d1["atr"]:
        return None
    uzaklik = abs(o["fiyat"] - ema) / d1["atr"]
    if uzaklik > 1.2:
        return None  # Fiyat ortalamadan uzak: geri çekilme değil, uzamış hareket
    hist = d15["macd_hist_yuzde_son3"]
    donuyor = hist[-1] > hist[-2] if long_ else hist[-1] < hist[-2]
    rsi_uygun = 38 <= d15["rsi"] <= 62
    if not (donuyor and rsi_uygun):
        return None
    destek, direnc = _yakin_seviyeler(o)
    tampon = 0.5 * d1["atr"]
    guc = 60 + (10 if o["4s"]["adx"] >= 25 else 0) + (10 if d15["hacim_orani"] and d15["hacim_orani"] >= 1 else 0)
    return _kurulum(
        "trend_geri_cekilme", "LONG" if long_ else "SHORT", guc,
        ema,
        (destek - tampon) if long_ else (direnc + tampon),
        direnc if long_ else destek,
        f"{rejim} içinde 1s EMA20'ye {uzaklik:.1f} ATR mesafede geri çekilme, "
        f"15dk MACD histogramı dönüyor (RSI {d15['rsi']}).")


def _aralik_kenari(o, rejim):
    """Yatay piyasada aralığın kenarından ortaya dönüş."""
    if rejim != "yatay":
        return None
    d15, d1 = o["15dk"], o["1s"]
    b = d15["bb_yuzde_b"]
    if b is None or not d1["atr"]:
        return None
    destek, direnc = _yakin_seviyeler(o)
    tampon = 0.6 * d1["atr"]
    if b <= 0.15:
        return _kurulum("aralik_kenari", "LONG", 60 + (10 if d15["rsi"] < 35 else 0),
                        o["fiyat"], destek - tampon, d15["ema20"],
                        f"Yatay piyasa, %B {b} ile alt banda yapışık, destek {destek}. "
                        f"Hedef aralığın ortası (15dk EMA20).")
    if b >= 0.85:
        return _kurulum("aralik_kenari", "SHORT", 60 + (10 if d15["rsi"] > 65 else 0),
                        o["fiyat"], direnc + tampon, d15["ema20"],
                        f"Yatay piyasa, %B {b} ile üst banda yapışık, direnç {direnc}. "
                        f"Hedef aralığın ortası (15dk EMA20).")
    return None


def _sikisma_kirilim(o, rejim):
    """Daralmış bantlarda hacimli kırılım. Hacim yoksa kurulum yok."""
    if rejim != "sikisma":
        return None
    d15, d1 = o["15dk"], o["1s"]
    hacim = d15["hacim_orani"] or 0
    if hacim < 1.5 or not d1["atr"]:
        return None
    destek, direnc = _yakin_seviyeler(o)
    long_ = d15["bb_yuzde_b"] is not None and d15["bb_yuzde_b"] > 0.5
    tampon = 0.8 * d1["atr"]
    return _kurulum(
        "sikisma_kirilim", "LONG" if long_ else "SHORT", 55 + (10 if hacim >= 2 else 0),
        d15["ema20"],
        (d15["ema20"] - tampon) if long_ else (d15["ema20"] + tampon),
        direnc if long_ else destek,
        f"Bollinger genişliği son 120 mumun %{d15['bb_genislik_yuzdelik']} diliminde (sıkışma), "
        f"hacim ortalamanın {hacim} katı. Kırılım yönü {'yukarı' if long_ else 'aşağı'}. "
        f"Geri test beklemek sahte kırılıma karşı korur.")


def _supurme_donus(o):
    """24 saatlik uç süpürülüp fiyat hacimle içeri dönmüşse güçlü dönüş kurulumu."""
    d15, d1, sev = o["15dk"], o["1s"], o["seviyeler"]
    mumlar = o["son_mumlar_15dk"][-4:]
    if not mumlar or not d1["atr"]:
        return None
    tampon = 0.5 * d1["atr"]
    destek, direnc = _yakin_seviyeler(o)
    for m in mumlar:
        acilis, yuksek, dusuk, kapanis, hacim = m
        if hacim is None or hacim < 1.3:
            continue
        if dusuk <= sev["dusuk_24s"] and kapanis > sev["dusuk_24s"]:
            return _kurulum("supurme_donus", "LONG", 70,
                            o["fiyat"], dusuk - tampon, direnc,
                            f"24 saatlik dip ({sev['dusuk_24s']}) hacimle süpürüldü ve fiyat "
                            f"içeri döndü ({kapanis}). Stop avı sonrası dönüş.")
        if yuksek >= sev["yuksek_24s"] and kapanis < sev["yuksek_24s"]:
            return _kurulum("supurme_donus", "SHORT", 70,
                            o["fiyat"], yuksek + tampon, destek,
                            f"24 saatlik tepe ({sev['yuksek_24s']}) hacimle süpürüldü ve fiyat "
                            f"içeri döndü ({kapanis}). Stop avı sonrası dönüş.")
    return None


def _kalabalik_uyari(o):
    """Tek yönlü kalabalık: tek başına sinyal değil, ters yönü destekleyen bağlam."""
    t = o.get("turev") or {}
    oran, funding = t.get("long_short_orani"), t.get("funding_yuzde")
    if oran is None:
        return None
    oi = (t.get("oi_degisim_yuzde") or {}).get("4s")
    if oran >= 2.5 and (funding or 0) > 0:
        return _kurulum("kalabalik_uyari", "SHORT", 40, None, None, None,
                        f"Long/short oranı {oran}, funding %{funding}. Long tarafı kalabalık; "
                        f"aşağı yönlü tasfiye riski. LONG kurulumlarında güveni düşür."
                        + (f" 4s OI değişimi %{oi}." if oi is not None else ""))
    if oran <= 0.6 and (funding or 0) < 0:
        return _kurulum("kalabalik_uyari", "LONG", 40, None, None, None,
                        f"Long/short oranı {oran}, funding %{funding}. Short tarafı kalabalık; "
                        f"yukarı yönlü sıkışma riski. SHORT kurulumlarında güveni düşür.")
    return None


def tara(ozet):
    """Özete rejim ve tespit edilen kurulumları ekler."""
    import ai_ayarlar as A
    rejim = _rejim(ozet)
    bulunan = [k for k in (_trend_geri_cekilme(ozet, rejim),
                           _aralik_kenari(ozet, rejim),
                           _sikisma_kirilim(ozet, rejim),
                           _supurme_donus(ozet),
                           _kalabalik_uyari(ozet)) if k and k["ad"] not in A.KAPALI_KURULUMLAR]
    from piyasa import yuv
    for k in bulunan:
        for alan in ("giris_capa", "sl_capa", "tp_capa"):
            k[alan] = yuv(k[alan]) if k[alan] is not None else None
    ozet["rejim"] = rejim
    ozet["kurulumlar"] = bulunan or "tanımlı kurulum yok"
    return ozet
