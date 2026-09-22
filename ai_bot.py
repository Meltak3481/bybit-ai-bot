"""
=============================================================
  AI TRADING BOTU — Yapay zeka karar verir, risk kalkanı denetler
  Varsayılan beyin: Google Gemini (ücretsiz), yedekli model zinciri

  Mod: AI_BOT_MOD ortam değişkeni (golge | demo | canli)
  Kullanım:
    python3 ai_bot.py                 → sürekli çalış
    python3 ai_bot.py --bir-kez       → tek analiz yap ve çık
    python3 ai_bot.py --istem-goster  → AI'a gidecek veriyi yazdır, API çağırma
  Acil fren: klasöre DURDUR adlı dosya koy → yeni giriş açılmaz
=============================================================
"""
import argparse
import json
import os
import sys
import threading
import time
import traceback
from datetime import datetime, timezone

from pybit.unified_trading import HTTP

import ai_ayarlar as A
import ai_beyin
import yerel_beyin
import ogrenme
import piyasa
import risk_kalkani
import strateji_kirilim
from borsa import GolgeBorsa, GercekBorsa, simdi_ms


def nabiz_bekcisi():
    """Nabız durursa süreç donmuş demektir; kendini kapatır, servis yeniden başlatır.

    Ağ kütüphanesi nadiren cevap beklerken kilitlenebiliyor; zaman aşımı bunu
    çoğunlukla önler ama garanti değildir. Bu bekçi son güvenlik ağıdır.
    """
    yol = os.path.join(A.LOG_DIZINI, f"nabiz_{A.MOD}.txt")
    while True:
        time.sleep(60)
        try:
            gecen = (time.time() - os.path.getmtime(yol)) / 60
        except OSError:
            continue
        if gecen > A.NABIZ_BEKCISI_DK:
            print(f"  BEKÇİ: nabız {gecen:.0f} dakikadır atmıyor, süreç yeniden başlatılıyor",
                  flush=True)
            os._exit(1)


def durum_yukle():
    if os.path.exists(A.DURUM_DOSYASI):
        with open(A.DURUM_DOSYASI, encoding="utf-8") as f:
            return json.load(f)
    return {"gun": None, "bekleme": {}, "son_islemler": []}


def durum_kaydet(durum):
    gecici = A.DURUM_DOSYASI + ".tmp"
    with open(gecici, "w", encoding="utf-8") as f:
        json.dump(durum, f, ensure_ascii=False, indent=1)
    os.replace(gecici, A.DURUM_DOSYASI)


def jsonl_ekle(yol, kayit):
    # Log dosyası çok büyürse arşivle; aylar sonra tek dosya devasa olmasın
    if os.path.exists(yol) and os.path.getsize(yol) > 50 * 1024 * 1024:
        os.replace(yol, f"{yol}.{datetime.now(timezone.utc):%Y%m%d}")
    with open(yol, "a", encoding="utf-8") as f:
        f.write(json.dumps(kayit, ensure_ascii=False) + "\n")


def zaman_metni():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def seans_bilgisi():
    t = datetime.now(timezone.utc)
    seanslar = []
    if 0 <= t.hour < 9:
        seanslar.append("Asya")
    if 7 <= t.hour < 16:
        seanslar.append("Londra")
    if 13 <= t.hour < 22:
        seanslar.append("New York")
    metin = " + ".join(seanslar) or "seanslar arası (düşük likidite)"
    if t.weekday() >= 5:
        metin += " | HAFTA SONU (düşük likidite, sahte kırılım riski yüksek)"
    dk_funding = (8 - t.hour % 8) * 60 - t.minute
    return f"{metin} | sonraki 8 saatlik funding'e {dk_funding} dk"


def guncel_fiyatlar(public, semboller):
    fiyatlar = {}
    for s in semboller:
        try:
            fiyatlar[s] = float(public.get_tickers(category="linear", symbol=s)["result"]["list"][0]["lastPrice"])
        except Exception:
            pass
    return fiyatlar


def nabiz_yaz(borsa, durum):
    """Botun yaşadığını dışarıdan görebilmek için son çalışma zamanı dosyaya yazılır."""
    try:
        detay = (f"bakiye {borsa.bakiye():.2f} USDT | açık pozisyon {len(borsa.pozisyonlar())} | "
                 f"bekleyen emir {len(borsa.bekleyenler())}")
    except Exception as e:  # Borsa geçici hata verse de nabız atmalı
        detay = f"borsa okunamadı ({str(e)[:60]})"
    with open(os.path.join(A.LOG_DIZINI, f"nabiz_{A.MOD}.txt"), "w", encoding="utf-8") as f:
        f.write(f"{zaman_metni()} | {detay} | gün PnL {durum.get('gun_pnl', 0):+.2f}\n")


def gun_kontrol(durum, bakiye):
    bugun = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if durum.get("gun") != bugun:
        durum.update(gun=bugun, gun_baslangic_bakiye=bakiye, gun_islem_sayisi=0, gun_pnl=0.0)


def kapananlari_isle(durum, kapananlar):
    for islem in kapananlar:
        durum["gun_pnl"] = durum.get("gun_pnl", 0.0) + islem["pnl_usdt"]
        if islem["pnl_usdt"] < 0:
            durum["bekleme"][islem["sembol"]] = simdi_ms() + A.SL_SONRASI_BEKLEME_DK * 60_000
        durum["son_islemler"] = (durum["son_islemler"] + [islem])[-20:]
        jsonl_ekle(A.ISLEM_LOGU, islem)
        print(f"  KAPANDI {islem['sembol']} {islem['yon']} {islem['sebep']} "
              f"PnL {islem['pnl_usdt']:+.2f} USDT ({islem['r']}R)")


def performans_ozeti(islemler):
    if not islemler:
        return "Henüz kapanan işlem yok."
    rler = [i["r"] for i in islemler if i["r"] is not None]
    kazanan = sum(i["pnl_usdt"] > 0 for i in islemler)
    seri, son_yon = 0, None
    for i in reversed(islemler):
        yon = i["pnl_usdt"] > 0
        if son_yon is None or yon == son_yon:
            seri, son_yon = seri + 1, yon
        else:
            break
    return (f"Son {len(islemler)} işlem: %{kazanan / len(islemler) * 100:.0f} kazanan, "
            f"ortalama {sum(rler) / len(rler) if rler else 0:+.2f}R, toplam {sum(rler):+.1f}R | "
            f"şu an {seri} {'kazanç' if son_yon else 'kayıp'} serisi")


def mesajlari_isle(durum, mesajlar):
    """Gözcü mesajlarını yazar; dolan limit emirler günlük işlem sayacına eklenir."""
    for mesaj in mesajlar:
        print(f"  {mesaj}")
        if "DOLDU" in mesaj:
            durum["gun_islem_sayisi"] = durum.get("gun_islem_sayisi", 0) + 1


def pozisyon_gorunumu(pozisyonlar, veriler):
    gorunum = []
    for sembol, p in pozisyonlar.items():
        fiyat = veriler[sembol]["fiyat"] if sembol in veriler else None
        yon = 1 if p["yon"] == "LONG" else -1
        kayit = {"sembol": sembol, "yon": p["yon"], "giris": piyasa.yuv(p["giris"]),
                 "stop_loss": piyasa.yuv(p["sl"]), "take_profit": p["tp"]}
        if p.get("ilk_sl") and p["sl"] != p["ilk_sl"]:
            kayit["kar_kilitli"] = True
        if fiyat:
            kayit["anlik_degisim_yuzde"] = round((fiyat / p["giris"] - 1) * 100 * yon, 2)
            if p.get("risk_usd"):
                kayit["anlik_r"] = round((fiyat - p["giris"]) * yon * p["miktar"] / p["risk_usd"], 2)
        if p.get("acilis_ms"):
            kayit["sure_dk"] = (simdi_ms() - p["acilis_ms"]) // 60000
        gorunum.append(kayit)
    return gorunum


def bekleyen_gorunumu(bekleyenler, veriler):
    return [{"sembol": s, "yon": e["yon"], "limit_fiyat": piyasa.yuv(e["fiyat"]),
             "stop_loss": e["sl"], "take_profit": e["tp"],
             "uzaklik_yuzde": round((veriler[s]["fiyat"] / e["fiyat"] - 1) * 100, 2) if s in veriler else None,
             "bekleme_dk": (simdi_ms() - e["olusturma_ms"]) // 60000}
            for s, e in bekleyenler.items()]


def istem_olustur(veriler, pozisyonlar, bekleyenler, durum, bakiye, engel):
    redler = durum.get("son_redler") or []
    son = [{k: i[k] for k in ("sembol", "yon", "r", "sebep", "guven", "sure_dk")}
           for i in durum["son_islemler"][-10:]]
    bolumler = [
        f"Zaman: {zaman_metni()} | Seans: {seans_bilgisi()}",
        f"Bakiye: {bakiye:.2f} USDT (zirve {durum.get('zirve_bakiye', bakiye):.2f}) | Bugün: "
        f"{durum['gun_islem_sayisi']} işlem, gerçekleşen PnL {durum['gun_pnl']:+.2f} USDT",
        f"Performansın: {performans_ozeti(durum['son_islemler'])}",
        f"Yeni giriş: {'KAPALI — ' + engel + ' (yalnızca TUT/KAPAT/BEKLE anlamlı)' if engel else 'açık'}",
        ("Geçen turda risk kalkanının REDDETTİĞİ kararların sebepleri (aynı hatayı tekrarlama; "
         "kurulumu kurallara uyacak şekilde düzelt ya da BEKLE de):\n" + json.dumps(redler, ensure_ascii=False))
        if redler else "Geçen turda reddedilen karar yok.",
        "Açık pozisyonlar:\n" + json.dumps(pozisyon_gorunumu(pozisyonlar, veriler), ensure_ascii=False),
        "Bekleyen limit emirler:\n" + json.dumps(bekleyen_gorunumu(bekleyenler, veriler), ensure_ascii=False),
        "Son kapanan işlemler (eskiden yeniye):\n" + (json.dumps(son, ensure_ascii=False) if son else "yok"),
        "Piyasa verisi:\n" + "\n".join(json.dumps(v, ensure_ascii=False, separators=(",", ":"))
                                       for v in veriler.values()),
    ]
    return "\n\n".join(bolumler)


def dongu(public, borsa, kurallar, durum, istem_goster=False):
    print(f"\n{'=' * 64}\n  {zaman_metni()} | mod: {A.MOD}")

    veriler, mumlar15 = {}, {}
    for sembol in A.COINLER:
        # Borsa geçici hız limiti verebiliyor; bir kez bekleyip tekrar denenir
        for deneme in range(2):
            try:
                veriler[sembol], mumlar15[sembol] = piyasa.coin_verisi(public, sembol)
                break
            except Exception as e:
                if deneme:
                    print(f"  [{sembol}] veri alınamadı: {e}")
                else:
                    time.sleep(3)
    if not veriler:
        print("  Hiç veri yok, döngü atlandı.")
        return

    gun_kontrol(durum, borsa.bakiye())
    kapananlari_isle(durum, borsa.bosluk_tara(mumlar15))
    fiyatlar = {s: v["fiyat"] for s, v in veriler.items()}
    kapananlar, mesajlar = borsa.gozcu(fiyatlar, kurallar)
    kapananlari_isle(durum, kapananlar)
    mesajlari_isle(durum, mesajlar)
    mesajlari_isle(durum, borsa.funding_isle(
        fiyatlar, {s: (v["turev"] or {}).get("funding_yuzde") for s, v in veriler.items()}))
    # İz süren stop: kırılım stratejisinde çıkışı bu belirler
    if A.STRATEJI == "kirilim":
        for sembol, p in list(borsa.pozisyonlar().items()):
            if sembol not in veriler or not p.get("sl"):
                continue
            yeni = strateji_kirilim.iz_suren_stop(p, veriler[sembol])
            if yeni:
                _, mesaj = borsa.stop_tasi(sembol, yeni, kurallar[sembol])
                if mesaj:
                    print(f"  İZ SÜREN STOP: {mesaj}")
    # Süresi dolmuş bekleme kayıtları birikmesin
    durum["bekleme"] = {k: v for k, v in durum["bekleme"].items() if v > simdi_ms()}
    # Öğrenme: kapanan işlemlerden kurulum performansı ve risk çarpanı
    gecmis = ogrenme.gecmis_yukle(A.ISLEM_LOGU)
    durum["kurulum_istatistigi"] = ogrenme.istatistik(gecmis)
    durum["risk_carpani"], carpan_notu = ogrenme.risk_carpani(gecmis)
    print("  " + ogrenme.ozet(durum["kurulum_istatistigi"], carpan_notu))

    bakiye = borsa.bakiye()
    durum["son_bakiye"] = bakiye
    durum["zirve_bakiye"] = max(durum.get("zirve_bakiye") or bakiye, bakiye)
    # Erken analiz tetiklemesi için referans: bu andaki fiyat ve oynaklık
    durum["son_analiz"] = {s: {"fiyat": v["fiyat"], "atr_yuzde": v["15dk"]["atr_yuzde"]} for s, v in veriler.items()}
    durum["son_analiz_ts"] = time.time()
    pozisyonlar, bekleyenler = borsa.pozisyonlar(), borsa.bekleyenler()
    mesgul = dict(pozisyonlar, **bekleyenler)  # Bekleyen emir de pozisyon yeri tutar
    engel = risk_kalkani.genel_giris_engeli(durum, mesgul)
    istem = istem_olustur(veriler, pozisyonlar, bekleyenler, durum, bakiye, engel)

    if istem_goster:
        print(ai_beyin.SISTEM)
        print("-" * 64)
        print(istem)
        return

    if A.STRATEJI == "kirilim":
        cikti, kullanim = strateji_kirilim.karar_al(veriler, pozisyonlar, durum)
    elif A.BEYIN == "yerel":
        cikti, kullanim = yerel_beyin.karar_al(veriler, pozisyonlar, durum)
    else:
        try:
            cikti, kullanim = ai_beyin.karar_al(istem)
        except ai_beyin.AIHatasi as e:
            # Model cevap vermediyse tur boş geçmesin: kural motoru devralır
            print(f"  AI yanıt vermedi ({e}) → yerel kural motoru devraldı")
            cikti, kullanim = yerel_beyin.karar_al(veriler, pozisyonlar, durum)
            kullanim["ai_hatasi"] = str(e)[:200]

    print(f"  Beyin: {kullanim['saglayici']}/{kullanim['model']}")
    print(f"  Özet: {cikti['piyasa_ozeti']}")
    sonuclar = []
    # Yüksek güvenli girişler sınırlı pozisyon hakkını önce kullanır
    for karar in sorted(cikti["kararlar"], key=lambda k: -k["guven"]):
        sembol, eylem = karar["sembol"], karar["eylem"]
        sonuc = {"sembol": sembol, "eylem": eylem, "uygulandi": False}
        if sembol not in veriler:
            sonuc["not"] = "Bu coinin verisi yoktu"
        elif eylem in ("LONG", "SHORT") and not kullanim.get("yeni_giris", True):
            sonuc["not"] = f"Yedek model ({kullanim['model']}) yeni işlem açamaz"
        elif eylem in ("LONG", "SHORT"):
            # Analiz sırasında fiyat kaçmış olabilir; emir öncesi güncel fiyatla doğrulanır
            taze = guncel_fiyatlar(public, [sembol]).get(sembol, veriler[sembol]["fiyat"])
            sapma = abs(taze - veriler[sembol]["fiyat"])
            if sapma > 0.3 * abs(veriler[sembol]["fiyat"] - float(karar["stop_loss"] or 0)):
                sonuc["not"] = f"Fiyat analizden beri kaçtı ({veriler[sembol]['fiyat']:.6g} → {taze:.6g})"
                sonuclar.append(sonuc)
                print(f"  [{sembol}] {eylem:5} | {sonuc['not']}")
                continue
            if sembol in bekleyenler:  # Yeni karar eskisinin yerini alır
                _, mesaj = borsa.iptal(sembol, "AI emri yeniledi")
                print(f"  {mesaj}")
                mesgul.pop(sembol, None)
            plan, sebep = risk_kalkani.giris_denetle(
                karar, taze, veriler[sembol]["15dk"]["atr"], kurallar[sembol],
                durum, bakiye, mesgul, simdi_ms())
            if plan:
                ok, mesaj = borsa.ac(plan)
                sonuc.update({"uygulandi": ok, "plan": plan, "not": mesaj})
                if ok and plan["tip"] == "PIYASA":
                    durum["gun_islem_sayisi"] += 1
                pozisyonlar, bekleyenler = borsa.pozisyonlar(), borsa.bekleyenler()
                mesgul = dict(pozisyonlar, **bekleyenler)
            else:
                sonuc["not"] = sebep
        elif eylem == "KAPAT":
            if sembol in pozisyonlar:
                ok, islem = borsa.kapat(sembol, veriler[sembol]["fiyat"])
                sonuc["uygulandi"] = ok
                if ok and isinstance(islem, dict):
                    kapananlari_isle(durum, [islem])
                elif not ok:
                    sonuc["not"] = islem
                pozisyonlar = borsa.pozisyonlar()
            else:
                sonuc["not"] = "Kapatılacak pozisyon yok"
        if eylem in ("BEKLE", "KAPAT") and sembol in borsa.bekleyenler():
            # Kurulum artık geçerli değilse bekleyen emir de durmamalı
            _, mesaj = borsa.iptal(sembol, f"AI kararı: {eylem}")
            print(f"  {mesaj}")
            mesgul.pop(sembol, None)
        sonuclar.append(sonuc)

        etiket = "UYGULANDI" if sonuc["uygulandi"] else (sonuc.get("not") or "-")
        print(f"  [{sembol}] {eylem:5} güven {karar['guven']:3} | {karar['rejim']} | {etiket}")
        print(f"      {karar['gerekce']}")

    durum["son_redler"] = [{"sembol": s["sembol"], "eylem": s["eylem"], "red_sebebi": s.get("not")}
                           for s in sonuclar
                           if s["eylem"] in ("LONG", "SHORT") and not s["uygulandi"] and s.get("not")]
    print(f"  Bakiye {borsa.bakiye():.2f} USDT | açık {len(borsa.pozisyonlar())} | "
          f"bekleyen emir {len(borsa.bekleyenler())}")
    jsonl_ekle(A.KARAR_LOGU, {"zaman": zaman_metni(), "istem": istem, "ai": cikti,
                              "sonuclar": sonuclar, "kullanim": kullanim})


def sonraki_analiz_zamani():
    aralik = A.ANALIZ_ARALIGI_DK * 60
    return (time.time() // aralik + 1) * aralik + 5  # mum kapanışından 5 sn sonra


def gozcu_turu(public, borsa, kurallar, durum):
    """Analizler arasında dakikada bir çalışır: SL/TP, kâr kilidi ve erken analiz tetiği."""
    fiyatlar = guncel_fiyatlar(public, A.COINLER)
    kapananlar, mesajlar = borsa.gozcu(fiyatlar, kurallar)
    kapananlari_isle(durum, kapananlar)
    mesajlari_isle(durum, mesajlar)
    nabiz_yaz(borsa, durum)

    if time.time() - durum.get("son_erken_analiz", 0) < A.ERKEN_ANALIZ_MIN_ARA_DK * 60:
        return None
    if kapananlar:
        return f"{kapananlar[0]['sembol']} pozisyonu kapandı"
    for sembol, fiyat in fiyatlar.items():
        ref = (durum.get("son_analiz") or {}).get(sembol)
        if not ref or not ref.get("atr_yuzde"):
            continue
        hareket = abs(fiyat / ref["fiyat"] - 1) * 100
        if hareket >= ref["atr_yuzde"] * A.ERKEN_ANALIZ_ATR_KATI:
            return f"{sembol} son analizden beri %{hareket:.2f} hareket etti"
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bir-kez", action="store_true")
    ap.add_argument("--istem-goster", action="store_true")
    args = ap.parse_args()

    if A.MOD not in ("golge", "demo", "canli"):
        sys.exit(f"Geçersiz AI_BOT_MOD: {A.MOD}")
    if A.MOD == "canli" and os.environ.get("AI_BOT_CANLI_ONAY") != "EVET":
        sys.exit("Canlı mod gerçek para kullanır. Başlatmak için AI_BOT_CANLI_ONAY=EVET tanımla.")

    os.makedirs(A.LOG_DIZINI, exist_ok=True)
    public = HTTP(testnet=False, timeout=A.BORSA_ZAMAN_ASIMI_SN)  # Piyasa verisi her modda gerçek piyasadan
    kurallar = piyasa.borsa_kurallari(public, A.COINLER)
    durum = durum_yukle()
    borsa = GolgeBorsa(durum) if A.MOD == "golge" else GercekBorsa(durum)

    if args.istem_goster:
        dongu(public, borsa, kurallar, durum, istem_goster=True)
        return

    threading.Thread(target=nabiz_bekcisi, daemon=True).start()
    print(f"Bot başladı | mod {A.MOD} | beyin {A.BEYIN} | coinler {', '.join(A.COINLER)} | "
          f"analiz her {A.ANALIZ_ARALIGI_DK} dk | gözcü her {A.GOZCU_ARALIGI_SN} sn")
    if A.BEYIN != "yerel":
        ai_beyin.baslangic_kontrolu()
    while True:
        try:
            dongu(public, borsa, kurallar, durum)
            durum_kaydet(durum)
        except KeyboardInterrupt:
            break
        except Exception:
            traceback.print_exc()
        if args.bir_kez:
            break
        try:
            sonraki = sonraki_analiz_zamani()
            while time.time() < sonraki:
                time.sleep(max(1, min(A.GOZCU_ARALIGI_SN, sonraki - time.time())))
                try:
                    tetik = gozcu_turu(public, borsa, kurallar, durum)
                    durum_kaydet(durum)
                except Exception:
                    traceback.print_exc()
                    tetik = None
                if tetik:
                    print(f"\n  ERKEN ANALİZ: {tetik}")
                    durum["son_erken_analiz"] = time.time()
                    break
        except KeyboardInterrupt:
            break
    durum_kaydet(durum)
    print("Bot durduruldu.")


if __name__ == "__main__":
    main()
