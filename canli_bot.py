"""
=============================================================
  CANLI TRADING BOTU v6 — BB + MACD | Optimize Parametreler
  7/24 | 10x Kaldirac | Max 3 islem | %32 teminat/coin
  Her coin kendi BB, TP, SL, MACD parametresiyle calisir

  COINLER: BTC · XRP · SOL (ETH ve DOGE cikarildi)

  BTC: BB:0.15 TP:2.0% SL:3.0% MACD:5,13,8
  XRP: BB:0.15 TP:1.5% SL:3.5% MACD:12,26,9
  SOL: BB:0.15 TP:2.0% SL:3.5% MACD:5,13,8
=============================================================
"""
from pybit.unified_trading import HTTP
import pandas as pd
import time
import os
from datetime import datetime
import config
from indikatorler import *

QTY_PRECISION = {
    "BTCUSDT": 3,
    "XRPUSDT": 0,
    "SOLUSDT": 1,
}

class CanliBot:
    def __init__(self):
        os.makedirs(config.LOG_DIZINI, exist_ok=True)
        self.session = HTTP(
            demo=config.demo,
            api_key=config.API_KEY,
            api_secret=config.API_SECRET
        )
        self.son_sinyal_mum = {}
        self.tarama_sayaci  = 0

        print("=" * 60)
        print("  BOT v6 — BB+MACD | Optimize Parametreler")
        print("  BTC · XRP · SOL | 7/24 | Max 3 islem")
        print("  Her coin kendi TP/SL/MACD ile calisir")
        print("=" * 60)
        for coin, p in config.COIN_PARAMS.items():
            print(f"  {coin}: BB:{p['bb']} TP:{p['tp']*100:.1f}% SL:{p['sl']*100:.1f}% MACD:{p['macd']}")
        print("=" * 60)

    # ------------------------------------------------------------------
    # YARDIMCI
    # ------------------------------------------------------------------

    def bakiye_al(self):
        try:
            r = self.session.get_wallet_balance(accountType="UNIFIED", coin="USDT")
            return float(r['result']['list'][0]['coin'][0]['walletBalance'])
        except:
            return 0.0

    def veri_getir(self, symbol, interval, limit=250):
        try:
            r = self.session.get_kline(
                category="linear", symbol=symbol,
                interval=str(interval), limit=limit
            )
            df = pd.DataFrame(
                r['result']['list'],
                columns=['Time','Open','High','Low','Close','Vol','Turn']
            )
            df = df.iloc[::-1].reset_index(drop=True).astype(float)
            return df
        except:
            return None

    def acik_pozisyon_var_mi(self, symbol):
        try:
            r    = self.session.get_positions(category="linear", symbol=symbol)
            size = float(r['result']['list'][0]['size'])
            if size > 0:
                pnl  = float(r['result']['list'][0]['unrealisedPnl'])
                side = r['result']['list'][0]['side']
                return True, pnl, side
            return False, 0.0, None
        except:
            return True, 0.0, None

    def emir_gonder(self, symbol, yon, fiyat, neden):
        p       = config.COIN_PARAMS[symbol]
        bakiye  = self.bakiye_al()
        teminat = bakiye * config.TEMINAT_ORANI   # %32
        ham     = (teminat * config.KALDIRAC) / fiyat
        prec    = QTY_PRECISION.get(symbol, 2)
        miktar  = int(ham) if prec == 0 else round(ham, prec)

        if miktar <= 0:
            print(f"  [{symbol}] Bakiye yetersiz.")
            return

        try:
            self.session.set_leverage(
                category="linear", symbol=symbol,
                buyLeverage=str(config.KALDIRAC),
                sellLeverage=str(config.KALDIRAC)
            )
        except:
            pass

        # Her coin kendi TP/SL oranini kullanir
        tp_oran = p["tp"]
        sl_oran = p["sl"]

        if yon == "Buy":
            tp = round(fiyat * (1 + tp_oran), 6)
            sl = round(fiyat * (1 - sl_oran), 6)
        else:
            tp = round(fiyat * (1 - tp_oran), 6)
            sl = round(fiyat * (1 + sl_oran), 6)

        try:
            r = self.session.place_order(
                category="linear",
                symbol=symbol,
                side=yon,
                orderType="Market",
                qty=str(miktar),
                takeProfit=str(tp),
                stopLoss=str(sl),
                tpOrderType="Market",
                slOrderType="Market",
                tpslMode="Full",
                tpTriggerBy="LastPrice",
                slTriggerBy="LastPrice"
            )
            if r['retCode'] == 0:
                ts = datetime.now().strftime('%H:%M:%S')
                print(f"\n{'='*60}")
                print(f"  EMIR ACILDI [{ts}] — {symbol} {'LONG' if yon=='Buy' else 'SHORT'}")
                print(f"  Giris:{fiyat} | TP:{tp}(+{tp_oran*100:.1f}%) | SL:{sl}(-{sl_oran*100:.1f}%)")
                print(f"  {neden}")
                print(f"{'='*60}\n")
            else:
                print(f"  [{symbol}] Emir reddedildi: {r['retMsg']}")
        except Exception as e:
            print(f"  [{symbol}] Emir hatasi: {e}")

    # ------------------------------------------------------------------
    # STRATEJİ — Her coin kendi MACD ve BB parametresiyle
    # ------------------------------------------------------------------

    def strateji_hesapla(self, symbol, df15):
        if len(df15) < 60:
            return None, "", "Veri bekleniyor..."

        p = config.COIN_PARAMS[symbol]
        fast, slow, sig = p["macd"]

        # Aynı mumda tekrar sinyal verme
        son_mum_ts = int(df15['Time'].iloc[-2])
        if self.son_sinyal_mum.get(symbol) == son_mum_ts:
            return None, "", "Bu mum bekleniyor..."

        # 15m BB bolge — coin'in kendi BB esligi
        alt_bolge, ust_bolge, pctb = bb_bolge(
            df15['Close'], period=20, std_dev=2.0, esik=p["bb"]
        )

        # 15m MACD sinyal — coin'in kendi MACD parametresiyle
        long_giris, short_giris, h_sim, h_onc, h_evv, macd_durum = macd_sinyal(
            df15['Close'], fast, slow, sig
        )

        # Hacim
        hac_var = volume_spike(df15['Vol'], period=10, multiplier=p["hac"])

        # ── LONG ─────────────────────────────────────────────────────
        if alt_bolge and long_giris:
            skor = 2
            if hac_var: skor += 1

            neden = f"BB Alt({pctb}) + {macd_durum} + Hac:{'OK' if hac_var else 'yok'} | {skor}/3"
            self.son_sinyal_mum[symbol] = son_mum_ts
            return "Buy", f"{symbol} LONG {skor}/3", neden

        # ── SHORT ────────────────────────────────────────────────────
        if ust_bolge and short_giris:
            skor = 2
            if hac_var: skor += 1

            neden = f"BB Ust({pctb}) + {macd_durum} + Hac:{'OK' if hac_var else 'yok'} | {skor}/3"
            self.son_sinyal_mum[symbol] = son_mum_ts
            return "Sell", f"{symbol} SHORT {skor}/3", neden

        bolge = "ALT" if alt_bolge else ("UST" if ust_bolge else "ORTA")
        return None, "", f"BB:{bolge}({pctb}) | {macd_durum}({h_sim:.5f}) | Hac:{'OK' if hac_var else 'yok'}"

    # ------------------------------------------------------------------
    # ANA DÖNGÜ
    # ------------------------------------------------------------------

    def calistir(self):
        print("  Tarama basladi. Ctrl+C ile dur.\n")
        while True:
            try:
                pano       = []
                acik_sayac = 0

                for symbol in config.COIN_LISTESI:
                    acik, pnl, side = self.acik_pozisyon_var_mi(symbol)
                    if acik:
                        acik_sayac += 1
                        yon_str = "LONG" if side == "Buy" else "SHORT" if side == "Sell" else "?"
                        pano.append(f"  ISLEMDE [{symbol}] {yon_str} PnL:{pnl:+.2f}$ — TP/SL bekliyor")
                        continue

                    if acik_sayac >= config.MAX_ACIK_ISLEM:
                        pano.append(f"  [{symbol}] Bekleniyor (Max {config.MAX_ACIK_ISLEM} acik)")
                        continue

                    df15 = self.veri_getir(symbol, "15", 250)

                    if df15 is None:
                        pano.append(f"  [{symbol}] Veri alinamiyor")
                        continue

                    sinyal, neden, durum = self.strateji_hesapla(symbol, df15)
                    pano.append(f"  [{symbol}] {durum}")

                    if sinyal:
                        acik_k, _, mevcut_side = self.acik_pozisyon_var_mi(symbol)
                        if acik_k and mevcut_side:
                            if (mevcut_side == "Buy"  and sinyal == "Sell") or \
                               (mevcut_side == "Sell" and sinyal == "Buy"):
                                pano[-1] += " | TERS YON ENGELLENDI"
                                sinyal = None

                    if sinyal:
                        fiyat = float(df15['Close'].iloc[-2])
                        self.emir_gonder(symbol, sinyal, fiyat, neden)
                        acik_sayac += 1

                self.tarama_sayaci += 1
                if self.tarama_sayaci % 5 == 0:
                    print(f"\n  --- {datetime.now().strftime('%H:%M:%S')} ---")
                    for s in pano:
                        print(s)

                time.sleep(3)

            except KeyboardInterrupt:
                print("\n  Bot durduruldu.")
                break
            except Exception as e:
                print(f"  HATA: {e}")
                time.sleep(10)

if __name__ == "__main__":
    bot = CanliBot()
    bot.calistir()
