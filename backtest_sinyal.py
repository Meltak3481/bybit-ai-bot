"""
ETH SİNYAL ARTIRMA TESTİ
BB ve Hacim kombinasyonları — 50+ işlem hedefi
SL: 4.0% sabit | MACD:12,26,9 | Dinamik TP
"""
import requests
import pandas as pd
import numpy as np

MACD_PARAMS = (12, 26, 9)
SL_ORAN     = 0.040
TP_MAX_CAP  = 0.04
SERMAYE     = 100
KALDIRAC    = 10

KOMBINASYONLAR = [
    {"bb": 0.25, "hac": 1.5, "label": "BB:0.25 Hac:1.5 (MEVCUT)"},
    {"bb": 0.25, "hac": 1.2, "label": "BB:0.25 Hac:1.2"},
    {"bb": 0.25, "hac": 1.0, "label": "BB:0.25 Hac:1.0"},
    {"bb": 0.30, "hac": 1.5, "label": "BB:0.30 Hac:1.5"},
    {"bb": 0.30, "hac": 1.2, "label": "BB:0.30 Hac:1.2"},
    {"bb": 0.30, "hac": 1.0, "label": "BB:0.30 Hac:1.0"},
]

PERIYOTLAR = [("1 Hafta",7),("2 Hafta",14),("1 Ay",30),("3 Ay",90)]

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
    return (e1-e2) - (e1-e2).ewm(span=signal, adjust=False).mean()

def bb_hesapla(close, period=20, std=2.0):
    mid = close.rolling(period).mean()
    s   = close.rolling(period).std()
    return mid+s*std, mid, mid-s*std, (close-(mid-s*std))/(s*std*2)

def run(df, hist, upper, lower, pctb, vol_avg, bb_esik, hac_carp):
    tp_s = sl_s = 0
    net  = 0.0
    acik = None
    i    = 40

    while i < len(df) - 2:
        if acik:
            h = float(df["High"].iloc[i])
            l = float(df["Low"].iloc[i])
            o = float(df["Open"].iloc[i])
            tp, sl, yon = acik["tp"], acik["sl"], acik["yon"]
            sh = l<=sl if yon=="LONG" else h>=sl
            th = h>=tp if yon=="LONG" else l<=tp
            kap = None
            if sh and th: kap = "SL" if abs(o-sl)<abs(o-tp) else "TP"
            elif sh: kap = "SL"
            elif th: kap = "TP"
            if kap:
                if kap == "TP":
                    pnl = abs(acik["tp"]-acik["giris"])/acik["giris"]*KALDIRAC*SERMAYE
                    tp_s += 1
                else:
                    pnl = -SL_ORAN*KALDIRAC*SERMAYE
                    sl_s += 1
                net += pnl
                acik = None
            i += 1
            continue

        h_s = float(hist.iloc[i])
        h_o = float(hist.iloc[i-1])
        h_e = float(hist.iloc[i-2])
        pb  = float(pctb.iloc[i])
        v   = float(df["Vol"].iloc[i])
        va  = float(vol_avg.iloc[i]) if not pd.isna(vol_avg.iloc[i]) else 0

        hok = va>0 and v>va*hac_carp
        ld  = (h_o<0 and h_s>0) or (h_e<h_o<0)
        sd  = (h_o>0 and h_s<0) or (h_e>h_o>0)

        sinyal = None
        if pb<=bb_esik and ld and hok:       sinyal = "LONG"
        elif pb>=(1-bb_esik) and sd and hok: sinyal = "SHORT"

        if sinyal:
            giris = float(df["Open"].iloc[i+1])
            sl_v  = round(giris*(1-SL_ORAN) if sinyal=="LONG" else giris*(1+SL_ORAN), 6)
            if sinyal=="LONG":
                tp_or = min((float(upper.iloc[i])-giris)/giris, TP_MAX_CAP)
            else:
                tp_or = min((giris-float(lower.iloc[i]))/giris, TP_MAX_CAP)
            tp_or = max(tp_or, 0.005)
            tp_v  = round(giris*(1+tp_or) if sinyal=="LONG" else giris*(1-tp_or), 6)
            acik  = {"yon":sinyal,"giris":giris,"tp":tp_v,"sl":sl_v}
        i += 1

    top = tp_s+sl_s
    wr  = tp_s/top*100 if top>0 else 0
    return {"tp":tp_s,"sl":sl_s,"wr":wr,"net":net,"top":top}

# VERİ
print("="*72)
print("  ETH SİNYAL ARTIRMA — BB + Hacim Kombinasyonları")
print(f"  SL:{SL_ORAN*100:.1f}% | MACD:12,26,9 | Dinamik TP | Hedef: 50+ islem/ay")
print("="*72)

print(f"\n  Veri cekiliyor...", end=" ", flush=True)
df_full  = veri_getir("ETHUSDT", "15", 90)
print(f"{len(df_full)} mum")

fast,slow,sig = MACD_PARAMS
hist_f    = macd_histogram(df_full["Close"], fast, slow, sig)
upper_f,_,lower_f,pctb_f = bb_hesapla(df_full["Close"])
vol_avg_f = df_full["Vol"].rolling(10).mean()

def dilim(gun):
    n = gun*(24*60//15); idx = max(0,len(df_full)-n)
    return (df_full.iloc[idx:].reset_index(drop=True),
            hist_f.iloc[idx:].reset_index(drop=True),
            upper_f.iloc[idx:].reset_index(drop=True),
            lower_f.iloc[idx:].reset_index(drop=True),
            pctb_f.iloc[idx:].reset_index(drop=True),
            vol_avg_f.iloc[idx:].reset_index(drop=True))

# HER KOMBİNASYON DETAYLI
for kom in KOMBINASYONLAR:
    print(f"\n{'─'*72}")
    print(f"  {kom['label']}  |  SL:{SL_ORAN*100:.1f}%")
    print(f"  {'─'*70}")
    print(f"  {'PERIYOT':<10} {'ISL':>5} {'TP':>4} {'SL':>4} {'WIN%':>6} {'NET':>10} {'GUN/ISL':>8}")
    print(f"  {'.'*58}")
    for isim,gun in PERIYOTLAR:
        df,hist,up,lo,pb,va = dilim(gun)
        s = run(df,hist,up,lo,pb,va,kom["bb"],kom["hac"])
        gun_isl = f"{s['top']/gun:.1f}/g"
        hedef = " ✅50+" if (s['top']>=50 and gun==30) else (" 🎯40+" if (s['top']>=40 and gun==30) else "")
        print(f"  {isim:<10} {s['top']:>5} {s['tp']:>4} {s['sl']:>4} {s['wr']:>5.0f}% {s['net']:>+9.1f}$ {gun_isl:>8}{hedef}")

# ÖZET 1 AY
print(f"\n{'='*72}")
print(f"  ÖZET — 1 AY | Hedef: 50+ işlem, yüksek win%")
print(f"{'='*72}")
print(f"  {'KOMBİNASYON':<24} {'ISL':>5} {'TP':>4} {'SL':>4} {'WIN%':>6} {'NET':>10} {'G/ISL':>6} {'DURUM'}")
print(f"  {'─'*68}")
for kom in KOMBINASYONLAR:
    df,hist,up,lo,pb,va = dilim(30)
    s = run(df,hist,up,lo,pb,va,kom["bb"],kom["hac"])
    if s['top']>=50:   durum="✅ HEDEF"
    elif s['top']>=40: durum="🎯 YAKLAŞTI"
    elif s['top']>=30: durum="▲ DAHA FAZLA"
    else:              durum="❌ AZ"
    print(f"  {kom['label']:<24} {s['top']:>5} {s['tp']:>4} {s['sl']:>4} {s['wr']:>5.0f}% {s['net']:>+9.1f}$ {s['top']/30:>5.1f}/g {durum}")

# ÖZET 3 AY
print(f"\n  3 AY")
print(f"  {'─'*68}")
print(f"  {'KOMBİNASYON':<24} {'ISL':>5} {'TP':>4} {'SL':>4} {'WIN%':>6} {'NET':>10} {'G/ISL':>6}")
print(f"  {'─'*68}")
for kom in KOMBINASYONLAR:
    df,hist,up,lo,pb,va = dilim(90)
    s = run(df,hist,up,lo,pb,va,kom["bb"],kom["hac"])
    print(f"  {kom['label']:<24} {s['top']:>5} {s['tp']:>4} {s['sl']:>4} {s['wr']:>5.0f}% {s['net']:>+9.1f}$ {s['top']/90:>5.1f}/g")

print(f"{'='*72}")
