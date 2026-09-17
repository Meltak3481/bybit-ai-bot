"""
AI botunun performans raporu.
  python3 ai_rapor.py            → AI_BOT_MOD'daki mod (varsayılan golge)
  AI_BOT_MOD=demo python3 ai_rapor.py
"""
import json
import os
from collections import Counter, defaultdict
import ai_ayarlar as A


def oku(yol):
    if not os.path.exists(yol):
        return []
    with open(yol, encoding="utf-8") as f:
        return [json.loads(s) for s in f if s.strip()]


def main():
    kararlar, islemler = oku(A.KARAR_LOGU), oku(A.ISLEM_LOGU)
    print(f"\n=== AI BOT RAPORU — mod: {A.MOD} ===\n")

    basarili = [k for k in kararlar if "ai" in k]
    print(f"Analiz döngüsü : {len(kararlar)} ({len(kararlar) - len(basarili)} hatalı / AI yanıt vermedi)")
    if basarili:
        beyinler = Counter(f"{k['kullanim']['saglayici']}/{k['kullanim']['model']}" for k in basarili)
        print(f"Kullanılan AI  : {dict(beyinler)}")
        eylemler = Counter(k["eylem"] for d in basarili for k in d["ai"]["kararlar"])
        print(f"Kararlar       : {dict(eylemler)}")
        tipler = Counter(k.get("giris_tipi", "?") for d in basarili for k in d["ai"]["kararlar"]
                         if k["eylem"] in ("LONG", "SHORT"))
        if tipler:
            print(f"Giriş emri tipi: {dict(tipler)}")
        girisler = [s for d in basarili for s in d["sonuclar"] if s["eylem"] in ("LONG", "SHORT")]
        red = Counter(s.get("not", "").split(" (")[0] for s in girisler if not s["uygulandi"])
        print(f"Giriş önerisi  : {len(girisler)}, uygulanan {sum(s['uygulandi'] for s in girisler)}")
        for sebep, n in red.most_common(5):
            print(f"   red: {sebep} × {n}")

    if not islemler:
        print("\nHenüz kapanan işlem yok.")
        return

    pnl = [i["pnl_usdt"] for i in islemler]
    rler = [i["r"] for i in islemler if i["r"] is not None]
    kazanan = sum(p > 0 for p in pnl)
    kum, tepe, max_dd = 0.0, 0.0, 0.0
    for p in pnl:
        kum += p
        tepe = max(tepe, kum)
        max_dd = max(max_dd, tepe - kum)

    print(f"\nKapanan işlem  : {len(islemler)} | kazanan %{kazanan / len(islemler) * 100:.0f}")
    print(f"Toplam PnL     : {sum(pnl):+.2f} USDT | max düşüş {max_dd:.2f} USDT")
    if rler:
        print(f"Ortalama R     : {sum(rler) / len(rler):+.2f} (pozitif = beklenti pozitif)")
    print(f"Kapanış sebebi : {dict(Counter(i['sebep'] for i in islemler))}")
    print(f"Giriş tipi     : {dict(Counter(i.get('tip') or '?' for i in islemler))}")

    print("\nCoin bazında:")
    grup = defaultdict(list)
    for i in islemler:
        grup[i["sembol"]].append(i)
    for s, g in sorted(grup.items()):
        print(f"  {s:8} {len(g):3} işlem | %{sum(i['pnl_usdt'] > 0 for i in g) / len(g) * 100:3.0f} kazanç | "
              f"{sum(i['pnl_usdt'] for i in g):+8.2f} USDT")

    print("\nGüven kalibrasyonu (yüksek güven gerçekten daha iyi mi?):")
    for alt, ust in ((0, 70), (70, 80), (80, 101)):
        g = [i for i in islemler if i.get("guven") is not None and alt <= i["guven"] < ust]
        if g:
            r = [i["r"] for i in g if i["r"] is not None]
            print(f"  güven {alt:3}-{min(ust, 100):3}: {len(g):3} işlem | "
                  f"%{sum(i['pnl_usdt'] > 0 for i in g) / len(g) * 100:3.0f} kazanç | "
                  f"ort R {sum(r) / len(r) if r else 0:+.2f}")


if __name__ == "__main__":
    main()
