"""
GRID SEARCH — Her coin için ayrı ayrı optimizasyon
243 kombinasyon × 5 coin = 1215 backtest
"""
import requests
import pandas as pd
import numpy as np
from itertools import product
import sys

# ── TEST PARAMETRELERİ ────────────────────────────────────────
BB_ESIKLER   = [0.15, 0.20, 0.25]
HACIM_CARPAN = [1.5,  2.0,  2.5]
TP_ORANLAR   = [0.010, 0.015, 0.020]
SL_ORANLAR   = [0.025, 0.030, 0.035]
MACD_PARAMS  = [
    (5,  13, 8),   # hizli scalping
    (8,  21, 5),   # orta
    (12, 26, 9),   # standart
]
COINLER  = ["BTCUSDT", "ETHUSDT", "XRPUSDT", "SOLUSDT", "DOGEUSDT"]
SERMAYE  = 100
KALDIRAC = 10

# Kac gunluk veri? Komut satirindan al: python3 optimize.py 90
# Varsayilan: 30 gun
GUN = int(sys.argv[1]) if len(sys.argv) > 1 else 30
# ─────────────────────────────────────────────────────────────

def veri_getir(symbol, interval, gun=30):
    url       = "https://api.bybit.com/v5/market/kline"
    mum_gun   = (24 * 60) // int(interval)
    toplam    = gun * mum_gun
    parcalar  = []
    son_zaman = None
    while toplam > 0:
        limit  = min(1000, toplam)
        params = {"category":"linear","symbol":symbol,
                  "interval":str(interval),"limit":limit}
        if son_zaman:
            params["end"] = son_zaman
        r    = requests.get(url, params=params, timeout=15)
        data = r.json()["result"]["list"]
        if not data: break
        df = pd.DataFrame(data, columns=["Time","Open","High","Low","Close","Vol","Turn"])
        df = df.astype(float)
        df["Time"] = pd.to_datetime(df["Time"], unit="ms")
        df = df.iloc[::-1].reset_index(drop=True)
        parcalar.append(df)
        son_zaman = int(df["Time"].iloc[0].timestamp() * 1000) - 1
        toplam   -= limit
        if len(data) < limit: break
    if not parcalar:
        return pd.DataFrame()
    sonuc = pd.concat(parcalar[::-1], ignore_index=True)
    return sonuc.drop_duplicates(subset="Time").sort_values("Time").reset_index(drop=True)

def macd_histogram(close, fast=12, slow=26, signal=9):
    e1 = close.ewm(span=fast, adjust=False).mean()
    e2 = close.ewm(span=slow, adjust=False).mean()
    ml = e1 - e2
    return ml - ml.ewm(span=signal, adjust=False).mean()

def bb_pctb(close, period=20, std=2.0):
    mid = close.rolling(period).mean()
    s   = close.rolling(period).std()
    return (close - (mid - s*std)) / (s*std*2)

def backtest_tek(df15, pctb15, hist15, bb_esik, hacim_carp, tp_oran, sl_oran):
    vol_avg   = df15['Vol'].rolling(10).mean()
    tp_sayisi = sl_sayisi = 0
    acik_poz  = None
    i = 30

    while i < len(df15) - 2:
        if acik_poz:
            h = float(df15['High'].iloc[i])
            l = float(df15['Low'].iloc[i])
            o = float(df15['Open'].iloc[i])
            tp, sl, yon = acik_poz['tp'], acik_poz['sl'], acik_poz['yon']

            if yon == "LONG":
                sh, th = l <= sl, h >= tp
            else:
                sh, th = h >= sl, l <= tp

            kap = None
            if sh and th: kap = "SL" if abs(o-sl) < abs(o-tp) else "TP"
            elif sh: kap = "SL"
            elif th: kap = "TP"

            if kap:
                if kap == "TP": tp_sayisi += 1
                else:           sl_sayisi += 1
                acik_poz = None
            i += 1
            continue

        h_sim = float(hist15.iloc[i])
        h_onc = float(hist15.iloc[i-1])
        h_evv = float(hist15.iloc[i-2])
        p     = float(pctb15.iloc[i])
        v     = float(df15['Vol'].iloc[i])
        va    = float(vol_avg.iloc[i]) if not pd.isna(vol_avg.iloc[i]) else 0

        hacim_ok    = va > 0 and v > va * hacim_carp
        long_donus  = (h_onc < 0 and h_sim > 0) or (h_evv < h_onc < 0)
        short_donus = (h_onc > 0 and h_sim < 0) or (h_evv > h_onc > 0)

        sinyal = None
        if p <= bb_esik and long_donus and hacim_ok:
            sinyal = "LONG"
        elif p >= (1 - bb_esik) and short_donus and hacim_ok:
            sinyal = "SHORT"

        if sinyal:
            giris = float(df15['Open'].iloc[i+1])
            tp    = round(giris*(1+tp_oran) if sinyal=="LONG" else giris*(1-tp_oran), 6)
            sl    = round(giris*(1-sl_oran) if sinyal=="LONG" else giris*(1+sl_oran), 6)
            acik_poz = {"yon": sinyal, "tp": tp, "sl": sl}
        i += 1

    return tp_sayisi, sl_sayisi

# ── VERİYİ ÖN BELLEĞE AL ────────────────────────────────────
print("=" * 70)
print("  VERİ ÇEKİLİYOR — {GUN} günlük her coin...")
print("=" * 70)
cache = {}
for coin in COINLER:
    print(f"  {coin}...", end=" ", flush=True)
    df15   = veri_getir(coin, "15", gun=GUN)
    pctb15 = bb_pctb(df15['Close'])
    macd_cache = {}
    for (f,s,sg) in MACD_PARAMS:
        macd_cache[(f,s,sg)] = macd_histogram(df15['Close'], f, s, sg)
    cache[coin] = {"df15": df15, "pctb15": pctb15, "macd_cache": macd_cache}
    print(f"{len(df15)} mum")

# ── HER COİN İÇİN AYRI GRID SEARCH ─────────────────────────
toplam_k = len(BB_ESIKLER)*len(HACIM_CARPAN)*len(TP_ORANLAR)*len(SL_ORANLAR)*len(MACD_PARAMS)
print(f"\n{toplam_k} kombinasyon × {len(COINLER)} coin = {toplam_k*len(COINLER)} backtest\n")

en_iyiler = {}  # Her coin icin en iyi parametre

for coin in COINLER:
    print(f"\n{'─'*70}")
    print(f"  {coin} OPTİMİZASYONU")
    print(f"{'─'*70}")

    d       = cache[coin]
    df15    = d["df15"]
    pctb15  = d["pctb15"]
    sonuclar = []
    k = 0

    for bb, hac, tp_or, sl_or, (mf, ms, msig) in product(
        BB_ESIKLER, HACIM_CARPAN, TP_ORANLAR, SL_ORANLAR, MACD_PARAMS
    ):
        k += 1
        hist15 = d["macd_cache"][(mf, ms, msig)]
        tp_s, sl_s = backtest_tek(df15, pctb15, hist15, bb, hac, tp_or, sl_or)
        toplam = tp_s + sl_s
        wr  = tp_s / toplam * 100 if toplam > 0 else 0
        net = (tp_s * tp_or - sl_s * sl_or) * KALDIRAC * SERMAYE

        sonuclar.append({
            "bb": bb, "hac": hac, "tp": tp_or, "sl": sl_or,
            "macd": f"{mf},{ms},{msig}",
            "toplam": toplam, "tp_s": tp_s, "sl_s": sl_s,
            "wr": wr, "net": net
        })

    sonuclar.sort(key=lambda x: x['net'], reverse=True)

    # En iyi 10
    print(f"  {'BB':>5} {'HAC':>5} {'TP':>6} {'SL':>6} {'MACD':>9} {'ISLEM':>6} {'TP':>4} {'SL':>4} {'WIN%':>5} {'NET':>9}")
    print(f"  {'-'*68}")
    for s in sonuclar[:10]:
        n = f"+{s['net']:.0f}$" if s['net'] >= 0 else f"{s['net']:.0f}$"
        print(f"  {s['bb']:>5.2f} {s['hac']:>5.1f} {s['tp']:>6.3f} {s['sl']:>6.3f} "
              f"{s['macd']:>9} {s['toplam']:>6} {s['tp_s']:>4} {s['sl_s']:>4} "
              f"{s['wr']:>4.0f}% {n:>9}")

    en_iyiler[coin] = sonuclar[0]

# ── GENEL ÖZET ───────────────────────────────────────────────
print(f"\n{'='*70}")
print(f"  🏆 HER COİN İÇİN EN İYİ PARAMETRE")
print(f"{'='*70}")
print(f"  {'COİN':<10} {'BB':>5} {'HAC':>5} {'TP':>6} {'SL':>6} {'MACD':>9} {'WIN%':>6} {'NET':>9}")
print(f"  {'-'*65}")

toplam_net = 0
for coin, s in en_iyiler.items():
    n = f"+{s['net']:.0f}$" if s['net'] >= 0 else f"{s['net']:.0f}$"
    print(f"  {coin:<10} {s['bb']:>5.2f} {s['hac']:>5.1f} {s['tp']:>6.3f} {s['sl']:>6.3f} "
          f"{s['macd']:>9} {s['wr']:>5.0f}% {n:>9}")
    toplam_net += s['net']

print(f"  {'-'*65}")
print(f"  {'5 COİN TOPLAM NET':>45} {toplam_net:>+.0f}$")
print(f"  {'100$ → '+str(GUN)+' gun sonra':>45} {100+toplam_net:>.0f}$")
print(f"{'='*70}")

# Ortak en iyi (5 coinin ortalamasinda en iyi tek parametre seti)
print(f"\n{'='*70}")
print(f"  📊 TÜM COİNLER İÇİN ORTAK EN İYİ PARAMETRE")
print(f"  (Her coinde bu parametreyle toplam net kar)")
print(f"{'='*70}")

ortak = {}
for coin in COINLER:
    d       = cache[coin]
    df15    = d["df15"]
    pctb15  = d["pctb15"]
    for bb, hac, tp_or, sl_or, (mf, ms, msig) in product(
        BB_ESIKLER, HACIM_CARPAN, TP_ORANLAR, SL_ORANLAR, MACD_PARAMS
    ):
        key    = (bb, hac, tp_or, sl_or, mf, ms, msig)
        hist15 = d["macd_cache"][(mf, ms, msig)]
        tp_s, sl_s = backtest_tek(df15, pctb15, hist15, bb, hac, tp_or, sl_or)
        net = (tp_s * tp_or - sl_s * sl_or) * KALDIRAC * SERMAYE
        ortak[key] = ortak.get(key, 0) + net

ortak_sirali = sorted(ortak.items(), key=lambda x: x[1], reverse=True)

print(f"  {'BB':>5} {'HAC':>5} {'TP':>6} {'SL':>6} {'MACD':>9} {'TOPLAM NET':>12}")
print(f"  {'-'*50}")
for (bb,hac,tp,sl,mf,ms,msig), net in ortak_sirali[:10]:
    n = f"+{net:.0f}$" if net >= 0 else f"{net:.0f}$"
    print(f"  {bb:>5.2f} {hac:>5.1f} {tp:>6.3f} {sl:>6.3f} {mf},{ms},{msig:>2} {n:>12}")

best = ortak_sirali[0]
bk   = best[0]
print(f"\n  🥇 ORTAK EN İYİ:")
print(f"     BB:{bk[0]}  Hacim:{bk[1]}x  TP:{bk[2]}  SL:{bk[3]}  MACD:{bk[4]},{bk[5]},{bk[6]}")
print(f"     5 coin toplam net: {best[1]:+.0f}$ ({GUN} gun)")
print(f"{'='*70}")
