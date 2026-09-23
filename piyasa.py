"""
Piyasa verisi toplama ve AI'a gidecek özetin hazırlanması.

Seçilen göstergeler ve neden:
  Rejim   : EMA 20/50/200 dizilimi + ADX/DI (4s, 1s)  → trend mi yatay mı
  Momentum: RSI(14), MACD histogram eğimi (1s, 15dk)  → dönüş / zayıflama
  Oynaklık: ATR(14), Bollinger %B ve genişlik yüzdeliği → SL mesafesi, sıkışma
  Hacim   : Göreli hacim, 24s VWAP mesafesi            → teyit, uzama
  Yapı    : 1s swing tepe/dip, 24s ve 7g aralık        → SL/TP seviyeleri
  Türev   : Funding, open interest değişimi, long/short → kalabalık taraf
  Fiyat   : Son 1s ve 15dk mumları                    → mum yapısı
"""
import time
import numpy as np
import pandas as pd
import ai_ayarlar as A
from indikatorler import ema, rsi, atr, macd_histogram, bollinger

ARALIK_MS = {"15": 900_000, "60": 3_600_000, "240": 14_400_000}


def yuv(x, basamak=6):
    """Anlamlı basamağa yuvarla; NaN/None → None."""
    if x is None:
        return None
    x = float(x)
    if not np.isfinite(x):
        return None
    return float(f"{x:.{basamak}g}")


def mumlar(session, sembol, aralik, limit):
    r = session.get_kline(category="linear", symbol=sembol, interval=aralik, limit=limit)
    df = pd.DataFrame(
        r["result"]["list"], columns=["Time", "Open", "High", "Low", "Close", "Vol", "Turn"]
    ).astype(float)
    df = df.iloc[::-1].reset_index(drop=True)
    # Henüz kapanmamış mumu at — tüm göstergeler kapanmış mumlardan hesaplanır
    if df["Time"].iloc[-1] + ARALIK_MS[aralik] > time.time() * 1000:
        df = df.iloc[:-1].reset_index(drop=True)
    return df


def di_adx(df, n=14):
    h, l, c = df["High"], df["Low"], df["Close"]
    yukari, asagi = h.diff(), -l.diff()
    arti_dm = yukari.where((yukari > asagi) & (yukari > 0), 0.0)
    eksi_dm = asagi.where((asagi > yukari) & (asagi > 0), 0.0)
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    atr_ = tr.ewm(alpha=1 / n, min_periods=n).mean()
    arti_di = 100 * arti_dm.ewm(alpha=1 / n, min_periods=n).mean() / atr_
    eksi_di = 100 * eksi_dm.ewm(alpha=1 / n, min_periods=n).mean() / atr_
    dx = 100 * (arti_di - eksi_di).abs() / (arti_di + eksi_di).replace(0, np.nan)
    adx = dx.ewm(alpha=1 / n, min_periods=n).mean()
    return arti_di, eksi_di, adx


def pivotlar(df, pencere=3):
    h, l = df["High"].values, df["Low"].values
    tepeler, dipler = [], []
    for i in range(pencere, len(df) - pencere):
        if h[i] == h[i - pencere:i + pencere + 1].max():
            tepeler.append(h[i])
        if l[i] == l[i - pencere:i + pencere + 1].min():
            dipler.append(l[i])
    return tepeler, dipler


def kompakt_mumlar(df, adet):
    hacim_ort = df["Vol"].rolling(20).mean().shift(1)
    son = df.iloc[-adet:]
    return [
        [yuv(r.Open), yuv(r.High), yuv(r.Low), yuv(r.Close),
         round(float(r.Vol / hacim_ort.loc[i]), 2) if hacim_ort.loc[i] else None]
        for i, r in son.iterrows()
    ]


def donchian(df, giris, cikis):
    """Kırılım stratejisinin kullandığı kanal: son mumlar hariç (kapanmış veriden)."""
    h, l = df["High"], df["Low"]
    return {"ust": yuv(h.iloc[-giris - 1:-1].max()), "alt": yuv(l.iloc[-giris - 1:-1].min()),
            "cikis_ust": yuv(h.iloc[-cikis - 1:-1].max()), "cikis_alt": yuv(l.iloc[-cikis - 1:-1].min())}


def zaman_dilimi_ozeti(df, ema_listesi):
    c = df["Close"]
    fiyat = float(c.iloc[-1])
    arti_di, eksi_di, adx = di_adx(df)
    atr_ = float(atr(df["High"], df["Low"], c).iloc[-1])
    ozet = {f"ema{n}": yuv(ema(c, n).iloc[-1]) for n in ema_listesi}
    ozet.update({
        "rsi": round(float(rsi(c).iloc[-1]), 1),
        "adx": round(float(adx.iloc[-1]), 1),
        "arti_di": round(float(arti_di.iloc[-1]), 1),
        "eksi_di": round(float(eksi_di.iloc[-1]), 1),
        "atr": yuv(atr_),
        "atr_yuzde": round(atr_ / fiyat * 100, 3),
        "macd_hist_yuzde_son3": [round(float(v) / fiyat * 100, 4) for v in macd_histogram(c).iloc[-3:]],
    })
    return ozet


def turev_verisi(session, sembol, ticker):
    turev = {"funding_yuzde": round(float(ticker.get("fundingRate") or 0) * 100, 4)}
    try:
        oi = session.get_open_interest(category="linear", symbol=sembol, intervalTime="1h", limit=25)
        oi = [float(x["openInterest"]) for x in oi["result"]["list"]]  # yeniden eskiye
        turev["oi_degisim_yuzde"] = {
            k: round((oi[0] / oi[i] - 1) * 100, 2) for k, i in (("1s", 1), ("4s", 4), ("24s", 24)) if len(oi) > i
        }
    except Exception:
        pass
    try:
        ls = session.get_long_short_ratio(category="linear", symbol=sembol, period="1h", limit=25)
        ls = ls["result"]["list"]
        oran = lambda x: round(float(x["buyRatio"]) / float(x["sellRatio"]), 2)
        turev["long_short_orani"] = oran(ls[0])
        if len(ls) > 24:
            turev["long_short_orani_24s_once"] = oran(ls[24])
    except Exception:
        pass
    return turev


def coin_verisi(session, sembol):
    """AI'a gidecek özet ve gölge simülasyonu için 15dk mumlarını döndürür."""
    ticker = session.get_tickers(category="linear", symbol=sembol)["result"]["list"][0]
    fiyat = float(ticker["lastPrice"])

    df4s = mumlar(session, sembol, "240", 300)
    df1s = mumlar(session, sembol, "60", 200)
    df15 = mumlar(session, sembol, "15", 200)

    # 15dk'ya özel göstergeler
    c15 = df15["Close"]
    _, _, _, pctb, bw = bollinger(c15)
    tipik = (df15["High"] + df15["Low"] + c15) / 3
    vwap = (tipik * df15["Vol"]).rolling(96).sum() / df15["Vol"].rolling(96).sum()
    hacim_ort = df15["Vol"].iloc[-21:-1].mean()
    ozet15 = zaman_dilimi_ozeti(df15, [20])
    ozet15.update({
        "bb_yuzde_b": round(float(pctb.iloc[-1]), 2),
        "bb_genislik_yuzdelik": round(float((bw.iloc[-120:] <= bw.iloc[-1]).mean() * 100)),
        "hacim_orani": round(float(df15["Vol"].iloc[-1] / hacim_ort), 2) if hacim_ort else None,
        "vwap24s_mesafe_yuzde": round((fiyat / float(vwap.iloc[-1]) - 1) * 100, 2),
    })

    tepeler, dipler = pivotlar(df1s.iloc[-168:])
    son24 = df1s.iloc[-24:]
    son7g = df4s.iloc[-42:]

    # Kırılım stratejisi için 4 saatlik kanal ve hacim teyidi
    hacim_ort4 = df4s["Vol"].iloc[-21:-1].mean()
    ozet4s = zaman_dilimi_ozeti(df4s, [20, 50, 200])
    ozet4s["donchian"] = donchian(df4s, A.KIRILIM_GIRIS_MUM, A.KIRILIM_CIKIS_MUM)
    ozet4s["hacim_orani"] = round(float(df4s["Vol"].iloc[-1] / hacim_ort4), 2) if hacim_ort4 else None
    b_ust, _, b_alt, _, _ = bollinger(df4s["Close"])
    ozet4s["bollinger"] = {"ust": yuv(b_ust.iloc[-1]), "alt": yuv(b_alt.iloc[-1])}

    ozet = {
        "sembol": sembol,
        "fiyat": fiyat,
        "degisim_24s_yuzde": round(float(ticker["price24hPcnt"]) * 100, 2),
        "turev": turev_verisi(session, sembol, ticker),
        "4s": ozet4s,
        "1s": zaman_dilimi_ozeti(df1s, [20, 50]),
        "15dk": ozet15,
        "seviyeler": {
            "direncler": [yuv(x) for x in sorted({t for t in tepeler if t > fiyat})[:3]],
            "destekler": [yuv(x) for x in sorted({d for d in dipler if d < fiyat}, reverse=True)[:3]],
            "yuksek_24s": yuv(son24["High"].max()),
            "dusuk_24s": yuv(son24["Low"].min()),
            "yuksek_7g": yuv(son7g["High"].max()),
            "dusuk_7g": yuv(son7g["Low"].min()),
        },
        "son_mumlar_1s": kompakt_mumlar(df1s, 12),
        "son_mumlar_15dk": kompakt_mumlar(df15, 8),
    }
    # 4 saatlikte MACD gürültülü ve yer kaplıyor; rejim için EMA/ADX yeterli
    ozet["4s"].pop("macd_hist_yuzde_son3")
    import kurulumlar
    return kurulumlar.tara(ozet), df15


def borsa_kurallari(session, semboller):
    kurallar = {}
    for s in semboller:
        i = session.get_instruments_info(category="linear", symbol=s)["result"]["list"][0]
        kurallar[s] = {
            "adim": float(i["lotSizeFilter"]["qtyStep"]),
            "min_miktar": float(i["lotSizeFilter"]["minOrderQty"]),
            "min_deger": float(i["lotSizeFilter"].get("minNotionalValue") or 5),
            "tick": float(i["priceFilter"]["tickSize"]),
        }
    return kurallar
