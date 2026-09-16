"""
Emir yürütme. İki sınıf aynı arayüzü sunar:
  GolgeBorsa  — emir göndermez; sanal bakiye ve pozisyonları mumlarla simüle eder
  GercekBorsa — Bybit demo veya canlı hesapta emir gönderir
"""
import time
from decimal import Decimal, ROUND_HALF_UP
from pybit.unified_trading import HTTP
import ai_ayarlar as A
import risk_kalkani


def simdi_ms():
    return int(time.time() * 1000)


def sayi_metni(x):
    return format(Decimal(str(x)).normalize(), "f")


def islem_kaydi(sembol, p, cikis, net_pnl, sebep, kapanis_ms):
    return {
        "sembol": sembol,
        "yon": p["yon"],
        "giris": p["giris"],
        "cikis": cikis,
        "miktar": p["miktar"],
        "pnl_usdt": round(net_pnl, 2),
        "r": round(net_pnl / p["risk_usd"], 2) if p.get("risk_usd") else None,
        "guven": p.get("guven"),
        "sebep": sebep,
        "acilis_ms": p.get("acilis_ms"),
        "kapanis_ms": kapanis_ms,
        "sure_dk": (kapanis_ms - p["acilis_ms"]) // 60000 if p.get("acilis_ms") else None,
    }


class GolgeBorsa:
    def __init__(self, durum):
        self.d = durum.setdefault("golge", {"bakiye": A.GOLGE_BASLANGIC_BAKIYE, "pozisyonlar": {}})

    def bakiye(self):
        return self.d["bakiye"]

    def pozisyonlar(self):
        return self.d["pozisyonlar"]

    def ac(self, plan):
        kayma = plan["fiyat"] * A.KAYMA_YUZDE / 100
        giris = plan["fiyat"] + kayma if plan["yon"] == "LONG" else plan["fiyat"] - kayma
        self.d["pozisyonlar"][plan["sembol"]] = {
            "yon": plan["yon"], "giris": giris, "miktar": plan["miktar"],
            "sl": plan["sl"], "ilk_sl": plan["sl"], "tp": plan["tp"], "risk_usd": plan["risk_usd"],
            "en_iyi": giris, "guven": plan["guven"], "acilis_ms": simdi_ms(),
            # İçinde bulunulan 15dk mumundan itibaren SL/TP kontrol edilir
            "kontrol_ms": simdi_ms() // 900_000 * 900_000,
        }
        return True, f"Sanal giriş {giris:.6g}"

    def _kapat(self, sembol, cikis_ham, sebep, zaman_ms):
        p = self.d["pozisyonlar"].pop(sembol)
        kayma = cikis_ham * A.KAYMA_YUZDE / 100
        cikis = cikis_ham - kayma if p["yon"] == "LONG" else cikis_ham + kayma
        brut = (cikis - p["giris"]) * p["miktar"] * (1 if p["yon"] == "LONG" else -1)
        komisyon = (p["giris"] + cikis) * p["miktar"] * A.KOMISYON_YUZDE / 100
        net = brut - komisyon
        self.d["bakiye"] += net
        return islem_kaydi(sembol, p, cikis, net, sebep, zaman_ms)

    def kapat(self, sembol, fiyat):
        return True, self._kapat(sembol, fiyat, "AI KAPAT", simdi_ms())

    def kar_kilitle(self, mumlar15, fiyatlar, kurallar):
        return []  # Gölge modda guncelle() içinde mum mum yapılır

    def guncelle(self, mumlar15):
        """Açılıştan bu yana kapanan 15dk mumlarında SL/TP'ye değildi mi bakar."""
        kapananlar = []
        for sembol in list(self.d["pozisyonlar"]):
            p = self.d["pozisyonlar"][sembol]
            df = mumlar15.get(sembol)
            if df is None:
                continue
            for _, m in df[df["Time"] >= p["kontrol_ms"]].iterrows():
                zaman = int(m.Time) + 900_000
                long_ = p["yon"] == "LONG"
                sl_degdi = m.Low <= p["sl"] if long_ else m.High >= p["sl"]
                tp_degdi = m.High >= p["tp"] if long_ else m.Low <= p["tp"]
                # Aynı mumda ikisi de değdiyse hangisinin önce olduğu bilinmez → kötümser: SL
                if sl_degdi:
                    sebep = "SL" if p["sl"] == p["ilk_sl"] else "KILITLI SL"
                    kapananlar.append(self._kapat(sembol, p["sl"], sebep, zaman))
                    break
                if tp_degdi:
                    kapananlar.append(self._kapat(sembol, p["tp"], "TP", zaman))
                    break
                # Mum kapanınca en iyi fiyat güncellenir; taşınan SL bir sonraki mumdan itibaren geçerli
                p["en_iyi"] = max(p["en_iyi"], m.High) if long_ else min(p["en_iyi"], m.Low)
                yeni = risk_kalkani.kilitli_sl(p["yon"], p["giris"], p["ilk_sl"], p["sl"], p["en_iyi"])
                if yeni is not None:
                    p["sl"] = yeni
                p["kontrol_ms"] = zaman
        return kapananlar


class GercekBorsa:
    def __init__(self, durum):
        if not (A.BYBIT_API_KEY and A.BYBIT_API_SECRET):
            raise SystemExit("BYBIT_API_KEY / BYBIT_API_SECRET ortam değişkenleri tanımlı değil.")
        self.durum = durum
        self.meta = durum.setdefault("gercek_meta", {})
        durum.setdefault("gercek_son_kontrol_ms", simdi_ms())
        self.s = HTTP(demo=(A.MOD == "demo"), api_key=A.BYBIT_API_KEY, api_secret=A.BYBIT_API_SECRET)

    def bakiye(self):
        coin = self.s.get_wallet_balance(accountType="UNIFIED", coin="USDT")["result"]["list"][0]["coin"][0]
        return float(coin.get("equity") or coin["walletBalance"])

    def pozisyonlar(self):
        sonuc = {}
        for p in self.s.get_positions(category="linear", settleCoin="USDT")["result"]["list"]:
            if p["symbol"] not in A.COINLER or float(p["size"]) <= 0:
                continue
            giris, sl = float(p["avgPrice"]), float(p["stopLoss"] or 0)
            meta = self.meta.get(p["symbol"], {})
            sonuc[p["symbol"]] = {
                "yon": "LONG" if p["side"] == "Buy" else "SHORT",
                "giris": giris, "miktar": float(p["size"]),
                "sl": sl, "tp": float(p["takeProfit"] or 0),
                "risk_usd": meta.get("risk_usd") or (abs(giris - sl) * float(p["size"]) if sl else None),
                "guven": meta.get("guven"), "ilk_sl": meta.get("ilk_sl"),
                "acilis_ms": meta.get("acilis_ms") or int(p["createdTime"]),
            }
        return sonuc

    def ac(self, plan):
        try:
            self.s.set_leverage(category="linear", symbol=plan["sembol"],
                                buyLeverage=str(A.KALDIRAC), sellLeverage=str(A.KALDIRAC))
        except Exception as e:
            if "110043" not in str(e):  # 110043 = kaldıraç zaten aynı
                return False, f"Kaldıraç ayarlanamadı: {e}"
        try:
            r = self.s.place_order(
                category="linear", symbol=plan["sembol"],
                side="Buy" if plan["yon"] == "LONG" else "Sell",
                orderType="Market", qty=sayi_metni(plan["miktar"]),
                stopLoss=sayi_metni(plan["sl"]), takeProfit=sayi_metni(plan["tp"]),
                tpslMode="Full", slTriggerBy="LastPrice", tpTriggerBy="LastPrice",
                slOrderType="Market", tpOrderType="Market", positionIdx=0,
            )
        except Exception as e:
            return False, f"Emir hatası: {e}"
        if r["retCode"] != 0:
            return False, f"Emir reddedildi: {r['retMsg']}"
        self.meta[plan["sembol"]] = {"risk_usd": plan["risk_usd"], "guven": plan["guven"],
                                     "ilk_sl": plan["sl"], "acilis_ms": simdi_ms()}
        return True, f"Emir {r['result']['orderId']}"

    def kapat(self, sembol, fiyat):
        p = self.pozisyonlar().get(sembol)
        if not p:
            return False, "Pozisyon bulunamadı"
        try:
            r = self.s.place_order(
                category="linear", symbol=sembol,
                side="Sell" if p["yon"] == "LONG" else "Buy",
                orderType="Market", qty=sayi_metni(p["miktar"]), reduceOnly=True, positionIdx=0,
            )
        except Exception as e:
            return False, f"Kapatma hatası: {e}"
        if r["retCode"] != 0:
            return False, f"Kapatma reddedildi: {r['retMsg']}"
        return True, None  # İşlem kaydı borsanın closed-pnl verisinden guncelle() ile gelir

    def kar_kilitle(self, mumlar15, fiyatlar, kurallar):
        """Açılıştan beri görülen en iyi fiyata göre borsadaki SL'yi yukarı taşır."""
        mesajlar = []
        for sembol, p in self.pozisyonlar().items():
            df, fiyat = mumlar15.get(sembol), fiyatlar.get(sembol)
            if not p["ilk_sl"] or df is None or not fiyat:
                continue
            long_ = p["yon"] == "LONG"
            sonra = df[df["Time"] >= p["acilis_ms"] // 900_000 * 900_000]
            en_iyi = max([fiyat] + list(sonra["High"])) if long_ else min([fiyat] + list(sonra["Low"]))
            yeni = risk_kalkani.kilitli_sl(p["yon"], p["giris"], p["ilk_sl"], p["sl"], en_iyi)
            if yeni is not None:
                yeni = risk_kalkani.adima_yuvarla(yeni, kurallar[sembol]["tick"], ROUND_HALF_UP)
            if yeni is None or yeni == p["sl"] or (yeni >= fiyat if long_ else yeni <= fiyat):
                continue  # Fiyat kilit seviyesinin gerisine döndüyse borsa reddeder; mevcut SL korunur
            try:
                self.s.set_trading_stop(category="linear", symbol=sembol, stopLoss=sayi_metni(yeni),
                                        slTriggerBy="LastPrice", tpslMode="Full", positionIdx=0)
                mesajlar.append(f"{sembol} SL {p['sl']} → {yeni:.6g}")
            except Exception as e:
                mesajlar.append(f"{sembol} SL taşınamadı: {e}")
        return mesajlar

    def guncelle(self, mumlar15):
        """Son kontrolden beri borsada kapanan işlemleri (SL, TP, AI KAPAT, manuel) getirir."""
        bas = max(self.durum["gercek_son_kontrol_ms"], simdi_ms() - 6 * 86_400_000)
        kayitlar = self.s.get_closed_pnl(category="linear", startTime=bas, limit=100)["result"]["list"]
        kapananlar = []
        for k in sorted(kayitlar, key=lambda x: int(x["updatedTime"])):
            self.durum["gercek_son_kontrol_ms"] = max(self.durum["gercek_son_kontrol_ms"], int(k["updatedTime"]) + 1)
            if k["symbol"] not in A.COINLER:
                continue
            meta = self.meta.pop(k["symbol"], {})
            p = {
                "yon": "LONG" if k["side"] == "Sell" else "SHORT",  # side = kapatan emrin yönü
                "giris": float(k["avgEntryPrice"]), "miktar": float(k["qty"]),
                "risk_usd": meta.get("risk_usd"), "guven": meta.get("guven"), "acilis_ms": meta.get("acilis_ms"),
            }
            kapananlar.append(islem_kaydi(k["symbol"], p, float(k["avgExitPrice"]), float(k["closedPnl"]),
                                          "borsa", int(k["updatedTime"])))
        return kapananlar
