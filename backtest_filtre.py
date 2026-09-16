"""
ETH FILTRE TEST — RSI + Stochastic RSI + Williams %R
Mevcut sistem: BB:0.25 Hac:1.5 SL:3.5% MACD:12,26,9 Dinamik TP
Her filtrenin tüm parametreleri test edilir
Periyotlar: 1H / 2H / 1A / 3A
"""
import requests
import pandas as pd
import numpy as np
from itertools import product

# ETH sabit parametreler
P = {
    "bb": 0.25, "hac": 1.5, "sl": 0.035,
    "macd": (12, 26, 9), "dinamik_tp": True
}
TP_MAX_CAP = 0.04
SERMAYE    = 100
KALDIRAC   = 10

PERIYOTLAR = [
    ("1 Hafta",  7),
    ("2 Hafta", 14),
    ("1 Ay",    30),
    ("3 Ay",    90),
]

# ── FILTRE PARAMETRELERİ ─────────────────────────────────────
# RSI
RSI_PERIODLAR   = [7, 14, 21]
RSI_LONG_ESIK   = [25, 30, 35, 40]   # long için rsi < bu değer
RSI_SHORT_ESIK  = [60, 65, 70, 75]   # short için rsi > bu değer

# Stochastic RSI
STOCH_K_PERIODLAR = [14, 21]
STOCH_D_PERIODLAR = [3, 5]
STOCH_LONG_ESIK   = [20, 30]   # stoch < bu değer
STOCH_SHORT_ESIK  = [70, 80]   # stoch > bu değer

# Williams %R
WR_PERIODLAR    = [7, 14, 21]
WR_LONG_ESIK    = [-80, -70, -60]   # wr < bu değer (aşırı satım)
WR_SHORT_ESIK   = [-40, -30, -20]   # wr > bu değer (aşırı alım)

# ── VERİ ─────────────────────────────────────────────────────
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

# ── İNDİKATÖRLER ─────────────────────────────────────────────
def macd_histogram(close, fast=12, slow=26, signal=9):
    e1 = close.ewm(span=fast, adjust=False).mean()
    e2 = close.ewm(span=slow, adjust=False).mean()
    return (e1-e2) - (e1-e2).ewm(span=signal, adjust=False).mean()

def bb_hesapla(close, period=20, std=2.0):
    mid = close.rolling(period).mean()
    s   = close.rolling(period).std()
    return mid+s*std, mid, mid-s*std, (close-(mid-s*std))/(s*std*2)

def rsi_hesapla(close, period=14):
    delta = close.diff()
    gain  = delta.where(delta>0, 0.0)
    loss  = -delta.where(delta<0, 0.0)
    ag = gain.ewm(alpha=1/period, min_periods=period).mean()
    al = loss.ewm(alpha=1/period, min_periods=period).mean()
    rs = ag / al.replace(0, np.nan)
    return 100 - (100/(1+rs))

def stoch_rsi_hesapla(close, k_period=14, d_period=3, rsi_period=14):
    rsi  = rsi_hesapla(close, rsi_period)
    rsi_min = rsi.rolling(k_period).min()
    rsi_max = rsi.rolling(k_period).max()
    k = 100 * (rsi - rsi_min) / (rsi_max - rsi_min).replace(0, np.nan)
    d = k.rolling(d_period).mean()
    return k, d

def williams_r_hesapla(high, low, close, period=14):
    hh = high.rolling(period).max()
    ll  = low.rolling(period).min()
    return -100 * (hh - close) / (hh - ll).replace(0, np.nan)

# ── CORE BACKTEST ─────────────────────────────────────────────
def run_backtest(df, hist, upper, lower, pctb, vol_avg, filtre_long, filtre_short):
    """
    filtre_long:  pandas Series — True ise long girebilir
    filtre_short: pandas Series — True ise short girebilir
    """
    tp_s = sl_s = 0
    net  = 0.0
    acik = None
    i    = 40  # biraz daha geri başla indikatörler için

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
                    pnl=-P["sl"]*KALDIRAC*SERMAYE
                    sl_s+=1
                net+=pnl; acik=None
            i+=1; continue

        h_s=float(hist.iloc[i]); h_o=float(hist.iloc[i-1]); h_e=float(hist.iloc[i-2])
        pb=float(pctb.iloc[i]); v=float(df['Vol'].iloc[i])
        va=float(vol_avg.iloc[i]) if not pd.isna(vol_avg.iloc[i]) else 0

        hok = va>0 and v>va*P["hac"]
        ld  = (h_o<0 and h_s>0) or (h_e<h_o<0)
        sd  = (h_o>0 and h_s<0) or (h_e>h_o>0)

        # Filtre kontrolü — kapanmış mum (iloc[-2] mantığı = i. index)
        fl = bool(filtre_long.iloc[i])  if not pd.isna(filtre_long.iloc[i])  else False
        fs = bool(filtre_short.iloc[i]) if not pd.isna(filtre_short.iloc[i]) else False

        sinyal = None
        if pb<=P["bb"] and ld and hok and fl:  sinyal="LONG"
        elif pb>=(1-P["bb"]) and sd and hok and fs: sinyal="SHORT"

        if sinyal:
            giris = float(df['Open'].iloc[i+1])
            sl_v  = round(giris*(1-P["sl"]) if sinyal=="LONG" else giris*(1+P["sl"]),6)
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
    return tp_s, sl_s, wr, net

# ── VERİ ÇEK ─────────────────────────────────────────────────
print("="*72)
print("  ETH FILTRE TEST — RSI + Stoch RSI + Williams %R")
print("  Baz: BB:0.25 Hac:1.5 SL:3.5% MACD:12,26,9 Dinamik TP")
print("="*72)

max_gun = max(g for _,g in PERIYOTLAR)
print(f"\n  Veri cekiliyor ({max_gun} gun)...", end=" ", flush=True)
df_full  = veri_getir("ETHUSDT", "15", max_gun)
print(f"{len(df_full)} mum")

# İndikatörleri tam veri üzerinde hesapla
fast,slow,sig = P["macd"]
hist_full = macd_histogram(df_full['Close'], fast, slow, sig)
upper_f, mid_f, lower_f, pctb_f = bb_hesapla(df_full['Close'])
vol_avg_f = df_full['Vol'].rolling(10).mean()

def dilim_al(gun):
    n15 = gun*(24*60//15)
    idx = max(0, len(df_full)-n15)
    df   = df_full.iloc[idx:].reset_index(drop=True)
    hist = hist_full.iloc[idx:].reset_index(drop=True)
    up   = upper_f.iloc[idx:].reset_index(drop=True)
    lo   = lower_f.iloc[idx:].reset_index(drop=True)
    pb   = pctb_f.iloc[idx:].reset_index(drop=True)
    va   = vol_avg_f.iloc[idx:].reset_index(drop=True)
    return df, hist, up, lo, pb, va

# ── BAZ (filtresiz) ───────────────────────────────────────────
print(f"\n{'─'*72}")
print(f"  BAZ — Filtresiz (sadece BB+MACD)")
print(f"{'─'*72}")
print(f"  {'PERIYOT':<10} {'ISL':>5} {'TP':>4} {'SL':>4} {'WIN%':>6} {'NET':>10}")
print(f"  {'-'*42}")

baz_sonuc = {}
for isim, gun in PERIYOTLAR:
    df,hist,up,lo,pb,va = dilim_al(gun)
    fl = pd.Series(True, index=df.index)  # filtre yok
    fs = pd.Series(True, index=df.index)
    tp_s,sl_s,wr,net = run_backtest(df,hist,up,lo,pb,va,fl,fs)
    baz_sonuc[gun] = {"tp":tp_s,"sl":sl_s,"wr":wr,"net":net}
    print(f"  {isim:<10} {tp_s+sl_s:>5} {tp_s:>4} {sl_s:>4} {wr:>5.0f}% {net:>+9.1f}$")

# ── RSI FİLTRESİ ──────────────────────────────────────────────
print(f"\n{'='*72}")
print(f"  1. RSI FİLTRESİ")
print(f"  LONG: RSI < eşik | SHORT: RSI > eşik")
print('='*72)

rsi_sonuclar = []
toplam_rsi = len(RSI_PERIODLAR)*len(RSI_LONG_ESIK)*len(RSI_SHORT_ESIK)
print(f"  {toplam_rsi} kombinasyon test ediliyor...")

for rp, rl, rs in product(RSI_PERIODLAR, RSI_LONG_ESIK, RSI_SHORT_ESIK):
    rsi_ser = rsi_hesapla(df_full['Close'], rp)
    periyot_sonuc = {}
    for isim, gun in PERIYOTLAR:
        df,hist,up,lo,pb,va = dilim_al(gun)
        n15 = gun*(24*60//15); idx = max(0,len(df_full)-n15)
        rsi_d = rsi_ser.iloc[idx:].reset_index(drop=True)
        fl = rsi_d < rl
        fs = rsi_d > rs
        tp_s,sl_s,wr,net = run_backtest(df,hist,up,lo,pb,va,fl,fs)
        periyot_sonuc[gun] = {"tp":tp_s,"sl":sl_s,"wr":wr,"net":net}
    rsi_sonuclar.append({"rp":rp,"rl":rl,"rs":rs,"sonuc":periyot_sonuc})

# En iyi RSI kombinasyonlarını bul — 1 ay net kara göre
rsi_sonuclar.sort(key=lambda x: x["sonuc"][30]["net"], reverse=True)

print(f"\n  EN İYİ 10 RSI KOMBİNASYONU (1 Ay net kara göre)")
print(f"  {'Prm':>4} {'L-Esik':>7} {'S-Esik':>7} | {'1H':>8} {'2H':>8} {'1A':>8} {'3A':>8} | {'SL azaldı':>10}")
print(f"  {'-'*68}")
for s in rsi_sonuclar[:10]:
    nets = [s["sonuc"][g]["net"] for _,g in PERIYOTLAR]
    sls  = [s["sonuc"][g]["sl"]  for _,g in PERIYOTLAR]
    baz_sls = [baz_sonuc[g]["sl"] for _,g in PERIYOTLAR]
    sl_azaldi = sum(1 for a,b in zip(sls,baz_sls) if a<b)
    print(f"  {s['rp']:>4} RSI<{s['rl']:>3} RSI>{s['rs']:>3} | "
          f"{nets[0]:>+7.0f}$ {nets[1]:>+7.0f}$ {nets[2]:>+7.0f}$ {nets[3]:>+7.0f}$ | "
          f"{sl_azaldi}/4 periyot")

best_rsi = rsi_sonuclar[0]
print(f"\n  🏆 EN İYİ RSI: Period:{best_rsi['rp']} Long<{best_rsi['rl']} Short>{best_rsi['rs']}")
for isim,gun in PERIYOTLAR:
    s = best_rsi["sonuc"][gun]; b = baz_sonuc[gun]
    fark = s["net"]-b["net"]
    print(f"     {isim:<10} TP:{s['tp']:>3} SL:{s['sl']:>3} Win:{s['wr']:>4.0f}% Net:{s['net']:>+8.1f}$ (baz:{b['net']:>+7.1f}$ fark:{fark:>+6.1f}$)")

# ── STOCHASTIC RSI ────────────────────────────────────────────
print(f"\n{'='*72}")
print(f"  2. STOCHASTIC RSI FİLTRESİ")
print(f"  LONG: Stoch < eşik | SHORT: Stoch > eşik")
print(f"{'='*72}")

stoch_sonuclar = []
toplam_stoch = len(STOCH_K_PERIODLAR)*len(STOCH_D_PERIODLAR)*len(STOCH_LONG_ESIK)*len(STOCH_SHORT_ESIK)
print(f"  {toplam_stoch} kombinasyon test ediliyor...")

for kp,dp,sl_e,sh_e in product(STOCH_K_PERIODLAR,STOCH_D_PERIODLAR,STOCH_LONG_ESIK,STOCH_SHORT_ESIK):
    k_ser, d_ser = stoch_rsi_hesapla(df_full['Close'], kp, dp)
    periyot_sonuc = {}
    for isim, gun in PERIYOTLAR:
        df,hist,up,lo,pb,va = dilim_al(gun)
        n15 = gun*(24*60//15); idx = max(0,len(df_full)-n15)
        k_d = k_ser.iloc[idx:].reset_index(drop=True)
        fl = k_d < sl_e
        fs = k_d > sh_e
        tp_s,sl_s,wr,net = run_backtest(df,hist,up,lo,pb,va,fl,fs)
        periyot_sonuc[gun] = {"tp":tp_s,"sl":sl_s,"wr":wr,"net":net}
    stoch_sonuclar.append({"kp":kp,"dp":dp,"sl_e":sl_e,"sh_e":sh_e,"sonuc":periyot_sonuc})

stoch_sonuclar.sort(key=lambda x: x["sonuc"][30]["net"], reverse=True)

print(f"\n  EN İYİ 10 STOCH RSI KOMBİNASYONU (1 Ay net kara göre)")
print(f"  {'K':>3} {'D':>3} {'L':>4} {'S':>4} | {'1H':>8} {'2H':>8} {'1A':>8} {'3A':>8} | {'SL azaldı':>10}")
print(f"  {'-'*65}")
for s in stoch_sonuclar[:10]:
    nets = [s["sonuc"][g]["net"] for _,g in PERIYOTLAR]
    sls  = [s["sonuc"][g]["sl"]  for _,g in PERIYOTLAR]
    baz_sls = [baz_sonuc[g]["sl"] for _,g in PERIYOTLAR]
    sl_azaldi = sum(1 for a,b in zip(sls,baz_sls) if a<b)
    print(f"  {s['kp']:>3} {s['dp']:>3} K<{s['sl_e']:>2} K>{s['sh_e']:>2} | "
          f"{nets[0]:>+7.0f}$ {nets[1]:>+7.0f}$ {nets[2]:>+7.0f}$ {nets[3]:>+7.0f}$ | "
          f"{sl_azaldi}/4 periyot")

best_stoch = stoch_sonuclar[0]
print(f"\n  🏆 EN İYİ STOCH: K:{best_stoch['kp']} D:{best_stoch['dp']} Long<{best_stoch['sl_e']} Short>{best_stoch['sh_e']}")
for isim,gun in PERIYOTLAR:
    s = best_stoch["sonuc"][gun]; b = baz_sonuc[gun]
    fark = s["net"]-b["net"]
    print(f"     {isim:<10} TP:{s['tp']:>3} SL:{s['sl']:>3} Win:{s['wr']:>4.0f}% Net:{s['net']:>+8.1f}$ (baz:{b['net']:>+7.1f}$ fark:{fark:>+6.1f}$)")

# ── WILLIAMS %R ───────────────────────────────────────────────
print(f"\n{'='*72}")
print(f"  3. WILLIAMS %R FİLTRESİ")
print(f"  LONG: WR < eşik (aşırı satım) | SHORT: WR > eşik (aşırı alım)")
print(f"{'='*72}")

wr_sonuclar = []
toplam_wr = len(WR_PERIODLAR)*len(WR_LONG_ESIK)*len(WR_SHORT_ESIK)
print(f"  {toplam_wr} kombinasyon test ediliyor...")

for wp,wl,ws in product(WR_PERIODLAR, WR_LONG_ESIK, WR_SHORT_ESIK):
    wr_ser = williams_r_hesapla(df_full['High'], df_full['Low'], df_full['Close'], wp)
    periyot_sonuc = {}
    for isim, gun in PERIYOTLAR:
        df,hist,up,lo,pb,va = dilim_al(gun)
        n15 = gun*(24*60//15); idx = max(0,len(df_full)-n15)
        wr_d = wr_ser.iloc[idx:].reset_index(drop=True)
        fl = wr_d < wl
        fs = wr_d > ws
        tp_s,sl_s,wr_val,net = run_backtest(df,hist,up,lo,pb,va,fl,fs)
        periyot_sonuc[gun] = {"tp":tp_s,"sl":sl_s,"wr":wr_val,"net":net}
    wr_sonuclar.append({"wp":wp,"wl":wl,"ws":ws,"sonuc":periyot_sonuc})

wr_sonuclar.sort(key=lambda x: x["sonuc"][30]["net"], reverse=True)

print(f"\n  EN İYİ 10 WILLIAMS %R KOMBİNASYONU (1 Ay net kara göre)")
print(f"  {'Prm':>4} {'L-Esik':>8} {'S-Esik':>8} | {'1H':>8} {'2H':>8} {'1A':>8} {'3A':>8} | {'SL azaldı':>10}")
print(f"  {'-'*68}")
for s in wr_sonuclar[:10]:
    nets = [s["sonuc"][g]["net"] for _,g in PERIYOTLAR]
    sls  = [s["sonuc"][g]["sl"]  for _,g in PERIYOTLAR]
    baz_sls = [baz_sonuc[g]["sl"] for _,g in PERIYOTLAR]
    sl_azaldi = sum(1 for a,b in zip(sls,baz_sls) if a<b)
    print(f"  {s['wp']:>4} WR<{s['wl']:>4} WR>{s['ws']:>4} | "
          f"{nets[0]:>+7.0f}$ {nets[1]:>+7.0f}$ {nets[2]:>+7.0f}$ {nets[3]:>+7.0f}$ | "
          f"{sl_azaldi}/4 periyot")

best_wr = wr_sonuclar[0]
print(f"\n  🏆 EN İYİ WR: Period:{best_wr['wp']} Long<{best_wr['wl']} Short>{best_wr['ws']}")
for isim,gun in PERIYOTLAR:
    s = best_wr["sonuc"][gun]; b = baz_sonuc[gun]
    fark = s["net"]-b["net"]
    print(f"     {isim:<10} TP:{s['tp']:>3} SL:{s['sl']:>3} Win:{s['wr']:>4.0f}% Net:{s['net']:>+8.1f}$ (baz:{b['net']:>+7.1f}$ fark:{fark:>+6.1f}$)")

# ── GENEL ÖZET ────────────────────────────────────────────────
print(f"\n{'='*72}")
print(f"  GENEL ÖZET — HANGİ FİLTRE EN İYİ?")
print(f"{'='*72}")
print(f"  {'FİLTRE':<20} {'1H':>8} {'2H':>8} {'1A':>8} {'3A':>8}")
print(f"  {'-'*55}")

baz_nets = [baz_sonuc[g]["net"] for _,g in PERIYOTLAR]
print(f"  {'BAZ (filtresiz)':<20} " + " ".join(f"{n:>+7.0f}$" for n in baz_nets))

for isim, best, sonuc_lst in [
    ("RSI", best_rsi, rsi_sonuclar),
    ("Stoch RSI", best_stoch, stoch_sonuclar),
    ("Williams %R", best_wr, wr_sonuclar),
]:
    nets = [best["sonuc"][g]["net"] for _,g in PERIYOTLAR]
    print(f"  {isim:<20} " + " ".join(f"{n:>+7.0f}$" for n in nets))

print(f"{'='*72}")
