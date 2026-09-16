"""
ETH MOMENTUM İNDİKATÖR TESTİ
Mevcut BB:0.25 Hac:1.5 SL:4.0% Dinamik TP üzerine:

1. MACD farklı hız ayarları (3 kombinasyon)
2. PPO — MACD gibi ama normalize (fiyattan bağımsız)
3. DEMA Cross — çift EMA çaprazı, MACD'den hızlı

Hedef: 1 ayda 40-60 işlem, %80+ win rate
"""
import requests
import pandas as pd
import numpy as np

BB_ESIK   = 0.25
HAC_CARP  = 1.5
SL_ORAN   = 0.040
TP_MAX    = 0.04
SERMAYE   = 100
KALDIRAC  = 10

PERIYOTLAR = [("1 Hafta",7),("2 Hafta",14),("1 Ay",30),("3 Ay",90)]

# Test edilecek momentum indikatörleri
MOMENTUM_SISTEMLER = [
    {
        "label": "MACD (12,26,9) — MEVCUT",
        "tip": "macd", "params": (12,26,9)
    },
    {
        "label": "MACD (8,17,9) — Orta hız",
        "tip": "macd", "params": (8,17,9)
    },
    {
        "label": "MACD (5,13,8) — Hızlı",
        "tip": "macd", "params": (5,13,8)
    },
    {
        "label": "MACD (3,10,6) — Çok hızlı",
        "tip": "macd", "params": (3,10,6)
    },
    {
        "label": "PPO (12,26,9) — Normalize MACD",
        "tip": "ppo", "params": (12,26,9)
    },
    {
        "label": "PPO (5,13,8) — Hızlı normalize",
        "tip": "ppo", "params": (5,13,8)
    },
    {
        "label": "DEMA Cross (9,21) — Çift EMA",
        "tip": "dema", "params": (9,21)
    },
    {
        "label": "DEMA Cross (5,13) — Hızlı çift EMA",
        "tip": "dema", "params": (5,13)
    },
]

def veri_getir(symbol, interval, gun):
    url = "https://api.bybit.com/v5/market/kline"
    mum_gun = (24*60)//int(interval)
    toplam  = gun * mum_gun
    parcalar = []; son_zaman = None
    while toplam > 0:
        limit  = min(1000, toplam)
        params = {"category":"linear","symbol":symbol,
                  "interval":str(interval),"limit":limit}
        if son_zaman: params["end"] = son_zaman
        r    = requests.get(url, params=params, timeout=15)
        data = r.json()["result"]["list"]
        if not data: break
        df = pd.DataFrame(data,
             columns=["Time","Open","High","Low","Close","Vol","Turn"])
        df = df.astype(float)
        df["Time"] = pd.to_datetime(df["Time"], unit="ms")
        df = df.iloc[::-1].reset_index(drop=True)
        parcalar.append(df)
        son_zaman = int(df["Time"].iloc[0].timestamp()*1000)-1
        toplam -= limit
        if len(data) < limit: break
    if not parcalar: return pd.DataFrame()
    s = pd.concat(parcalar[::-1], ignore_index=True)
    return s.drop_duplicates(subset="Time").sort_values("Time").reset_index(drop=True)

def bb_hesapla(close, period=20, std=2.0):
    mid = close.rolling(period).mean()
    s   = close.rolling(period).std()
    return mid+s*std, mid, mid-s*std, (close-(mid-s*std))/(s*std*2)

def hesapla_momentum(close, tip, params):
    """
    MACD:  histogram — negatiften pozitife dönüş = LONG sinyal
    PPO:   MACD gibi ama (fast-slow)/slow*100 — normalize
    DEMA:  Çift EMA çaprazı — fast_dema > slow_dema = bullish
           histogram = fast_dema - slow_dema
    """
    if tip == "macd":
        fast, slow, sig = params
        e1 = close.ewm(span=fast, adjust=False).mean()
        e2 = close.ewm(span=slow, adjust=False).mean()
        ml = e1 - e2
        return ml - ml.ewm(span=sig, adjust=False).mean()

    elif tip == "ppo":
        fast, slow, sig = params
        e1 = close.ewm(span=fast, adjust=False).mean()
        e2 = close.ewm(span=slow, adjust=False).mean()
        ppo_line   = (e1 - e2) / e2 * 100  # normalize
        signal_line = ppo_line.ewm(span=sig, adjust=False).mean()
        return ppo_line - signal_line  # histogram

    elif tip == "dema":
        fast_p, slow_p = params
        # DEMA = 2*EMA - EMA(EMA)
        def dema(s, p):
            e1 = s.ewm(span=p, adjust=False).mean()
            e2 = e1.ewm(span=p, adjust=False).mean()
            return 2*e1 - e2
        fd = dema(close, fast_p)
        sd = dema(close, slow_p)
        return fd - sd  # histogram gibi kullan

def run(df, hist, upper, lower, pctb, vol_avg):
    """Gerçek işlem — TP/SL kapanmadan yeni sinyal yok"""
    tp_s = sl_s = 0
    net  = 0.0
    acik = None
    i    = 50  # daha fazla warmup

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
            elif sh: kap="SL"
            elif th: kap="TP"
            if kap:
                if kap=="TP":
                    pnl = abs(acik["tp"]-acik["giris"])/acik["giris"]*KALDIRAC*SERMAYE
                    tp_s+=1
                else:
                    pnl = -SL_ORAN*KALDIRAC*SERMAYE
                    sl_s+=1
                net+=pnl; acik=None
            i+=1; continue

        h_s = float(hist.iloc[i])
        h_o = float(hist.iloc[i-1])
        h_e = float(hist.iloc[i-2])
        pb  = float(pctb.iloc[i])
        v   = float(df["Vol"].iloc[i])
        va  = float(vol_avg.iloc[i]) if not pd.isna(vol_avg.iloc[i]) else 0

        hok = va>0 and v>va*HAC_CARP
        # Dönüş sinyali — önceki negatif simdi pozitif VEYA
        # önceki negatiften daha az negatif (hazırlanıyor)
        ld = (h_o<0 and h_s>0) or (h_e<h_o<0)
        sd = (h_o>0 and h_s<0) or (h_e>h_o>0)

        sinyal = None
        if pb<=BB_ESIK and ld and hok:        sinyal="LONG"
        elif pb>=(1-BB_ESIK) and sd and hok:  sinyal="SHORT"

        if sinyal:
            giris = float(df["Open"].iloc[i+1])
            sl_v  = round(giris*(1-SL_ORAN) if sinyal=="LONG" else giris*(1+SL_ORAN),6)
            if sinyal=="LONG":
                tp_or = min((float(upper.iloc[i])-giris)/giris, TP_MAX)
            else:
                tp_or = min((giris-float(lower.iloc[i]))/giris, TP_MAX)
            tp_or = max(tp_or, 0.005)
            tp_v  = round(giris*(1+tp_or) if sinyal=="LONG" else giris*(1-tp_or),6)
            acik  = {"yon":sinyal,"giris":giris,"tp":tp_v,"sl":sl_v}
        i+=1

    top = tp_s+sl_s
    wr  = tp_s/top*100 if top>0 else 0
    return {"tp":tp_s,"sl":sl_s,"wr":wr,"net":net,"top":top}

# VERİ
print("="*75)
print("  ETH MOMENTUM TESTİ — MACD varyantları + PPO + DEMA")
print(f"  BB:{BB_ESIK} Hac:{HAC_CARP} SL:{SL_ORAN*100:.0f}% Dinamik TP")
print("="*75)

print(f"\n  Veri cekiliyor...", end=" ", flush=True)
df_full   = veri_getir("ETHUSDT", "15", 90)
upper_f, _, lower_f, pctb_f = bb_hesapla(df_full["Close"])
vol_avg_f = df_full["Vol"].rolling(10).mean()
print(f"{len(df_full)} mum")

def dilim(gun):
    n = gun*(24*60//15); idx = max(0,len(df_full)-n)
    return (df_full.iloc[idx:].reset_index(drop=True),
            upper_f.iloc[idx:].reset_index(drop=True),
            lower_f.iloc[idx:].reset_index(drop=True),
            pctb_f.iloc[idx:].reset_index(drop=True),
            vol_avg_f.iloc[idx:].reset_index(drop=True))

# HER SİSTEM
for sys in MOMENTUM_SISTEMLER:
    hist_f = hesapla_momentum(df_full["Close"], sys["tip"], sys["params"])

    print(f"\n{'─'*75}")
    print(f"  {sys['label']}")
    print(f"  {'─'*72}")
    print(f"  {'PERIYOT':<10} {'ISL':>5} {'TP':>4} {'SL':>4} {'WIN%':>6} {'NET':>10} {'G/ISL':>6}")
    print(f"  {'.'*55}")

    for isim,gun in PERIYOTLAR:
        df,up,lo,pb,va = dilim(gun)
        n = gun*(24*60//15); idx = max(0,len(df_full)-n)
        hist = hist_f.iloc[idx:].reset_index(drop=True)
        s = run(df,hist,up,lo,pb,va)
        hedef = " ✅" if (s['top']>=50 and gun==30) else (" 🎯" if (s['top']>=35 and gun==30) else "")
        print(f"  {isim:<10} {s['top']:>5} {s['tp']:>4} {s['sl']:>4} {s['wr']:>5.0f}% {s['net']:>+9.1f}$ {s['top']/gun:>5.1f}/g{hedef}")

# ÖZET
print(f"\n{'='*75}")
print(f"  ÖZET — 1 AY ve 3 AY")
print(f"{'='*75}")
print(f"  {'İNDİKATÖR':<30} {'── 1 AY ──':^25} {'── 3 AY ──':^25}")
print(f"  {'':30} {'ISL':>4} {'WIN%':>5} {'NET':>9} {'G/ISL':>6} {'ISL':>4} {'WIN%':>5} {'NET':>9} {'G/ISL':>6}")
print(f"  {'─'*72}")

en_iyi_1ay = None
en_iyi_3ay = None

for sys in MOMENTUM_SISTEMLER:
    hist_f = hesapla_momentum(df_full["Close"], sys["tip"], sys["params"])

    r1 = None; r3 = None
    for isim,gun in [(None,30),(None,90)]:
        df,up,lo,pb,va = dilim(gun)
        n = gun*(24*60//15); idx = max(0,len(df_full)-n)
        hist = hist_f.iloc[idx:].reset_index(drop=True)
        s = run(df,hist,up,lo,pb,va)
        if gun==30: r1=s
        else: r3=s

    label = sys["label"][:28]
    h1 = " ✅" if r1['top']>=50 else (" 🎯" if r1['top']>=35 else "")
    print(f"  {label:<30} {r1['top']:>4} {r1['wr']:>4.0f}% {r1['net']:>+8.0f}$ {r1['top']/30:>5.1f}/g {r3['top']:>4} {r3['wr']:>4.0f}% {r3['net']:>+8.0f}$ {r3['top']/90:>5.1f}/g{h1}")

    if en_iyi_1ay is None or r1["net"] > en_iyi_1ay["net"]:
        en_iyi_1ay = {**r1, "label": sys["label"]}
    if en_iyi_3ay is None or r3["net"] > en_iyi_3ay["net"]:
        en_iyi_3ay = {**r3, "label": sys["label"]}

print(f"\n  🏆 1 AY EN İYİ: {en_iyi_1ay['label']}")
print(f"     {en_iyi_1ay['top']} işlem | %{en_iyi_1ay['wr']:.0f} win | {en_iyi_1ay['net']:+.0f}$")
print(f"\n  🏆 3 AY EN İYİ: {en_iyi_3ay['label']}")
print(f"     {en_iyi_3ay['top']} işlem | %{en_iyi_3ay['wr']:.0f} win | {en_iyi_3ay['net']:+.0f}$")
print(f"{'='*75}")
