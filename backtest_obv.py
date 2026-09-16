"""
OBV FİLTRE TEST — ETH
Mevcut sistem: BB:0.25 Hac:1.5 SL:3.5% MACD:12,26,9 Dinamik TP
OBV 3 farklı yöntem ve tüm parametreleriyle test
1H / 2H / 1A / 3A
"""
import requests
import pandas as pd
import numpy as np

P = {"bb":0.25,"hac":1.5,"sl":0.035,"macd":(12,26,9),"dinamik_tp":True}
TP_MAX_CAP = 0.04
SERMAYE    = 100
KALDIRAC   = 10

PERIYOTLAR = [("1 Hafta",7),("2 Hafta",14),("1 Ay",30),("3 Ay",90)]

# OBV parametreleri
OBV_EMA_PERIODLAR  = [5, 10, 20, 30]        # Yontem 1
OBV_EGIM_PERIODLAR = [3, 5, 10]             # Yontem 2
OBV_ROC_PERIODLAR  = [5, 10, 20]            # Yontem 3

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

def obv_hesapla(close, volume):
    """OBV: kapanış öncekinden yüksekse hacim ekle, düşükse çıkar"""
    direction = np.sign(close.diff())
    direction.iloc[0] = 0
    return (direction * volume).cumsum()

def run_backtest(df, hist, upper, lower, pctb, vol_avg, obv_long, obv_short):
    """
    obv_long:  True ise long girebilir
    obv_short: True ise short girebilir
    """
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

        fl = bool(obv_long.iloc[i])  if not pd.isna(obv_long.iloc[i])  else False
        fs = bool(obv_short.iloc[i]) if not pd.isna(obv_short.iloc[i]) else False

        sinyal = None
        if pb<=P["bb"] and ld and hok and fl:        sinyal="LONG"
        elif pb>=(1-P["bb"]) and sd and hok and fs:  sinyal="SHORT"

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

# ── VERİ ─────────────────────────────────────────────────────
print("="*72)
print("  OBV FİLTRE TEST — ETH")
print("  BB+MACD mevcut sistem + OBV (3 yöntem, tüm parametreler)")
print("="*72)

max_gun = 90
print(f"\n  Veri cekiliyor...", end=" ", flush=True)
df_full  = veri_getir("ETHUSDT", "15", max_gun)
print(f"{len(df_full)} mum")

fast,slow,sig = P["macd"]
hist_f   = macd_histogram(df_full['Close'], fast, slow, sig)
upper_f,mid_f,lower_f,pctb_f = bb_hesapla(df_full['Close'])
vol_avg_f = df_full['Vol'].rolling(10).mean()
obv_f     = obv_hesapla(df_full['Close'], df_full['Vol'])

def dilim(gun):
    n = gun*(24*60//15); idx = max(0,len(df_full)-n)
    return (df_full.iloc[idx:].reset_index(drop=True),
            hist_f.iloc[idx:].reset_index(drop=True),
            upper_f.iloc[idx:].reset_index(drop=True),
            lower_f.iloc[idx:].reset_index(drop=True),
            pctb_f.iloc[idx:].reset_index(drop=True),
            vol_avg_f.iloc[idx:].reset_index(drop=True),
            obv_f.iloc[idx:].reset_index(drop=True))

# ── BAZ ───────────────────────────────────────────────────────
print(f"\n{'─'*72}")
print(f"  BAZ — BB+MACD (OBV yok)")
print(f"{'─'*72}")
print(f"  {'PERIYOT':<10} {'ISL':>5} {'TP':>4} {'SL':>4} {'WIN%':>6} {'NET':>10}")
print(f"  {'-'*42}")

baz = {}
for isim,gun in PERIYOTLAR:
    df,hist,up,lo,pb,va,obv = dilim(gun)
    fl = pd.Series(True, index=df.index)
    fs = pd.Series(True, index=df.index)
    tp_s,sl_s,wr,net = run_backtest(df,hist,up,lo,pb,va,fl,fs)
    baz[gun] = {"tp":tp_s,"sl":sl_s,"wr":wr,"net":net}
    print(f"  {isim:<10} {tp_s+sl_s:>5} {tp_s:>4} {sl_s:>4} {wr:>5.0f}% {net:>+9.1f}$")

def yazdir_sonuc(sonuclar, baslik, param_fmt):
    print(f"\n  EN İYİ 10 {baslik} (1 Ay net kara göre)")
    print(f"  {'Parametre':<22} | {'1H':>8} {'2H':>8} {'1A':>8} {'3A':>8} | {'SL↓':>5} {'Kazanan':>7}")
    print(f"  {'-'*70}")
    for s in sonuclar[:10]:
        nets  = [s["sonuc"][g]["net"]  for _,g in PERIYOTLAR]
        sls   = [s["sonuc"][g]["sl"]   for _,g in PERIYOTLAR]
        bsls  = [baz[g]["sl"]          for _,g in PERIYOTLAR]
        bnets = [baz[g]["net"]         for _,g in PERIYOTLAR]
        sl_azaldi   = sum(1 for a,b in zip(sls,bsls)   if a < b)
        net_artanli = sum(1 for a,b in zip(nets,bnets) if a > b)
        pr = param_fmt(s)
        print(f"  {pr:<22} | "
              f"{nets[0]:>+7.0f}$ {nets[1]:>+7.0f}$ {nets[2]:>+7.0f}$ {nets[3]:>+7.0f}$ | "
              f"{sl_azaldi:>3}/4 {net_artanli:>4}/4 per")

    best = sonuclar[0]
    print(f"\n  🏆 EN İYİ {baslik.split(' ')[0]}:")
    for isim,gun in PERIYOTLAR:
        s = best["sonuc"][gun]; b = baz[gun]
        fark_net = s["net"]-b["net"]
        fark_sl  = s["sl"]-b["sl"]
        print(f"     {isim:<10} TP:{s['tp']:>3} SL:{s['sl']:>3} Win:{s['wr']:>4.0f}% "
              f"Net:{s['net']:>+8.1f}$ (baz:{b['net']:>+7.1f}$ Δnet:{fark_net:>+6.1f}$ ΔSL:{fark_sl:>+3})")

# ── YONTEM 1: OBV > EMA ───────────────────────────────────────
print(f"\n{'='*72}")
print(f"  YÖNTEM 1 — OBV > OBV_EMA")
print(f"  OBV kendi ortalamasının üstündeyse alım baskısı var")
print(f"{'='*72}")

y1_sonuc = []
for ep in OBV_EMA_PERIODLAR:
    obv_ema = obv_f.ewm(span=ep, adjust=False).mean()
    periyot_sonuc = {}
    for isim,gun in PERIYOTLAR:
        df,hist,up,lo,pb,va,obv = dilim(gun)
        n = gun*(24*60//15); idx = max(0,len(df_full)-n)
        ema_d = obv_ema.iloc[idx:].reset_index(drop=True)
        fl = obv > ema_d   # OBV yukarıda → long
        fs = obv < ema_d   # OBV aşağıda → short
        tp_s,sl_s,wr,net = run_backtest(df,hist,up,lo,pb,va,fl,fs)
        periyot_sonuc[gun] = {"tp":tp_s,"sl":sl_s,"wr":wr,"net":net}
    y1_sonuc.append({"ep":ep,"sonuc":periyot_sonuc})

y1_sonuc.sort(key=lambda x:x["sonuc"][30]["net"],reverse=True)
yazdir_sonuc(y1_sonuc, "YÖNTEM 1 (OBV>EMA)", lambda s: f"EMA Period:{s['ep']:>3}")

# ── YONTEM 2: OBV EGIM ────────────────────────────────────────
print(f"\n{'='*72}")
print(f"  YÖNTEM 2 — OBV EĞİMİ")
print(f"  Son N mumda OBV artıyorsa alım baskısı var")
print(f"{'='*72}")

y2_sonuc = []
for ep in OBV_EGIM_PERIODLAR:
    obv_diff = obv_f.diff(ep)
    periyot_sonuc = {}
    for isim,gun in PERIYOTLAR:
        df,hist,up,lo,pb,va,obv = dilim(gun)
        n = gun*(24*60//15); idx = max(0,len(df_full)-n)
        diff_d = obv_diff.iloc[idx:].reset_index(drop=True)
        fl = diff_d > 0   # artıyor → long
        fs = diff_d < 0   # düşüyor → short
        tp_s,sl_s,wr,net = run_backtest(df,hist,up,lo,pb,va,fl,fs)
        periyot_sonuc[gun] = {"tp":tp_s,"sl":sl_s,"wr":wr,"net":net}
    y2_sonuc.append({"ep":ep,"sonuc":periyot_sonuc})

y2_sonuc.sort(key=lambda x:x["sonuc"][30]["net"],reverse=True)
yazdir_sonuc(y2_sonuc, "YÖNTEM 2 (OBV Eğim)", lambda s: f"Eğim Period:{s['ep']:>3}")

# ── YONTEM 3: OBV ROC ─────────────────────────────────────────
print(f"\n{'='*72}")
print(f"  YÖNTEM 3 — OBV ROC (Hız)")
print(f"  OBV yüzde kaç değişti — momentum ölçümü")
print(f"{'='*72}")

y3_sonuc = []
for ep in OBV_ROC_PERIODLAR:
    obv_roc = obv_f.pct_change(ep) * 100
    periyot_sonuc = {}
    for isim,gun in PERIYOTLAR:
        df,hist,up,lo,pb,va,obv = dilim(gun)
        n = gun*(24*60//15); idx = max(0,len(df_full)-n)
        roc_d = obv_roc.iloc[idx:].reset_index(drop=True)
        fl = roc_d > 0   # pozitif → long
        fs = roc_d < 0   # negatif → short
        tp_s,sl_s,wr,net = run_backtest(df,hist,up,lo,pb,va,fl,fs)
        periyot_sonuc[gun] = {"tp":tp_s,"sl":sl_s,"wr":wr,"net":net}
    y3_sonuc.append({"ep":ep,"sonuc":periyot_sonuc})

y3_sonuc.sort(key=lambda x:x["sonuc"][30]["net"],reverse=True)
yazdir_sonuc(y3_sonuc, "YÖNTEM 3 (OBV ROC)", lambda s: f"ROC Period:{s['ep']:>3}")

# ── GENEL ÖZET ────────────────────────────────────────────────
print(f"\n{'='*72}")
print(f"  GENEL ÖZET — HANGI OBV YÖNTEMİ EN İYİ?")
print(f"{'='*72}")
print(f"  {'YÖN/AYAR':<25} {'1H':>8} {'2H':>8} {'1A':>8} {'3A':>8} {'SL↓':>6}")
print(f"  {'-'*65}")

# baz
bn = [baz[g]["net"] for _,g in PERIYOTLAR]
bs = [baz[g]["sl"]  for _,g in PERIYOTLAR]
print(f"  {'BAZ (OBV yok)':<25} " + " ".join(f"{n:>+7.0f}$" for n in bn) + f"  SL:{sum(bs)}")

for label, best in [
    ("OBV>EMA Period:"+str(y1_sonuc[0]['ep']), y1_sonuc[0]),
    ("OBV Eğim Period:"+str(y2_sonuc[0]['ep']), y2_sonuc[0]),
    ("OBV ROC Period:"+str(y3_sonuc[0]['ep']),  y3_sonuc[0]),
]:
    nets = [best["sonuc"][g]["net"] for _,g in PERIYOTLAR]
    sls  = [best["sonuc"][g]["sl"]  for _,g in PERIYOTLAR]
    sl_azaldi = sum(1 for a,b in zip(sls,bs) if a<b)
    print(f"  {label:<25} " + " ".join(f"{n:>+7.0f}$" for n in nets) +
          f"  SL:{sum(sls)} ({'+' if sum(sls)>=sum(bs) else ''}{sum(sls)-sum(bs)})")

print(f"{'='*72}")
