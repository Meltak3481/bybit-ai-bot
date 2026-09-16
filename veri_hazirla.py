"""
Her coin kendi optimize edilmis parametresiyle veri hazirlar
DOGE yok
"""
import requests
import pandas as pd
import numpy as np
import json

COIN_PARAMS = {
    "BTCUSDT":  {"bb": 0.15, "hac": 1.5, "tp": 0.020, "sl": 0.030, "macd": (5, 13, 8)},
    "ETHUSDT":  {"bb": 0.15, "hac": 1.5, "tp": 0.020, "sl": 0.035, "macd": (12, 26, 9)},
    "XRPUSDT":  {"bb": 0.15, "hac": 1.5, "tp": 0.015, "sl": 0.035, "macd": (12, 26, 9)},
    "SOLUSDT":  {"bb": 0.15, "hac": 1.5, "tp": 0.020, "sl": 0.035, "macd": (5, 13, 8)},
}

def veri_getir(symbol, interval, gun=60):
    url = "https://api.bybit.com/v5/market/kline"
    mum_gun  = (24 * 60) // int(interval)
    toplam   = gun * mum_gun
    parcalar = []
    son_zaman = None
    while toplam > 0:
        limit  = min(1000, toplam)
        params = {"category":"linear","symbol":symbol,"interval":str(interval),"limit":limit}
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

def bb_bands(close, period=20, std=2.0):
    mid   = close.rolling(period).mean()
    s     = close.rolling(period).std()
    upper = mid + s * std
    lower = mid - s * std
    pctb  = (close - lower) / (upper - lower)
    return upper, mid, lower, pctb

def hesapla(symbol, p):
    df15 = veri_getir(symbol, "15", gun=30)
    fast, slow, sig = p["macd"]
    hist15  = macd_histogram(df15['Close'], fast, slow, sig)
    upper15, mid15, lower15, pctb15 = bb_bands(df15['Close'])
    vol_avg = df15['Vol'].rolling(10).mean()

    mumlar = []
    for i in range(len(df15)):
        mumlar.append({
            "t":      int(df15['Time'].iloc[i].timestamp() * 1000),
            "o":      round(float(df15['Open'].iloc[i]), 4),
            "h":      round(float(df15['High'].iloc[i]), 4),
            "l":      round(float(df15['Low'].iloc[i]), 4),
            "c":      round(float(df15['Close'].iloc[i]), 4),
            "v":      round(float(df15['Vol'].iloc[i]), 2),
            "bb_up":  round(float(upper15.iloc[i]), 4) if not pd.isna(upper15.iloc[i]) else None,
            "bb_mid": round(float(mid15.iloc[i]), 4)   if not pd.isna(mid15.iloc[i])   else None,
            "bb_low": round(float(lower15.iloc[i]), 4) if not pd.isna(lower15.iloc[i]) else None,
            "macd":   round(float(hist15.iloc[i]), 6)  if not pd.isna(hist15.iloc[i])  else 0,
        })

    islemler = []
    acik_poz = None
    i = 30

    while i < len(df15) - 2:
        if acik_poz:
            h = float(df15['High'].iloc[i])
            l = float(df15['Low'].iloc[i])
            o = float(df15['Open'].iloc[i])
            tp, sl, yon = acik_poz['tp'], acik_poz['sl'], acik_poz['yon']
            sl_hit = (l<=sl) if yon=="LONG" else (h>=sl)
            tp_hit = (h>=tp) if yon=="LONG" else (l<=tp)
            kap = None
            if sl_hit and tp_hit: kap = "SL" if abs(o-sl)<abs(o-tp) else "TP"
            elif sl_hit: kap = "SL"
            elif tp_hit: kap = "TP"
            if kap:
                acik_poz['cikis_t'] = int(df15['Time'].iloc[i].timestamp() * 1000)
                acik_poz['sonuc']   = kap
                islemler.append(acik_poz)
                acik_poz = None
            i += 1
            continue

        h_sim = float(hist15.iloc[i])
        h_onc = float(hist15.iloc[i-1])
        h_evv = float(hist15.iloc[i-2])
        pb    = float(pctb15.iloc[i])
        v     = float(df15['Vol'].iloc[i])
        va    = float(vol_avg.iloc[i]) if not pd.isna(vol_avg.iloc[i]) else 0

        hacim_ok    = va > 0 and v > va * p["hac"]
        long_donus  = (h_onc < 0 and h_sim > 0) or (h_evv < h_onc < 0)
        short_donus = (h_onc > 0 and h_sim < 0) or (h_evv > h_onc > 0)

        sinyal = None
        if pb <= p["bb"] and long_donus and hacim_ok:
            sinyal = "LONG"
        elif pb >= (1-p["bb"]) and short_donus and hacim_ok:
            sinyal = "SHORT"

        if sinyal:
            giris = float(df15['Open'].iloc[i+1])
            tp_f  = p["tp"]
            sl_f  = p["sl"]
            tp_v  = round(giris*(1+tp_f) if sinyal=="LONG" else giris*(1-tp_f), 6)
            sl_v  = round(giris*(1-sl_f) if sinyal=="LONG" else giris*(1+sl_f), 6)
            acik_poz = {
                "yon": sinyal,
                "giris_t": int(df15['Time'].iloc[i+1].timestamp() * 1000),
                "giris": round(giris, 4),
                "tp": tp_v, "sl": sl_v,
                "sonuc": "BEKLEMEDE", "cikis_t": None,
            }
        i += 1

    return mumlar, islemler

tum_veri = {}
for coin, params in COIN_PARAMS.items():
    print(f"{coin} ({params['macd']})...", end=" ", flush=True)
    try:
        mumlar, islemler = hesapla(coin, params)
        tum_veri[coin] = {
            "mumlar": mumlar,
            "islemler": islemler,
            "params": {**params, "macd": list(params["macd"])}
        }
        tp = sum(1 for x in islemler if x['sonuc']=='TP')
        sl = sum(1 for x in islemler if x['sonuc']=='SL')
        print(f"{len(mumlar)} mum | {len(islemler)} islem (TP:{tp} SL:{sl})")
    except Exception as e:
        print(f"HATA: {e}")
        tum_veri[coin] = {"mumlar":[], "islemler":[], "params": {**params, "macd": list(params["macd"])}}

with open('backtest_veri.json', 'w') as f:
    json.dump(tum_veri, f)
print("\nbacktest_veri.json olusturuldu!")
print("Simdi: python3 gorsel_olustur_v2.py")
