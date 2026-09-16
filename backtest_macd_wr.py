"""
ETH FINAL — BB + MACD + Williams %R | Tüm SL Oranları
Mevcut: BB:0.25 Hac:1.5 MACD:12,26,9 Dinamik TP
Test: BAZ vs WR Ekli | SL: 0.008, 0.010, 0.015, 0.025, 0.030, 0.035
1H / 2H / 1A / 3A detaylı karşılaştırma
"""
import requests
import pandas as pd
import numpy as np

P = {"bb":0.25,"hac":1.5,"macd":(12,26,9)}
TP_MAX_CAP = 0.04
SERMAYE    = 100
KALDIRAC   = 10
WR_PERIOD  = 21
WR_LONG    = -80
WR_SHORT   = -40

SL_ORANLAR = [0.035, 0.040, 0.045, 0.050]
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

def williams_r(high, low, close, period=14):
    hh = high.rolling(period).max()
    ll  = low.rolling(period).min()
    return -100 * (hh - close) / (hh - ll).replace(0, np.nan)

def run_backtest(df, hist, upper, lower, pctb, vol_avg, wr_ser, use_wr, sl_oran):
    tp_s = sl_s = 0
    net  = 0.0
    acik = None
    i    = 40

    while i < len(df) - 2:
        if acik:
            h,l,o = float(df['High'].iloc[i]),float(df['Low'].iloc[i]),float(df['Open'].iloc[i])
            tp,sl,yon = acik['tp'],acik['sl'],acik['yon']
            sh = l<=sl if yon=="LONG" else h>=sl
            th = h>=tp if yon=="LONG" else l<=tp
            kap = None
            if sh and th: kap="SL" if abs(o-sl)<abs(o-tp) else "TP"
            elif sh: kap="SL"
            elif th: kap="TP"
            if kap:
                if kap=="TP":
                    pnl=abs(acik['tp']-acik['giris'])/acik['giris']*KALDIRAC*SERMAYE
                    tp_s+=1
                else:
                    pnl=-sl_oran*KALDIRAC*SERMAYE
                    sl_s+=1
                net+=pnl; acik=None
            i+=1; continue

        h_s=float(hist.iloc[i]); h_o=float(hist.iloc[i-1]); h_e=float(hist.iloc[i-2])
        pb=float(pctb.iloc[i]); v=float(df['Vol'].iloc[i])
        va=float(vol_avg.iloc[i]) if not pd.isna(vol_avg.iloc[i]) else 0
        wr_val = float(wr_ser.iloc[i]) if not pd.isna(wr_ser.iloc[i]) else -50

        hok = va>0 and v>va*P["hac"]
        ld  = (h_o<0 and h_s>0) or (h_e<h_o<0)
        sd  = (h_o>0 and h_s<0) or (h_e>h_o>0)

        wr_long  = (wr_val < WR_LONG)  if use_wr else True
        wr_short = (wr_val > WR_SHORT) if use_wr else True

        sinyal = None
        if pb<=P["bb"] and ld and hok and wr_long:        sinyal="LONG"
        elif pb>=(1-P["bb"]) and sd and hok and wr_short: sinyal="SHORT"

        if sinyal:
            giris = float(df['Open'].iloc[i+1])
            sl_v  = round(giris*(1-sl_oran) if sinyal=="LONG" else giris*(1+sl_oran),6)
            if sinyal=="LONG":
                tp_or = min((float(upper.iloc[i])-giris)/giris, TP_MAX_CAP)
            else:
                tp_or = min((giris-float(lower.iloc[i]))/giris, TP_MAX_CAP)
            tp_or = max(tp_or, 0.005)
            tp_v  = round(giris*(1+tp_or) if sinyal=="LONG" else giris*(1-tp_or),6)
            acik  = {"yon":sinyal,"giris":giris,"tp":tp_v,"sl":sl_v}
        i+=1

    top = tp_s+sl_s
    wr  = tp_s/top*100 if top>0 else 0
    return {"tp":tp_s,"sl":sl_s,"wr":wr,"net":net,"top":top}

# VERİ
print("="*80)
print("  ETH — BB+MACD vs BB+MACD+WR | Tüm SL Oranları")
print(f"  WR: Period:{WR_PERIOD} Long<{WR_LONG} Short>{WR_SHORT}")
print(f"  SL testleri: {[str(s*100)+'%' for s in SL_ORANLAR]}")
print("="*80)

print(f"\n  Veri cekiliyor...", end=" ", flush=True)
df_full = veri_getir("ETHUSDT", "15", 90)
print(f"{len(df_full)} mum")

fast,slow,sig = P["macd"]
hist_f    = macd_histogram(df_full['Close'], fast, slow, sig)
upper_f,_,lower_f,pctb_f = bb_hesapla(df_full['Close'])
vol_avg_f = df_full['Vol'].rolling(10).mean()
wr_f      = williams_r(df_full['High'], df_full['Low'], df_full['Close'], WR_PERIOD)

def dilim(gun):
    n = gun*(24*60//15); idx = max(0,len(df_full)-n)
    return (df_full.iloc[idx:].reset_index(drop=True),
            hist_f.iloc[idx:].reset_index(drop=True),
            upper_f.iloc[idx:].reset_index(drop=True),
            lower_f.iloc[idx:].reset_index(drop=True),
            pctb_f.iloc[idx:].reset_index(drop=True),
            vol_avg_f.iloc[idx:].reset_index(drop=True),
            wr_f.iloc[idx:].reset_index(drop=True))

# HER SL ORANI İÇİN HER PERİYOT
for sl in SL_ORANLAR:
    print(f"\n{'='*80}")
    print(f"  SL: {sl*100:.1f}% ({sl*100*KALDIRAC:.0f}% etkin 10x) | Likidasyon noktası: %{100/KALDIRAC:.0f}")
    print(f"  Her TP yaklaşık BB karşı bandı (~%1-4 arası dinamik)")
    print(f"  {'-'*76}")
    print(f"  {'PERIYOT':<10} {'─── BAZ (BB+MACD) ───':^28} {'── WR EKLİ ──':^28} {'FARK':^12}")
    print(f"  {'':<10} {'ISL':>4} {'TP':>3} {'SL':>3} {'WIN%':>5} {'NET':>8} {'ISL':>4} {'TP':>3} {'SL':>3} {'WIN%':>5} {'NET':>8} {'ΔNET':>6} {'ΔSL':>4}")
    print(f"  {'-'*76}")

    for isim,gun in PERIYOTLAR:
        df,hist,up,lo,pb,va,wr = dilim(gun)
        b = run_backtest(df,hist,up,lo,pb,va,wr,False,sl)
        w = run_backtest(df,hist,up,lo,pb,va,wr,True,sl)
        dn = w['net']-b['net']; ds = w['sl']-b['sl']
        iyi = "✅" if dn>0 and ds<=0 else ("▲" if dn>0 else ("▼SL" if ds<0 else "❌"))
        print(f"  {isim:<10} "
              f"{b['top']:>4} {b['tp']:>3} {b['sl']:>3} {b['wr']:>4.0f}% {b['net']:>+7.0f}$ "
              f"{w['top']:>4} {w['tp']:>3} {w['sl']:>3} {w['wr']:>4.0f}% {w['net']:>+7.0f}$ "
              f"{dn:>+5.0f}$ {ds:>+3} {iyi}")

# ÖZET: tüm SL oranları yan yana
print(f"\n{'='*80}")
print(f"  MEGA ÖZET — 1 AY (30 GÜN) | Tüm SL Oranları")
print(f"  ✅=Net↑ SL↓  ▲=Net↑  ▼SL=SL↓  ❌=Her ikisi kötü")
print(f"  {'-'*76}")
print(f"  {'SL%':>5} {'─────────── BAZ ───────────':^30} {'───────── WR EKLİ ─────────':^30} {'ΔNET':>6} {'ΔSL':>4}")
print(f"  {'SL%':>5} {'ISL':>4} {'TP':>3} {'SL':>3} {'WIN%':>5} {'NET':>8} {'ISL':>4} {'TP':>3} {'SL':>3} {'WIN%':>5} {'NET':>8} {'ΔNET':>6} {'ΔSL':>4}")
print(f"  {'-'*76}")

for sl in SL_ORANLAR:
    df,hist,up,lo,pb,va,wr = dilim(30)
    b = run_backtest(df,hist,up,lo,pb,va,wr,False,sl)
    w = run_backtest(df,hist,up,lo,pb,va,wr,True,sl)
    dn=w['net']-b['net']; ds=w['sl']-b['sl']
    iyi = "✅" if dn>0 and ds<=0 else ("▲" if dn>0 else ("▼SL" if ds<0 else "❌"))
    print(f"  {sl*100:>4.1f}% "
          f"{b['top']:>4} {b['tp']:>3} {b['sl']:>3} {b['wr']:>4.0f}% {b['net']:>+7.0f}$ "
          f"{w['top']:>4} {w['tp']:>3} {w['sl']:>3} {w['wr']:>4.0f}% {w['net']:>+7.0f}$ "
          f"{dn:>+5.0f}$ {ds:>+3} {iyi}")

print(f"\n  3 AY (90 GÜN) | Tüm SL Oranları")
print(f"  {'-'*76}")
print(f"  {'SL%':>5} {'ISL':>4} {'TP':>3} {'SL':>3} {'WIN%':>5} {'NET':>8} {'ISL':>4} {'TP':>3} {'SL':>3} {'WIN%':>5} {'NET':>8} {'ΔNET':>6} {'ΔSL':>4}")
print(f"  {'-'*76}")

for sl in SL_ORANLAR:
    df,hist,up,lo,pb,va,wr = dilim(90)
    b = run_backtest(df,hist,up,lo,pb,va,wr,False,sl)
    w = run_backtest(df,hist,up,lo,pb,va,wr,True,sl)
    dn=w['net']-b['net']; ds=w['sl']-b['sl']
    iyi = "✅" if dn>0 and ds<=0 else ("▲" if dn>0 else ("▼SL" if ds<0 else "❌"))
    print(f"  {sl*100:>4.1f}% "
          f"{b['top']:>4} {b['tp']:>3} {b['sl']:>3} {b['wr']:>4.0f}% {b['net']:>+7.0f}$ "
          f"{w['top']:>4} {w['tp']:>3} {w['sl']:>3} {w['wr']:>4.0f}% {w['net']:>+7.0f}$ "
          f"{dn:>+5.0f}$ {ds:>+3} {iyi}")

print(f"={'='*79}")
