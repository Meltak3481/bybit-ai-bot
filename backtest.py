"""
DİNAMİK TP BACKTEST — BB Karşı Bant Hedefi
Sabit TP vs Dinamik TP (BB üst/alt bant) karşılaştırması
5 coin | 1H/2H/1A/3A/6A | 15m mumlar

DİNAMİK TP KURALI:
  LONG:  Giriş alt bantta → TP = üst bant değeri (max %4 cap)
  SHORT: Giriş üst bantta → TP = alt bant değeri (max %4 cap)
  SL:    Sabit (coin parametresi)
"""
import requests
import pandas as pd
import numpy as np
import sys

# ── COIN PARAMETRELERİ (optimize edilmiş) ────────────────────
COIN_PARAMS = {
    "BTCUSDT":  {"bb": 0.15, "hac": 1.5, "tp_sabit": 0.020, "sl": 0.030, "macd": (5,  13, 8)},
    "ETHUSDT":  {"bb": 0.15, "hac": 1.5, "tp_sabit": 0.020, "sl": 0.035, "macd": (12, 26, 9)},
    "XRPUSDT":  {"bb": 0.15, "hac": 1.5, "tp_sabit": 0.015, "sl": 0.035, "macd": (12, 26, 9)},
    "SOLUSDT":  {"bb": 0.15, "hac": 1.5, "tp_sabit": 0.020, "sl": 0.035, "macd": (5,  13, 8)},
    "DOGEUSDT": {"bb": 0.15, "hac": 1.5, "tp_sabit": 0.015, "sl": 0.030, "macd": (8,  21, 5)},
}

TP_MAX_CAP  = 0.04   # Dinamik TP maksimum %4
SERMAYE     = 100
KALDIRAC    = 10

PERIYOTLAR = [
    ("1 Hafta",  7),
    ("2 Hafta", 14),
    ("1 Ay",    30),
    ("3 Ay",    90),
    ("6 Ay",   180),
]

# ── VERİ ─────────────────────────────────────────────────────
def veri_getir(symbol, interval, gun):
    url = "https://api.bybit.com/v5/market/kline"
    mum_gun   = (24 * 60) // int(interval)
    toplam    = gun * mum_gun
    parcalar  = []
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
    if not parcalar: return pd.DataFrame()
    sonuc = pd.concat(parcalar[::-1], ignore_index=True)
    return sonuc.drop_duplicates(subset="Time").sort_values("Time").reset_index(drop=True)

def macd_histogram(close, fast=12, slow=26, signal=9):
    e1 = close.ewm(span=fast, adjust=False).mean()
    e2 = close.ewm(span=slow, adjust=False).mean()
    return (e1-e2) - (e1-e2).ewm(span=signal, adjust=False).mean()

def bb_hesapla(close, period=20, std=2.0):
    mid   = close.rolling(period).mean()
    s     = close.rolling(period).std()
    upper = mid + s * std
    lower = mid - s * std
    pctb  = (close - lower) / (upper - lower)
    return upper, mid, lower, pctb

def backtest_coin(symbol, p, gun, dinamik_tp=False):
    df = veri_getir(symbol, "15", gun)
    if df is None or len(df) < 60:
        return [], []

    fast, slow, sig = p["macd"]
    hist    = macd_histogram(df['Close'], fast, slow, sig)
    upper, mid, lower, pctb = bb_hesapla(df['Close'])
    vol_avg = df['Vol'].rolling(10).mean()

    islemler  = []
    acik_poz  = None
    i = 30

    while i < len(df) - 2:
        # Açık pozisyon TP/SL kontrolü
        if acik_poz:
            h = float(df['High'].iloc[i])
            l = float(df['Low'].iloc[i])
            o = float(df['Open'].iloc[i])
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
                # Kar/zarar hesapla
                if kap == "TP":
                    if dinamik_tp:
                        # Dinamik TP'de gerçek kazanç = (tp-giris)/giris
                        pnl = abs(acik_poz['tp'] - acik_poz['giris']) / acik_poz['giris']
                    else:
                        pnl = p["tp_sabit"]
                else:
                    pnl = -p["sl"]

                islemler.append({
                    "tarih": df['Time'].iloc[i].strftime('%m/%d'),
                    "yon":   acik_poz['yon'],
                    "sonuc": kap,
                    "pnl":   pnl,
                    "tp_mesafe": abs(acik_poz['tp'] - acik_poz['giris']) / acik_poz['giris']
                })
                acik_poz = None
            i += 1
            continue

        # Sinyal kontrolü
        h_sim = float(hist.iloc[i])
        h_onc = float(hist.iloc[i-1])
        h_evv = float(hist.iloc[i-2])
        pb    = float(pctb.iloc[i])
        v     = float(df['Vol'].iloc[i])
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
            giris = float(df['Open'].iloc[i+1])
            sl_v  = round(giris*(1-p["sl"]) if sinyal=="LONG" else giris*(1+p["sl"]), 6)

            if dinamik_tp:
                # TP = karşı BB bandı, max %4 cap
                if sinyal == "LONG":
                    bb_hedef = float(upper.iloc[i])  # üst bant
                    tp_oran  = min((bb_hedef - giris) / giris, TP_MAX_CAP)
                else:
                    bb_hedef = float(lower.iloc[i])  # alt bant
                    tp_oran  = min((giris - bb_hedef) / giris, TP_MAX_CAP)
                tp_v = round(giris*(1+tp_oran) if sinyal=="LONG" else giris*(1-tp_oran), 6)
            else:
                tp_v = round(giris*(1+p["tp_sabit"]) if sinyal=="LONG" else giris*(1-p["tp_sabit"]), 6)

            acik_poz = {
                "yon":   sinyal,
                "giris": giris,
                "tp":    tp_v,
                "sl":    sl_v,
            }
        i += 1

    return islemler

def ozet(islemler, gun):
    if not islemler: return {"tp":0,"sl":0,"wr":0,"net":0,"gun":gun,"ort_tp":0}
    tp_s   = sum(1 for x in islemler if x['sonuc']=='TP')
    sl_s   = sum(1 for x in islemler if x['sonuc']=='SL')
    top    = tp_s + sl_s
    wr     = tp_s/top*100 if top > 0 else 0
    net    = sum(x['pnl'] for x in islemler) * KALDIRAC * SERMAYE
    ort_tp = (sum(x['tp_mesafe'] for x in islemler if x['sonuc']=='TP') / tp_s * 100) if tp_s > 0 else 0
    return {"tp":tp_s,"sl":sl_s,"wr":wr,"net":net,"gun":gun,"top":top,"ort_tp":ort_tp}

# ── ANA TEST ─────────────────────────────────────────────────
print("=" * 75)
print("  DİNAMİK TP vs SABİT TP — BB Karşı Bant Hedefi")
print("  5 Coin | 5 Periyot | 15m | Sermaye:100$ 10x")
print("=" * 75)

# Her periyot için veriyi önceden çek
print("\nVeriler çekiliyor...")
veri_cache = {}
for coin in COIN_PARAMS:
    veri_cache[coin] = {}
    for isim, gun in PERIYOTLAR:
        print(f"  {coin} {isim}...", end=" ", flush=True)
        df = veri_getir(coin, "15", gun)
        veri_cache[coin][gun] = df
        print(f"{len(df) if df is not None else 0} mum")

# Her coin için karşılaştırma
tum_sabit   = {p[1]: {"tp":0,"sl":0,"net":0} for p in PERIYOTLAR}
tum_dinamik = {p[1]: {"tp":0,"sl":0,"net":0} for p in PERIYOTLAR}

for coin, p in COIN_PARAMS.items():
    print(f"\n{'─'*75}")
    print(f"  {coin}  |  MACD:{p['macd']}  BB:{p['bb']}  SL:{p['sl']*100:.1f}%  SabitTP:{p['tp_sabit']*100:.1f}%")
    print(f"{'─'*75}")
    print(f"  {'PERIYOT':<10} {'---SABİT TP---':^28} {'--DİNAMİK TP (BB Bant)--':^30}")
    print(f"  {'':10} {'ISLEM':>6} {'WIN%':>5} {'ORT_TP':>7} {'NET':>8}   {'ISLEM':>6} {'WIN%':>5} {'ORT_TP':>7} {'NET':>8}  {'FARK':>8}")
    print(f"  {'-'*72}")

    for isim, gun in PERIYOTLAR:
        df = veri_cache[coin][gun]
        if df is None or len(df) < 60:
            print(f"  {isim:<10} veri yok")
            continue

        # Sabit TP backtest
        fast,slow,sig = p["macd"]
        hist    = macd_histogram(df['Close'], fast, slow, sig)
        upper_s, mid_s, lower_s, pctb_s = bb_hesapla(df['Close'])
        vol_avg = df['Vol'].rolling(10).mean()

        def run_backtest(dinamik):
            islemler = []
            acik_poz = None
            i = 30
            while i < len(df) - 2:
                if acik_poz:
                    h,l,o = float(df['High'].iloc[i]),float(df['Low'].iloc[i]),float(df['Open'].iloc[i])
                    tp,sl,yon = acik_poz['tp'],acik_poz['sl'],acik_poz['yon']
                    sh = l<=sl if yon=="LONG" else h>=sl
                    th = h>=tp if yon=="LONG" else l<=tp
                    kap = None
                    if sh and th: kap = "SL" if abs(o-sl)<abs(o-tp) else "TP"
                    elif sh: kap="SL"
                    elif th: kap="TP"
                    if kap:
                        if kap=="TP":
                            pnl = abs(acik_poz['tp']-acik_poz['giris'])/acik_poz['giris'] if dinamik else p["tp_sabit"]
                        else:
                            pnl = -p["sl"]
                        islemler.append({
                            "sonuc":kap,"pnl":pnl,
                            "tp_mesafe":abs(acik_poz['tp']-acik_poz['giris'])/acik_poz['giris']
                        })
                        acik_poz=None
                    i+=1; continue

                h_s=float(hist.iloc[i]); h_o=float(hist.iloc[i-1]); h_e=float(hist.iloc[i-2])
                pb=float(pctb_s.iloc[i]); v=float(df['Vol'].iloc[i])
                va=float(vol_avg.iloc[i]) if not pd.isna(vol_avg.iloc[i]) else 0
                hok = va>0 and v>va*p["hac"]
                ld  = (h_o<0 and h_s>0) or (h_e<h_o<0)
                sd  = (h_o>0 and h_s<0) or (h_e>h_o>0)
                sinyal=None
                if pb<=p["bb"] and ld and hok: sinyal="LONG"
                elif pb>=(1-p["bb"]) and sd and hok: sinyal="SHORT"
                if sinyal:
                    giris=float(df['Open'].iloc[i+1])
                    sl_v=round(giris*(1-p["sl"]) if sinyal=="LONG" else giris*(1+p["sl"]),6)
                    if dinamik:
                        if sinyal=="LONG":
                            bb_h=float(upper_s.iloc[i])
                            tp_or=min((bb_h-giris)/giris,TP_MAX_CAP)
                        else:
                            bb_h=float(lower_s.iloc[i])
                            tp_or=min((giris-bb_h)/giris,TP_MAX_CAP)
                        tp_v=round(giris*(1+tp_or) if sinyal=="LONG" else giris*(1-tp_or),6)
                    else:
                        tp_v=round(giris*(1+p["tp_sabit"]) if sinyal=="LONG" else giris*(1-p["tp_sabit"]),6)
                    acik_poz={"yon":sinyal,"giris":giris,"tp":tp_v,"sl":sl_v}
                i+=1
            return islemler

        s_isl = run_backtest(False)
        d_isl = run_backtest(True)

        def ozet2(isl):
            if not isl: return 0,0,0,0,0
            tp_s=sum(1 for x in isl if x['sonuc']=='TP')
            sl_s=sum(1 for x in isl if x['sonuc']=='SL')
            top=tp_s+sl_s
            wr=tp_s/top*100 if top>0 else 0
            net=sum(x['pnl'] for x in isl)*KALDIRAC*SERMAYE
            ort=sum(x['tp_mesafe'] for x in isl if x['sonuc']=='TP')/tp_s*100 if tp_s>0 else 0
            return top,wr,ort,net,tp_s

        s_top,s_wr,s_ort,s_net,s_tp = ozet2(s_isl)
        d_top,d_wr,d_ort,d_net,d_tp = ozet2(d_isl)
        fark = d_net - s_net
        fark_str = f"+{fark:.0f}$" if fark>=0 else f"{fark:.0f}$"
        kazanan = "DIN" if fark>0 else ("SAB" if fark<0 else "ESİT")

        print(f"  {isim:<10} {s_top:>6} {s_wr:>4.0f}% {s_ort:>6.2f}% {s_net:>+7.0f}$   {d_top:>6} {d_wr:>4.0f}% {d_ort:>6.2f}% {d_net:>+7.0f}$  {fark_str:>7} [{kazanan}]")

        # Toplam istatistik
        for d,isl in [(tum_sabit,s_isl),(tum_dinamik,d_isl)]:
            tp_s2=sum(1 for x in isl if x['sonuc']=='TP')
            sl_s2=sum(1 for x in isl if x['sonuc']=='SL')
            net2=sum(x['pnl'] for x in isl)*KALDIRAC*SERMAYE
            d[gun]["tp"]+=tp_s2; d[gun]["sl"]+=sl_s2; d[gun]["net"]+=net2

# ── GENEL ÖZET ───────────────────────────────────────────────
print(f"\n{'='*75}")
print(f"  GENEL ÖZET — 5 COİN TOPLAM")
print(f"{'='*75}")
print(f"  {'PERIYOT':<10} {'SABİT TP':^22} {'DİNAMİK TP':^22} {'FARK':>8} {'KAZANAN':>8}")
print(f"  {'-'*68}")
for isim, gun in PERIYOTLAR:
    s = tum_sabit[gun]; d = tum_dinamik[gun]
    s_top=s["tp"]+s["sl"]; d_top=d["tp"]+d["sl"]
    s_wr=s["tp"]/s_top*100 if s_top>0 else 0
    d_wr=d["tp"]/d_top*100 if d_top>0 else 0
    fark=d["net"]-s["net"]
    fark_str=f"+{fark:.0f}$" if fark>=0 else f"{fark:.0f}$"
    kazanan="DİNAMİK ✓" if fark>0 else ("SABİT ✓" if fark<0 else "EŞİT")
    print(f"  {isim:<10} {s_top:>4}isl {s_wr:>4.0f}% {s['net']:>+7.0f}$   {d_top:>4}isl {d_wr:>4.0f}% {d['net']:>+7.0f}$  {fark_str:>7} {kazanan}")

print(f"{'='*75}")
