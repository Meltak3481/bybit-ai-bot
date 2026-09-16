"""
DOGRULAMA — Backtest adim adim ne yaptiğini göster
Her sinyali detayli yazdir, indikatör degerlerini goster
"""
import requests
import pandas as pd
import numpy as np

def veri_getir(symbol, interval, limit=1000):
    url = "https://api.bybit.com/v5/market/kline"
    r = requests.get(url, params={
        "category": "linear", "symbol": symbol,
        "interval": str(interval), "limit": limit
    }, timeout=15)
    data = r.json()['result']['list']
    df = pd.DataFrame(data, columns=['Time','Open','High','Low','Close','Vol','Turn'])
    df = df.iloc[::-1].reset_index(drop=True).astype(float)
    df['Time'] = pd.to_datetime(df['Time'], unit='ms')
    return df

def macd_histogram(close, fast=12, slow=26, signal=9):
    e1 = close.ewm(span=fast, adjust=False).mean()
    e2 = close.ewm(span=slow, adjust=False).mean()
    ml = e1 - e2
    return ml - ml.ewm(span=signal, adjust=False).mean()

def bb_pctb(close, period=20, std=2.0):
    mid = close.rolling(period).mean()
    s   = close.rolling(period).std()
    return (close - (mid - s*std)) / (s*std*2)

# Sadece BTC, adim adim goster
symbol = "BTCUSDT"
df15 = veri_getir(symbol, "15", 1000)
df1  = veri_getir(symbol, "60", 500)

print(f"BTC 15m veri: {df15['Time'].iloc[0]} → {df15['Time'].iloc[-1]}")
print(f"BTC 1H veri:  {df1['Time'].iloc[0]} → {df1['Time'].iloc[-1]}")
print(f"15m mum sayisi: {len(df15)}")
print(f"1H mum sayisi:  {len(df1)}")
print()

hist15  = macd_histogram(df15['Close'])
pctb15  = bb_pctb(df15['Close'])
hist1h  = macd_histogram(df1['Close'])
vol_avg = df15['Vol'].rolling(10).mean()

# Son 20 mumu detayli goster
print("SON 20 MUM DEGERLERI (BTC 15m):")
print(f"{'ZAMAN':<18} {'CLOSE':>10} {'BB%B':>6} {'MACD15':>10} {'VOL':>10} {'VOLAVG':>10} {'HAC2X':>6}")
print("-" * 80)
for i in range(len(df15)-20, len(df15)):
    z   = df15['Time'].iloc[i].strftime('%m/%d %H:%M')
    c   = df15['Close'].iloc[i]
    p   = pctb15.iloc[i]
    h   = hist15.iloc[i]
    v   = df15['Vol'].iloc[i]
    va  = vol_avg.iloc[i]
    hac = "EVET" if (va > 0 and v > va * 2.0) else "yok"
    bb  = "ALT!" if p <= 0.15 else ("UST!" if p >= 0.85 else "orta")
    print(f"{z:<18} {c:>10.2f} {p:>6.3f} {h:>10.5f} {v:>10.0f} {va:>10.0f} {hac:>6} {bb}")

print()
print("SINYAL TARANAN MUMLAR (BB kosulu saglayan):")
print("-" * 80)
kosul_sayac = 0
for i in range(30, len(df15)-2):
    p  = float(pctb15.iloc[i])
    if not (p <= 0.15 or p >= 0.85):
        continue
    kosul_sayac += 1
    h_sim = float(hist15.iloc[i])
    h_onc = float(hist15.iloc[i-1])
    h_evv = float(hist15.iloc[i-2])
    v     = float(df15['Vol'].iloc[i])
    va    = float(vol_avg.iloc[i]) if not pd.isna(vol_avg.iloc[i]) else 0
    zaman = df15['Time'].iloc[i]

    h1_mask = df1['Time'] <= zaman
    h1_val  = float(hist1h[h1_mask].iloc[-1]) if h1_mask.sum() >= 3 else 0

    hacim_ok    = va > 0 and v > va * 2.0
    long_donus  = (h_onc < 0 and h_sim > 0) or (h_evv < h_onc < 0)
    short_donus = (h_onc > 0 and h_sim < 0) or (h_evv > h_onc > 0)
    h1_bull = h1_val > 0
    h1_bear = h1_val < 0

    bolge = "ALT" if p <= 0.15 else "UST"
    macd_d = "DONUS" if ((bolge=="ALT" and long_donus) or (bolge=="UST" and short_donus)) else "yok"
    hac_s  = "EVET" if hacim_ok else "yok"
    h1_s   = "BULL" if h1_bull else ("BEAR" if h1_bear else "NOTR")

    sinyal = None
    if p <= 0.15 and long_donus and hacim_ok and h1_bull:
        sinyal = ">>> LONG SINYAL <<<"
    elif p >= 0.85 and short_donus and hacim_ok and h1_bear:
        sinyal = ">>> SHORT SINYAL <<<"

    engel = ""
    if p <= 0.15 and long_donus and hacim_ok and not h1_bull:
        engel = f"[1H ENGEL: {h1_s}]"
    if p <= 0.15 and not long_donus:
        engel = "[MACD DONUS YOK]"
    if p <= 0.15 and long_donus and not hacim_ok:
        engel = "[HACIM YETERSIZ]"

    print(f"{zaman.strftime('%m/%d %H:%M')} BB:{bolge}({p:.3f}) MACD:{macd_d} HAC:{hac_s} 1H:{h1_s} {sinyal or engel}")

print(f"\nToplam BB kosulu saglayan mum: {kosul_sayac}")
