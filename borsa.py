"""
Emir yürütme. İki sınıf aynı arayüzü sunar:
  GolgeBorsa  — emir göndermez; sanal bakiye ve pozisyonları canlı fiyatla simüle eder
  GercekBorsa — Bybit demo veya canlı hesapta emir gönderir

Arayüz:
  bakiye() / pozisyonlar() / ac(plan) / kapat(sembol, fiyat)
  gozcu(fiyatlar, kurallar) → (kapanan işlemler, mesajlar)   # dakikada bir
  bosluk_tara(mumlar15)     → kapanan işlemler                # bot kapalıyken olanlar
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
            "en_iyi": giris, "guven": plan["guven"], "acilis_ms": simdi_ms(), "kontrol_ms": simdi_ms(),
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

    def _sl_tasi(self, sembol, p, fiyat, kurallar):
        long_ = p["yon"] == "LONG"
        p["en_iyi"] = max(p["en_iyi"], fiyat) if long_ else min(p["en_iyi"], fiyat)
        yeni = risk_kalkani.kilitli_sl(p["yon"], p["giris"], p["ilk_sl"], p["sl"], p["en_iyi"])
        if yeni is None:
            return None
        yeni = risk_kalkani.adima_yuvarla(yeni, kurallar[sembol]["tick"], ROUND_HALF_UP)
        if yeni == p["sl"] or (yeni - p["sl"]) * (1 if long_ else -1) <= 0:
            return None
        eski, p["sl"] = p["sl"], yeni
        return f"{sembol} SL {eski:.6g} → {yeni:.6g}"

    def gozcu(self, fiyatlar, kurallar):
        """Canlı fiyatla SL/TP kontrolü ve kâr kilidi — mum kapanışını beklemez."""
        kapananlar, mesajlar = [], []
        for sembol in list(self.d["pozisyonlar"]):
            p = self.d["pozisyonlar"][sembol]
            fiyat = fiyatlar.get(sembol)
            if not fiyat:
                continue
            p["kontrol_ms"] = simdi_ms()
            long_ = p["yon"] == "LONG"
            if (fiyat <= p["sl"]) if long_ else (fiyat >= p["sl"]):
                sebep = "SL" if p["sl"] == p["ilk_sl"] else "KILITLI SL"
                # Fiyat seviyeyi aşarak geldiyse gerçekçi olan kötü dolum
                kapananlar.append(self._kapat(sembol, min(fiyat, p["sl"]) if long_ else max(fiyat, p["sl"]),
                                              sebep, simdi_ms()))
                continue
            if (fiyat >= p["tp"]) if long_ else (fiyat <= p["tp"]):
                kapananlar.append(self._kapat(sembol, p["tp"], "TP", simdi_ms()))
                continue
            mesaj = self._sl_tasi(sembol, p, fiyat, kurallar)
            if mesaj:
                mesajlar.append(mesaj)
        return kapananlar, mesajlar

    def bosluk_tara(self, mumlar15):
        """Bot kapalıyken kapanmış mumlarda SL/TP'ye değilmiş mi bakar (yeniden başlatma boşluğu)."""
        kapananlar = []
        for sembol in list(self.d["pozisyonlar"]):
            p = self.d["pozisyonlar"][sembol]
            df = mumlar15.get(sembol)
            if df is None:
                continue
            for _, m in df[df["Time"] + 900_000 > p["kontrol_ms"]].iterrows():
                zaman = int(m.Time) + 900_000
                long_ = p["yon"] == "LONG"
                if (m.Low <= p["sl"]) if long_ else (m.High >= p["sl"]):
                    sebep = "SL" if p["sl"] == p["ilk_sl"] else "KILITLI SL"
                    kapananlar.append(self._kapat(sembol, p["sl"], sebep, zaman))
                    break
                if (m.High >= p["tp"]) if long_ else (m.Low <= p["tp"]):
                    kapananlar.append(self._kapat(sembol, p["tp"], "TP", zaman))
                    break
                p["en_iyi"] = max(p["en_iyi"], m.High) if long_ else min(p["en_iyi"], m.Low)
                p["kontrol_ms"] = zaman
        return kapananlar


class GercekBorsa:
    def __init__(self, durum):
        if not (A.BYBIT_API_KEY and A.BYBIT_API_SECRET):
            raise SystemExit("BYBIT_API_KEY / BYBIT_API_SECRET tanımlı değil (anahtarlar.env).")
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
        sembol = plan["sembol"]
        try:
            self.s.set_leverage(category="linear", symbol=sembol,
                                buyLeverage=str(A.KALDIRAC), sellLeverage=str(A.KALDIRAC))
        except Exception as e:
            if "110043" not in str(e):  # 110043 = kaldıraç zaten aynı
                return False, f"Kaldıraç ayarlanamadı: {e}"
        try:
            r = self.s.place_order(
                category="linear", symbol=sembol,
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
        self.meta[sembol] = {"risk_usd": plan["risk_usd"], "guven": plan["guven"],
                             "ilk_sl": plan["sl"], "en_iyi": plan["fiyat"], "acilis_ms": simdi_ms()}
        return True, f"Emir {r['result']['orderId']} | {self._stop_dogrula(plan)}"

    def _stop_dogrula(self, plan):
        """Stop'suz pozisyon kabul edilemez: emirden sonra SL gerçekten var mı kontrol edilir."""
        time.sleep(2)
        for deneme in range(3):
            p = self.pozisyonlar().get(plan["sembol"])
            if p and p["sl"]:
                return "SL doğrulandı"
            if p:
                try:
                    self.s.set_trading_stop(category="linear", symbol=plan["sembol"],
                                            stopLoss=sayi_metni(plan["sl"]), takeProfit=sayi_metni(plan["tp"]),
                                            slTriggerBy="LastPrice", tpslMode="Full", positionIdx=0)
                except Exception as e:
                    print(f"  UYARI: {plan['sembol']} SL kurulamadı ({e})")
            time.sleep(2)
        p = self.pozisyonlar().get(plan["sembol"])
        if p and not p["sl"]:
            ok, _ = self.kapat(plan["sembol"], plan["fiyat"])
            return "SL KURULAMADI → pozisyon kapatıldı" if ok else "SL KURULAMADI VE KAPATILAMADI — ELLE KONTROL ET"
        return "SL doğrulandı"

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
        return True, None  # İşlem kaydı borsanın closed-pnl verisinden gelir

    def gozcu(self, fiyatlar, kurallar):
        """Canlı fiyata göre borsadaki SL'yi yukarı taşır ve kapanan işlemleri toplar."""
        mesajlar = []
        for sembol, p in self.pozisyonlar().items():
            fiyat, meta = fiyatlar.get(sembol), self.meta.get(sembol)
            if not fiyat or not meta or not meta.get("ilk_sl"):
                continue
            long_ = p["yon"] == "LONG"
            meta["en_iyi"] = max(meta.get("en_iyi") or p["giris"], fiyat) if long_ \
                else min(meta.get("en_iyi") or p["giris"], fiyat)
            yeni = risk_kalkani.kilitli_sl(p["yon"], p["giris"], meta["ilk_sl"], p["sl"], meta["en_iyi"])
            if yeni is None:
                continue
            yeni = risk_kalkani.adima_yuvarla(yeni, kurallar[sembol]["tick"], ROUND_HALF_UP)
            # Fiyat kilit seviyesinin gerisine döndüyse borsa reddeder; mevcut SL korunur
            if yeni == p["sl"] or (yeni >= fiyat if long_ else yeni <= fiyat):
                continue
            try:
                self.s.set_trading_stop(category="linear", symbol=sembol, stopLoss=sayi_metni(yeni),
                                        slTriggerBy="LastPrice", tpslMode="Full", positionIdx=0)
                mesajlar.append(f"{sembol} SL {p['sl']:.6g} → {yeni:.6g}")
            except Exception as e:
                mesajlar.append(f"{sembol} SL taşınamadı: {e}")
        return self._kapananlar(), mesajlar

    def bosluk_tara(self, mumlar15):
        return self._kapananlar()

    def _kapananlar(self):
        """Son kontrolden beri borsada kapanan işlemler (SL, TP, AI KAPAT, elle kapatma)."""
        bas = max(self.durum["gercek_son_kontrol_ms"], simdi_ms() - 6 * 86_400_000)
        try:
            kayitlar = self.s.get_closed_pnl(category="linear", startTime=bas, limit=100)["result"]["list"]
        except Exception as e:
            print(f"  UYARI: kapanan işlemler alınamadı ({e})")
            return []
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
