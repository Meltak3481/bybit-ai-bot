"""
FINAL BACKTEST — ETH + DOGE
ETH:  Dinamik TP | BB:0.25 Hac:1.5 SL:3.5% MACD:12,26,9
DOGE: Dinamik TP | BB:0.15 Hac:2.0 SL:2.5% MACD:8,21,5 + SuperTrend(7,4.0)
1H/2H/1A/3A otomatik test
"""
import requests
import pandas as pd
import numpy as np

COIN_PARAMS = {
    "ETHUSDT": {
        "bb":0.25,"hac":1.5,"sl":0.035,"macd":(12,26,9),
        "dinamik_tp":True,"st":False,"st_period":7,"st_mult":4.0,
        "label":"Dinamik TP | BB:0.25 SL:3.5% MACD:12,26,9"
    },
    "DOGEUSDT": {
        "bb":0.15,"hac":2.0,"sl":0.025,"macd":(8,21,5),
        "dinamik_tp":True,"st":True,"st_period":7,"st_mult":4.0,
        "label":"Dinamik TP + ST(7,4.0) | BB:0.15 SL:2.5% MACD:8,21,5"
    },
}

PERIYOTLAR = [
    ("1 Hafta",  7),
    ("2 Hafta", 14),
    ("1 Ay",    30),
    ("3 Ay",    90),
]

TP_MAX_CAP = 0.04
SERMAYE    = 100
KALDIRAC   = 10

def veri_getir(symbol, interval, gun):
    url = "https://api.bybit.com/v5/market/kline"
    mum_gun = (24*60)//int(interval)
    toplam  = gun * mum_gun
    parcalar = []; son_zaman = None
    while toplam > 0:
        limit  = min(1000, toplam)
        params = {"category":"linear","symbol":symbol,"interval":str(interval),"limit":limit}
        if son_zaman: params["end"] = son_zaman
        r    = requests.get(url, params=params, timeout=15)
        data = r.json()["result"]["list"]
        if not data: break
        df = pd.DataFrame(data, columns=["Time","Open","High","Low","Close","Vol","Turn"])
        df = df.astype(float)
        df["Time"] = pd.to_datetime(df["Time"], unit="ms")
        df = df.iloc[::-1].reset_index(drop=True)
        parcalar.append(df)
        son_zaman = int(df["Time"].iloc[0].timestamp()*1000)-1
        toplam -= limit
        if len(data) < limit: break
    if not parcalar: return pd.DataFrame()
    sonuc = pd.concat(parcalar[::-1], ignore_index=True)
    return sonuc.drop_duplicates(subset="Time").sort_values("Time").reset_index(drop=True)

def macd_histogram(close, fast=12, slow=26, signal=9):
    e1 = close.ewm(span=fast, adjust=False).mean()
    e2 = close.ewm(span=slow, adjust=False).mean()
    ml = e1 - e2
    return ml - ml.ewm(span=signal, adjust=False).mean()

def bb_hesapla(close, period=20, std=2.0):
    mid   = close.rolling(period).mean()
    s     = close.rolling(period).std()
    upper = mid + s*std
    lower = mid - s*std
    pctb  = (close - lower) / (upper - lower)
    return upper, mid, lower, pctb

def supertrend_hesapla(high, low, close, period=7, mult=4.0):
    tr = pd.concat([
        high - low,
        (high - close.shift(1)).abs(),
        (low  - close.shift(1)).abs()
    ], axis=1).max(axis=1)
    atr   = tr.ewm(span=period, adjust=False).mean()
    hl2   = (high + low) / 2
    upper = hl2 + mult * atr
    lower = hl2 - mult * atr
    trend = pd.Series(0, index=close.index)
    f_up  = upper.copy()
    f_lo  = lower.copy()
    for i in range(1, len(close)):
        if pd.isna(atr.iloc[i]):
            trend.iloc[i] = -1; continue
        f_up.iloc[i] = upper.iloc[i] if upper.iloc[i] < f_up.iloc[i-1] or close.iloc[i-1] > f_up.iloc[i-1] else f_up.iloc[i-1]
        f_lo.iloc[i] = lower.iloc[i] if lower.iloc[i] > f_lo.iloc[i-1] or close.iloc[i-1] < f_lo.iloc[i-1] else f_lo.iloc[i-1]
        prev = trend.iloc[i-1] if i > 1 else 1
        if   prev == -1 and close.iloc[i] > f_up.iloc[i]: trend.iloc[i] = 1
        elif prev ==  1 and close.iloc[i] < f_lo.iloc[i]: trend.iloc[i] = -1
        else: trend.iloc[i] = prev
    return trend

def backtest(df15, df1h, p):
    fast, slow, sig = p["macd"]
    hist15  = macd_histogram(df15['Close'], fast, slow, sig)
    upper15, mid15, lower15, pctb15 = bb_hesapla(df15['Close'])
    vol_avg = df15['Vol'].rolling(10).mean()

    # SuperTrend 1H
    st1h = None
    if p["st"] and df1h is not None and len(df1h) > p["st_period"]*2:
        st1h = supertrend_hesapla(df1h['High'], df1h['Low'], df1h['Close'],
                                   p["st_period"], p["st_mult"])

    tp_s = sl_s = 0
    net  = 0.0
    acik = None
    i    = 30

    while i < len(df15) - 2:
        if acik:
            h,l,o = float(df15['High'].iloc[i]),float(df15['Low'].iloc[i]),float(df15['Open'].iloc[i])
            tp,sl,yon = acik['tp'],acik['sl'],acik['yon']
            sh = l<=sl if yon=="LONG" else h>=sl
            th = h>=tp if yon=="LONG" else l<=tp
            kap = None
            if sh and th: kap = "SL" if abs(o-sl)<abs(o-tp) else "TP"
            elif sh: kap="SL"
            elif th: kap="TP"
            if kap:
                if kap=="TP":
                    pnl = abs(acik['tp']-acik['giris'])/acik['giris']*KALDIRAC*SERMAYE
                    tp_s+=1
                else:
                    pnl = -p["sl"]*KALDIRAC*SERMAYE
                    sl_s+=1
                net+=pnl; acik=None
            i+=1; continue

        h_s=float(hist15.iloc[i]); h_o=float(hist15.iloc[i-1]); h_e=float(hist15.iloc[i-2])
        pb=float(pctb15.iloc[i]); v=float(df15['Vol'].iloc[i])
        va=float(vol_avg.iloc[i]) if not pd.isna(vol_avg.iloc[i]) else 0
        zaman = df15['Time'].iloc[i]

        hok = va>0 and v>va*p["hac"]
        ld  = (h_o<0 and h_s>0) or (h_e<h_o<0)
        sd  = (h_o>0 and h_s<0) or (h_e>h_o>0)

        # SuperTrend filtre
        st_long = st_short = True
        if p["st"] and st1h is not None:
            h1_mask = df1h['Time'] <= zaman
            if h1_mask.sum() > 0:
                sv = int(st1h[h1_mask].iloc[-1])
                st_long  = (sv == 1)
                st_short = (sv == -1)

        sinyal = None
        if pb<=p["bb"] and ld and hok and st_long:        sinyal="LONG"
        elif pb>=(1-p["bb"]) and sd and hok and st_short: sinyal="SHORT"

        if sinyal:
            giris = float(df15['Open'].iloc[i+1])
            sl_v  = round(giris*(1-p["sl"]) if sinyal=="LONG" else giris*(1+p["sl"]),6)
            if sinyal=="LONG":
                tp_or = min((float(upper15.iloc[i])-giris)/giris, TP_MAX_CAP)
            else:
                tp_or = min((giris-float(lower15.iloc[i]))/giris, TP_MAX_CAP)
            tp_or = max(tp_or, 0.005)
            tp_v  = round(giris*(1+tp_or) if sinyal=="LONG" else giris*(1-tp_or),6)
            acik  = {"yon":sinyal,"giris":giris,"tp":tp_v,"sl":sl_v}
        i+=1

    top = tp_s+sl_s
    wr  = tp_s/top*100 if top>0 else 0
    return tp_s, sl_s, wr, net

# ── VERİ ÇEK ─────────────────────────────────────────────────
print("="*65)
print("  FINAL BACKTEST — ETH (Dinamik) + DOGE (Dinamik+ST)")
print("="*65)
print("\nVeriler cekiliyor...")

cache = {}
max_gun = max(g for _,g in PERIYOTLAR)
for coin in COIN_PARAMS:
    print(f"  {coin}...", end=" ", flush=True)
    df15 = veri_getir(coin, "15", max_gun)
    df1h = veri_getir(coin, "60", max_gun)
    cache[coin] = {"df15":df15,"df1h":df1h}
    print(f"15m:{len(df15)} 1H:{len(df1h)} mum")

# ── TEST ─────────────────────────────────────────────────────
for coin, p in COIN_PARAMS.items():
    print(f"\n{'─'*65}")
    print(f"  {coin}")
    print(f"  {p['label']}")
    print(f"{'─'*65}")
    print(f"  {'PERIYOT':<10} {'ISLEM':>6} {'TP':>4} {'SL':>4} {'WIN%':>6} {'NET':>10} {'100$→':>8}")
    print(f"  {'-'*55}")

    df15_full = cache[coin]["df15"]
    df1h_full = cache[coin]["df1h"]

    for isim, gun in PERIYOTLAR:
        # Son N gunluk dilimi al
        kesim15 = len(df15_full) - gun*(24*60//15)
        kesim1h = len(df1h_full) - gun*24
        df15 = df15_full.iloc[max(0,kesim15):].reset_index(drop=True)
        df1h = df1h_full.iloc[max(0,kesim1h):].reset_index(drop=True)

        tp_s,sl_s,wr,net = backtest(df15, df1h, p)
        top = tp_s+sl_s
        net_str = f"{net:+.1f}$"
        ser_str = f"{100+net:.1f}$"
        print(f"  {isim:<10} {top:>6} {tp_s:>4} {sl_s:>4} {wr:>5.0f}% {net_str:>10} {ser_str:>8}")

# ── ÖZET ─────────────────────────────────────────────────────
print(f"\n{'='*65}")
print(f"  ÖZET — ETH + DOGE birlikte")
print(f"{'='*65}")
print(f"  {'PERIYOT':<10} {'ETH NET':>10} {'DOGE NET':>10} {'TOPLAM':>10} {'100$→':>8}")
print(f"  {'-'*50}")

for isim, gun in PERIYOTLAR:
    toplam_net = 0
    coin_nets  = {}
    for coin, p in COIN_PARAMS.items():
        df15_full = cache[coin]["df15"]
        df1h_full = cache[coin]["df1h"]
        kesim15 = len(df15_full) - gun*(24*60//15)
        kesim1h = len(df1h_full) - gun*24
        df15 = df15_full.iloc[max(0,kesim15):].reset_index(drop=True)
        df1h = df1h_full.iloc[max(0,kesim1h):].reset_index(drop=True)
        _,_,_,net = backtest(df15, df1h, p)
        coin_nets[coin] = net
        toplam_net += net

    eth_s  = f"{coin_nets['ETHUSDT']:+.1f}$"
    doge_s = f"{coin_nets['DOGEUSDT']:+.1f}$"
    top_s  = f"{toplam_net:+.1f}$"
    ser_s  = f"{100+toplam_net:.1f}$"
    print(f"  {isim:<10} {eth_s:>10} {doge_s:>10} {top_s:>10} {ser_s:>8}")

print(f"{'='*65}")
