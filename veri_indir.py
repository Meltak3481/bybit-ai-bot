"""
Geçmiş mum verisini indirir ve diske önbellekler (backtest için).

Kullanım:  python3 veri_indir.py [gun]     (varsayılan 365)
Bybit tek istekte en fazla 1000 mum verir; geriye doğru sayfalanır.
"""
import json
import os
import sys
import time
from pybit.unified_trading import HTTP
import ai_ayarlar as A

DIZIN = "veri"
ARALIKLAR = {"15": 900_000, "60": 3_600_000, "240": 14_400_000}


def indir(session, sembol, aralik, gun):
    """Verilen gün kadar geçmişi, en eskiden yeniye sıralı liste olarak döndürür."""
    adim = ARALIKLAR[aralik]
    bitis = int(time.time() * 1000)
    baslangic = bitis - gun * 86_400_000
    tumu, imlec = [], bitis
    while imlec > baslangic:
        r = session.get_kline(category="linear", symbol=sembol, interval=aralik,
                              end=imlec, limit=1000)
        parca = r["result"]["list"]  # yeniden eskiye
        if not parca:
            break
        tumu.extend(parca)
        imlec = int(parca[-1][0]) - 1
        time.sleep(0.15)  # Borsanın hız limitine takılmamak için
    benzersiz = {int(m[0]): m for m in tumu if int(m[0]) >= baslangic}
    return [benzersiz[t] for t in sorted(benzersiz)]


def main():
    gun = int(sys.argv[1]) if len(sys.argv) > 1 else 365
    os.makedirs(DIZIN, exist_ok=True)
    session = HTTP(testnet=False)
    for sembol in A.COINLER:
        for aralik in ARALIKLAR:
            yol = os.path.join(DIZIN, f"{sembol}_{aralik}_{gun}g.json")
            if os.path.exists(yol):
                print(f"  {sembol} {aralik}dk: önbellekte")
                continue
            mumlar = indir(session, sembol, aralik, gun)
            with open(yol, "w") as f:
                json.dump(mumlar, f)
            ilk = time.strftime("%Y-%m-%d", time.gmtime(int(mumlar[0][0]) / 1000))
            print(f"  {sembol} {aralik}dk: {len(mumlar)} mum ({ilk} → bugün)")


if __name__ == "__main__":
    main()
