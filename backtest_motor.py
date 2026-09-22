"""
Geçmiş veride tam sistem simülasyonu.

Canlı botun aynı parçalarını kullanır: kurulumlar.py (tarayıcı),
yerel_beyin.py (karar), risk_kalkani.py (limitler), ogrenme.py (öğrenme).
Tek fark, emirleri borsaya göndermek yerine mum mum simüle etmesi.

Kullanım:
    python3 veri_indir.py 365        # önce veri
    python3 backtest_motor.py        # sonra simülasyon

Gerçekçilik için modellenenler: limit emir dolumu ve süre aşımı, mum içi
SL/TP, kâr kilidi, maker/taker komisyonu, kayma, 8 saatlik funding.
Modellenemeyenler: emir defteri derinliği, geçmiş funding oranının gerçek
değeri (sabit varsayıldı), open interest ve long/short oranı (veri yok).
"""
import json
import os
from collections import defaultdict

import numpy as np
import pandas as pd

import ai_ayarlar as A
import kurulumlar
import ogrenme
import piyasa
import risk_kalkani
import yerel_beyin
from indikatorler import ema, rsi, atr, macd_histogram, bollinger

VERI_DIZINI = "veri"
GUN = 365
FUNDING_VARSAYIM = 0.01  # Geçmiş funding verisi yok; tipik pozitif oran (%)


def yukle(sembol, aralik):
    yol = os.path.join(VERI_DIZINI, f"{sembol}_{aralik}_{GUN}g.json")
    with open(yol) as f:
        ham = json.load(f)
    df = pd.DataFrame(ham, columns=["Time", "Open", "High", "Low", "Close", "Vol", "Turn"]).astype(float)
    return df.sort_values("Time").reset_index(drop=True)


def gostergeler(df, ema_listesi, bollinger_ekle=False):
    """Tüm seriyi bir kez hesapla; simülasyon sırasında sadece okunur."""
    c, g = df["Close"], {}
    for n in ema_listesi:
        g[f"ema{n}"] = ema(c, n).values
    g["rsi"] = rsi(c).values
    arti_di, eksi_di, adx = piyasa.di_adx(df)
    g["arti_di"], g["eksi_di"], g["adx"] = arti_di.values, eksi_di.values, adx.values
    g["atr"] = atr(df["High"], df["Low"], c).values
    g["macd"] = (macd_histogram(c) / c * 100).values
    if bollinger_ekle:
        _, _, _, pctb, bw = bollinger(c)
        g["pctb"] = pctb.values
        g["bw_yuzdelik"] = (bw.rolling(120).rank(pct=True) * 100).values
        tipik = (df["High"] + df["Low"] + c) / 3
        vwap = (tipik * df["Vol"]).rolling(96).sum() / df["Vol"].rolling(96).sum()
        g["vwap"] = vwap.values
        g["hacim_orani"] = (df["Vol"] / df["Vol"].rolling(20).mean().shift(1)).values
    return g


def zaman_dilimi(g, i, ema_listesi, fiyat, macd_ekle=True):
    o = {f"ema{n}": piyasa.yuv(g[f"ema{n}"][i]) for n in ema_listesi}
    o.update({"rsi": round(float(g["rsi"][i]), 1), "adx": round(float(g["adx"][i]), 1),
              "arti_di": round(float(g["arti_di"][i]), 1), "eksi_di": round(float(g["eksi_di"][i]), 1),
              "atr": piyasa.yuv(g["atr"][i]), "atr_yuzde": round(g["atr"][i] / fiyat * 100, 3)})
    if macd_ekle:
        o["macd_hist_yuzde_son3"] = [round(float(x), 4) for x in g["macd"][i - 2:i + 1]]
    return o


def pivot_seviyeleri(df1s, i, fiyat, pencere=3, bak=168):
    h, l = df1s["High"].values, df1s["Low"].values
    bas = max(pencere, i - bak)
    direncler, destekler = [], []
    for j in range(bas, i - pencere):
        if h[j] == h[j - pencere:j + pencere + 1].max() and h[j] > fiyat:
            direncler.append(h[j])
        if l[j] == l[j - pencere:j + pencere + 1].min() and l[j] < fiyat:
            destekler.append(l[j])
    return sorted(set(destekler), reverse=True)[:3], sorted(set(direncler))[:3]


class Simulasyon:
    """Emir ve pozisyon yürütmesinin mum bazlı karşılığı."""

    def __init__(self, bakiye):
        self.bakiye = bakiye
        self.zirve = bakiye
        self.pozisyonlar, self.bekleyen, self.islemler = {}, {}, []
        self.egri = []

    def emir_ver(self, plan, zaman):
        self.bekleyen[plan["sembol"]] = dict(plan, olusturma=zaman)

    def iptal(self, sembol):
        self.bekleyen.pop(sembol, None)

    def _kapat(self, sembol, cikis_ham, sebep, zaman):
        p = self.pozisyonlar.pop(sembol)
        long_ = p["yon"] == "LONG"
        kayma = cikis_ham * A.KAYMA_YUZDE / 100
        cikis = cikis_ham - kayma if long_ else cikis_ham + kayma
        brut = (cikis - p["giris"]) * p["miktar"] * (1 if long_ else -1)
        komisyon = (p["giris"] * A.KOMISYON_MAKER_YUZDE + cikis * A.KOMISYON_TAKER_YUZDE) * p["miktar"] / 100
        net = brut - komisyon
        self.bakiye += net
        self.zirve = max(self.zirve, self.bakiye)
        self.islemler.append({"sembol": sembol, "yon": p["yon"], "kurulum": p.get("kurulum"),
                              "ozellikler": p.get("ozellikler") or {},
                              "giris": p["giris"], "cikis": cikis, "pnl_usdt": round(net, 2),
                              "r": round(net / p["risk_usd"], 2) if p["risk_usd"] else None,
                              "guven": p.get("guven"), "sebep": sebep, "zaman": zaman,
                              "sure_dk": (zaman - p["acilis"]) // 60000})

    def mum_isle(self, sembol, mum, kurallar):
        """Bir 15dk mumu boyunca bekleyen emir ve açık pozisyonu yürütür."""
        zaman, yuksek, dusuk, kapanis = int(mum[0]), mum[2], mum[3], mum[4]
        e = self.bekleyen.get(sembol)
        if e:
            long_ = e["yon"] == "LONG"
            if (zaman - e["olusturma"]) / 60000 >= A.EMIR_GECERLILIK_DK:
                self.bekleyen.pop(sembol)
            elif (dusuk <= e["sl"]) if long_ else (yuksek >= e["sl"]):
                self.bekleyen.pop(sembol)  # Dolmadan stop seviyesi geçildi
            elif (dusuk <= e["fiyat"]) if long_ else (yuksek >= e["fiyat"]):
                self.bekleyen.pop(sembol)
                self.pozisyonlar[sembol] = {
                    "yon": e["yon"], "kurulum": e.get("kurulum"), "ozellikler": e.get("ozellikler"),
                    "giris": e["fiyat"],
                    "miktar": e["miktar"], "sl": e["sl"], "ilk_sl": e["sl"], "tp": e["tp"],
                    "risk_usd": e["risk_usd"], "guven": e["guven"], "en_iyi": e["fiyat"],
                    "acilis": zaman, "son_funding": zaman}

        p = self.pozisyonlar.get(sembol)
        if not p:
            return
        long_ = p["yon"] == "LONG"
        if (dusuk <= p["sl"]) if long_ else (yuksek >= p["sl"]):
            self._kapat(sembol, p["sl"], "SL" if p["sl"] == p["ilk_sl"] else "KILITLI SL", zaman)
            return
        if (yuksek >= p["tp"]) if long_ else (dusuk <= p["tp"]):
            self._kapat(sembol, p["tp"], "TP", zaman)
            return
        # Kâr kilidi: mumun gördüğü en iyi fiyata göre stop yukarı taşınır
        p["en_iyi"] = max(p["en_iyi"], yuksek) if long_ else min(p["en_iyi"], dusuk)
        yeni = risk_kalkani.kilitli_sl(p["yon"], p["giris"], p["ilk_sl"], p["sl"], p["en_iyi"])
        if yeni is not None:
            p["sl"] = risk_kalkani.adima_yuvarla(yeni, kurallar["tick"])
        # Funding: 8 saatte bir
        periyot = 8 * 3_600_000
        adet = zaman // periyot - p["son_funding"] // periyot
        if adet > 0:
            self.bakiye -= kapanis * p["miktar"] * (FUNDING_VARSAYIM / 100) * adet * (1 if long_ else -1)
            p["son_funding"] = zaman


def calistir(baslangic_bakiye=1000.0, adim=2, ogrenme_acik=True, bas=0.0, bit=1.0):
    veri = {s: {a: yukle(s, a) for a in ("15", "60", "240")} for s in A.COINLER}
    g15 = {s: gostergeler(veri[s]["15"], [20], bollinger_ekle=True) for s in A.COINLER}
    g1s = {s: gostergeler(veri[s]["60"], [20, 50]) for s in A.COINLER}
    g4s = {s: gostergeler(veri[s]["240"], [20, 50, 200]) for s in A.COINLER}
    kurallar = {s: {"adim": 0.001 if s == "BTCUSDT" else (1 if s == "XRPUSDT" else 0.1),
                    "min_miktar": 0.001 if s == "BTCUSDT" else (1 if s == "XRPUSDT" else 0.1),
                    "min_deger": 5,
                    "tick": 0.1 if s == "BTCUSDT" else (0.0001 if s == "XRPUSDT" else 0.01)}
                for s in A.COINLER}

    t15 = {s: veri[s]["15"]["Time"].values for s in A.COINLER}
    t1s = {s: veri[s]["60"]["Time"].values for s in A.COINLER}
    t4s = {s: veri[s]["240"]["Time"].values for s in A.COINLER}
    mumlar15 = {s: veri[s]["15"][["Time", "Open", "High", "Low", "Close"]].values for s in A.COINLER}

    sim = Simulasyon(baslangic_bakiye)
    durum = {"bekleme": {}, "son_islemler": [], "gun": None, "gun_pnl": 0.0,
             "gun_baslangic_bakiye": baslangic_bakiye, "gun_islem_sayisi": 0,
             "zirve_bakiye": baslangic_bakiye, "son_bakiye": baslangic_bakiye}
    n_tam = min(len(t15[s]) for s in A.COINLER)
    basla = max(300, int(n_tam * bas))  # Göstergelerin ısınması için en az 300 mum
    n = int(n_tam * bit)

    for i in range(basla, n):
        zaman = int(t15[A.COINLER[0]][i])
        for s in A.COINLER:
            sim.mum_isle(s, mumlar15[s][i], kurallar[s])

        if i % adim or i < basla + 5:
            continue

        # Kapanan işlemler öğrenmeye ve günlük sayaçlara yansısın
        yeni_islemler = sim.islemler[len(durum["son_islemler"]):]
        for isl in yeni_islemler:
            durum["gun_pnl"] += isl["pnl_usdt"]
            if isl["pnl_usdt"] < 0:
                durum["bekleme"][isl["sembol"]] = zaman + A.SL_SONRASI_BEKLEME_DK * 60_000
        durum["son_islemler"] = list(sim.islemler)
        gun = zaman // 86_400_000
        if durum["gun"] != gun:
            durum.update(gun=gun, gun_pnl=0.0, gun_islem_sayisi=0, gun_baslangic_bakiye=sim.bakiye)
        durum["son_bakiye"], durum["zirve_bakiye"] = sim.bakiye, sim.zirve
        if ogrenme_acik:
            son = sim.islemler[-ogrenme.PENCERE:]
            durum["kurulum_istatistigi"] = ogrenme.istatistik(son)
            durum["risk_carpani"] = ogrenme.risk_carpani(son)[0]

        # Her coin için o ana ait özet
        veriler = {}
        for s in A.COINLER:
            j1 = int(np.searchsorted(t1s[s], zaman, side="right")) - 1
            j4 = int(np.searchsorted(t4s[s], zaman, side="right")) - 1
            if j1 < 200 or j4 < 250:
                continue
            fiyat = float(mumlar15[s][i][4])
            o15 = zaman_dilimi(g15[s], i, [20], fiyat)
            o15.update({"bb_yuzde_b": round(float(g15[s]["pctb"][i]), 2),
                        "bb_genislik_yuzdelik": round(float(g15[s]["bw_yuzdelik"][i] or 50)),
                        "hacim_orani": round(float(g15[s]["hacim_orani"][i]), 2),
                        "vwap24s_mesafe_yuzde": round((fiyat / float(g15[s]["vwap"][i]) - 1) * 100, 2)})
            destekler, direncler = pivot_seviyeleri(veri[s]["60"], j1, fiyat)
            s24 = veri[s]["60"].iloc[max(0, j1 - 23):j1 + 1]
            s7g = veri[s]["240"].iloc[max(0, j4 - 41):j4 + 1]
            o = {"sembol": s, "fiyat": fiyat, "degisim_24s_yuzde": 0,
                 "turev": {"funding_yuzde": FUNDING_VARSAYIM},
                 "4s": zaman_dilimi(g4s[s], j4, [20, 50, 200], fiyat, macd_ekle=False),
                 "1s": zaman_dilimi(g1s[s], j1, [20, 50], fiyat),
                 "15dk": o15,
                 "seviyeler": {"direncler": [piyasa.yuv(x) for x in direncler],
                               "destekler": [piyasa.yuv(x) for x in destekler],
                               "yuksek_24s": piyasa.yuv(s24["High"].max()),
                               "dusuk_24s": piyasa.yuv(s24["Low"].min()),
                               "yuksek_7g": piyasa.yuv(s7g["High"].max()),
                               "dusuk_7g": piyasa.yuv(s7g["Low"].min())},
                 "son_mumlar_15dk": [[piyasa.yuv(m[1]), piyasa.yuv(m[2]), piyasa.yuv(m[3]),
                                      piyasa.yuv(m[4]), round(float(g15[s]["hacim_orani"][i - k] or 0), 2)]
                                     for k, m in enumerate(mumlar15[s][i - 7:i + 1][::-1])][::-1],
                 "son_mumlar_1s": []}
            veriler[s] = kurulumlar.tara(o)

        if not veriler:
            continue
        cikti, _ = yerel_beyin.karar_al(veriler, sim.pozisyonlar, durum)
        mesgul = dict(sim.pozisyonlar, **sim.bekleyen)
        for karar in sorted(cikti["kararlar"], key=lambda k: -k["guven"]):
            s = karar["sembol"]
            if s not in veriler:
                continue
            if karar["eylem"] == "KAPAT" and s in sim.pozisyonlar:
                sim._kapat(s, veriler[s]["fiyat"], "AI KAPAT", zaman)
                continue
            if karar["eylem"] in ("BEKLE", "TUT"):
                sim.iptal(s)
                continue
            if s in mesgul:
                sim.iptal(s)
                mesgul.pop(s, None)
            plan, _ = risk_kalkani.giris_denetle(karar, veriler[s]["fiyat"], veriler[s]["15dk"]["atr"],
                                                 kurallar[s], durum, sim.bakiye, mesgul, zaman)
            if plan:
                o = veriler[s]
                plan["ozellikler"] = {
                    "rejim": o["rejim"], "yon": karar["eylem"], "guven": karar["guven"],
                    "rsi15": o["15dk"]["rsi"], "rsi4s": o["4s"]["rsi"],
                    "adx4s": o["4s"]["adx"], "adx1s": o["1s"]["adx"],
                    "hacim": o["15dk"]["hacim_orani"], "bb_genislik": o["15dk"]["bb_genislik_yuzdelik"],
                    "vwap_mesafe": o["15dk"]["vwap24s_mesafe_yuzde"],
                    "atr_yuzde": o["15dk"]["atr_yuzde"],
                    "saat": (zaman // 3_600_000) % 24,
                    "ay": zaman // (30 * 86_400_000)}
                sim.emir_ver(plan, zaman)
                mesgul[s] = plan
        sim.egri.append((zaman, sim.bakiye))
    return sim


def rapor(sim, baslangic=1000.0):
    islemler = sim.islemler
    print(f"\n{'=' * 64}\n  BACKTEST SONUCU — {GUN} gün, {', '.join(A.COINLER)}\n{'=' * 64}")
    if not islemler:
        print("  Hiç işlem açılmadı.")
        return
    pnl = [i["pnl_usdt"] for i in islemler]
    rler = [i["r"] for i in islemler if i["r"] is not None]
    kazanan = sum(p > 0 for p in pnl)
    kum, tepe, maxdd = baslangic, baslangic, 0.0
    for p in pnl:
        kum += p
        tepe = max(tepe, kum)
        maxdd = max(maxdd, (tepe - kum) / tepe * 100)
    print(f"  İşlem sayısı   : {len(islemler)}  (~{len(islemler)/GUN*30:.1f} / ay)")
    print(f"  Kazanma oranı  : %{kazanan / len(islemler) * 100:.1f}")
    print(f"  Ortalama R     : {sum(rler) / len(rler):+.3f}   toplam {sum(rler):+.1f}R")
    print(f"  Bakiye         : {baslangic:.0f} → {sim.bakiye:.2f} USDT  (%{(sim.bakiye/baslangic-1)*100:+.1f})")
    print(f"  Max düşüş      : %{maxdd:.1f}")
    print(f"  Kapanış sebebi : {dict(pd.Series([i['sebep'] for i in islemler]).value_counts())}")

    print("\n  Kurulum bazında:")
    gruplar = defaultdict(list)
    for i in islemler:
        gruplar[i["kurulum"] or "?"].append(i)
    for ad, g in sorted(gruplar.items(), key=lambda x: -sum(i["r"] or 0 for i in x[1])):
        r = [i["r"] for i in g if i["r"] is not None]
        print(f"    {ad:22} {len(g):4} işlem | %{sum(i['pnl_usdt']>0 for i in g)/len(g)*100:3.0f} kazanç "
              f"| ort {sum(r)/len(r):+.2f}R | toplam {sum(r):+6.1f}R")

    print("\n  Coin bazında:")
    for s in A.COINLER:
        g = [i for i in islemler if i["sembol"] == s]
        if not g:
            continue
        r = [i["r"] for i in g if i["r"] is not None]
        print(f"    {s:10} {len(g):4} işlem | ort {sum(r)/len(r):+.2f}R | toplam {sum(r):+6.1f}R")


if __name__ == "__main__":
    rapor(calistir())


def kosul_analizi(islemler, esik=25):
    """İşlemleri giriş anındaki koşullara göre gruplayıp ortalama R'yi gösterir.

    Parametre taraması DEĞİL: hangi koşulda açılan işlemlerin daha iyi sonuç
    verdiğini ölçer. Az örnekli gruplar gösterilmez (gürültü).
    """
    def kova(ad, deger):
        if deger is None:
            return None
        if ad == "rsi15":
            return "rsi15 <35" if deger < 35 else "rsi15 35-45" if deger < 45 else \
                   "rsi15 45-55" if deger < 55 else "rsi15 55-65" if deger < 65 else "rsi15 >65"
        if ad == "adx4s":
            return "adx4s <20" if deger < 20 else "adx4s 20-30" if deger < 30 else "adx4s >30"
        if ad == "hacim":
            return "hacim <1" if deger < 1 else "hacim 1-1.5" if deger < 1.5 else "hacim >1.5"
        if ad == "bb_genislik":
            return "bant <30" if deger < 30 else "bant 30-70" if deger < 70 else "bant >70"
        if ad == "vwap_mesafe":
            return "vwap uzak(-)" if deger < -0.5 else "vwap yakın" if deger < 0.5 else "vwap uzak(+)"
        if ad == "saat":
            return "asya (0-8)" if deger < 8 else "londra (8-14)" if deger < 14 else "ny (14-22)" \
                   if deger < 22 else "kapanış (22-24)"
        if ad == "guven":
            return "güven 65-70" if deger < 70 else "güven 70-80" if deger < 80 else "güven 80+"
        return str(deger)

    print(f"\n  Koşul analizi (en az {esik} işlem olan gruplar):")
    for alan in ("kurulum", "rejim", "yon", "guven", "rsi15", "adx4s", "hacim", "bb_genislik",
                 "vwap_mesafe", "saat"):
        gruplar = defaultdict(list)
        for i in islemler:
            oz = i.get("ozellikler") or {}
            deger = i.get(alan) if alan in ("kurulum",) else oz.get(alan)
            k = kova(alan, deger)
            if k is not None and i.get("r") is not None:
                gruplar[k].append(i["r"])
        satirlar = [(k, len(v), sum(v) / len(v)) for k, v in gruplar.items() if len(v) >= esik]
        if not satirlar:
            continue
        print(f"    {alan}:")
        for k, adet, ort in sorted(satirlar, key=lambda x: -x[2]):
            isaret = "✓" if ort > 0.05 else ("✗" if ort < -0.05 else "·")
            print(f"      {isaret} {k:16} {adet:4} işlem | ort {ort:+.3f}R")
