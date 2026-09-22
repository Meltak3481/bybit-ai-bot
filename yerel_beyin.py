"""
Yerel beyin — dış API'ye ihtiyaç duymayan karar motoru.

kurulumlar.py piyasada hangi kurulumun oluştuğunu tespit eder; burası o
kurulumlardan işlem kararı üretir: yön, limit fiyat, stop, hedef ve güven.
Çıktı, AI beyniyle birebir aynı biçimdedir, dolayısıyla risk kalkanı ve
emir katmanı hiçbir şeyin değiştiğini fark etmez.

Karar mantığı (bir trader'ın sırayla sorduğu sorular):
  1. Bu coinde pozisyon var mı?      → tez bozulduysa KAPAT, yoksa TUT
  2. Kod bir kurulum gördü mü?       → görmediyse BEKLE
  3. Kurulum bağlamla uyumlu mu?     → kalabalık taraf, BTC yönü, seans
  4. Stop nereye, hedef nereye?      → yapıya göre, kurallara uyuyor mu
  5. Ödül/risk yeterli mi?           → değilse BEKLE
"""
from datetime import datetime, timezone
import ai_ayarlar as A
import ogrenme

# Güven skoru: kurulumun kendi gücünden başlar, bağlam puanlarıyla düzeltilir
CEZA_KALABALIK = 15   # Kalabalık taraf kurulumun tersini destekliyorsa
CEZA_BTC_TERS = 10    # Altcoin, BTC'nin ana yönüne ters gidiyorsa
CEZA_HAFTA_SONU = 5   # Düşük likidite, sahte hareket riski
CEZA_KAYIP_SERISI = 10  # Son işlemler kötüyse seçicilik artar
ODUL_HACIM = 5        # Son mum hacmi ortalamanın üstündeyse


def _bos_karar(sembol, o, gerekce):
    return {"sembol": sembol, "rejim": o.get("rejim", "belirsiz"), "eylem": "BEKLE",
            "giris_tipi": "LIMIT", "limit_fiyat": 0, "guven": 0,
            "stop_loss": 0, "take_profit": 0, "gerekce": gerekce,
            "gecersiz_kilan": "Kurulum oluşursa yeniden değerlendirilecek."}


def _pozisyon_karari(sembol, p, o):
    """Açık pozisyon: tez bozulduysa KAPAT, aksi hâlde TUT (stop zaten borsada)."""
    rejim, d1 = o.get("rejim"), o["1s"]
    long_ = p["yon"] == "LONG"
    ema50 = d1.get("ema50")
    ters_rejim = (rejim == "dusus_trendi") if long_ else (rejim == "yukselis_trendi")
    yapi_kirildi = ema50 and ((o["fiyat"] < ema50) if long_ else (o["fiyat"] > ema50))
    ortak = {"sembol": sembol, "rejim": rejim or "belirsiz", "giris_tipi": "LIMIT",
             "limit_fiyat": 0, "stop_loss": 0, "take_profit": 0}
    if A.TEZ_BOZULDU_KAPAT and ters_rejim and yapi_kirildi:
        return dict(ortak, eylem="KAPAT", guven=70,
                    gerekce=f"Rejim {rejim} yönüne döndü ve fiyat 1s EMA50'nin ({ema50}) ters "
                            f"tarafında kapandı; giriş tezi bozuldu.",
                    gecersiz_kilan="Fiyat EMA50'yi geri kazanırsa kurulum tekrar geçerli olur.")
    return dict(ortak, eylem="TUT", guven=60,
                gerekce=f"Tez korunuyor (rejim {rejim}). Stop ve hedef borsada tanımlı, "
                        f"normal dalgalanmada pozisyona dokunulmaz.",
                gecersiz_kilan="Rejim tersine döner ve fiyat 1s EMA50'nin ötesine geçerse kapatılır.")


def _baglam_puani(sembol, aday, veriler, durum, ist):
    """Kurulumun gücünü bağlama ve geçmiş performansa göre düzelt."""
    o = veriler[sembol]
    puan, notlar = aday["guc"], []

    # Öğrenilen performans: bu kurulum geçmişte ne yaptı?
    duzeltme, notu = ogrenme.guven_duzeltmesi(aday["ad"], ist)
    if duzeltme:
        puan += duzeltme
        notlar.append(notu)

    uyari = next((k for k in o["kurulumlar"]
                  if isinstance(k, dict) and k["ad"] == "kalabalik_uyari"), None)
    if uyari and uyari["yon"] != aday["yon"]:
        puan -= CEZA_KALABALIK
        notlar.append(f"kalabalık taraf ters (-{CEZA_KALABALIK})")

    btc = veriler.get("BTCUSDT")
    if btc and sembol != "BTCUSDT" and btc.get("rejim") in ("yukselis_trendi", "dusus_trendi"):
        btc_yon = "LONG" if btc["rejim"] == "yukselis_trendi" else "SHORT"
        if btc_yon != aday["yon"]:
            puan -= CEZA_BTC_TERS
            notlar.append(f"BTC {btc['rejim']} yönünde, kurulum ters (-{CEZA_BTC_TERS})")

    if datetime.now(timezone.utc).weekday() >= 5:
        puan -= CEZA_HAFTA_SONU
        notlar.append(f"hafta sonu düşük likidite (-{CEZA_HAFTA_SONU})")

    son = durum.get("son_islemler") or []
    if len(son) >= 3 and all(i["pnl_usdt"] < 0 for i in son[-3:]):
        puan -= CEZA_KAYIP_SERISI
        notlar.append(f"son 3 işlem zararla kapandı, seçicilik artırıldı (-{CEZA_KAYIP_SERISI})")

    hacim = o["15dk"].get("hacim_orani") or 0
    if hacim >= 1.2:
        puan += ODUL_HACIM
        notlar.append(f"hacim teyidi {hacim}x (+{ODUL_HACIM})")

    return max(0, min(100, puan)), notlar


def _seviyeleri_kur(aday, o):
    """Limit fiyat, stop ve hedefi kurallara uyacak şekilde yerleştirir."""
    fiyat, long_ = o["fiyat"], aday["yon"] == "LONG"
    atr15 = o["15dk"].get("atr") or 0
    yon = 1 if long_ else -1

    # Limit her zaman fiyatın iyi tarafında olmalı (maker kalmak için)
    capa = aday["giris_capa"] or fiyat
    limit = min(capa, fiyat - 0.1 * atr15) if long_ else max(capa, fiyat + 0.1 * atr15)

    sl = aday["sl_capa"]
    if not sl or (sl >= limit if long_ else sl <= limit):
        return None, "Stop seviyesi yapıya göre kurulamadı"
    sl_yuzde = abs(limit - sl) / limit * 100
    if sl_yuzde > A.MAX_SL_YUZDE:
        return None, f"Stop mesafesi %{sl_yuzde:.2f} ile izin verilenin üstünde"
    if sl_yuzde < A.MIN_SL_YUZDE:  # Çok dar stop gürültüye takılır, minimuma aç
        sl = limit - yon * limit * A.MIN_SL_YUZDE / 100

    maliyet = limit * (A.KOMISYON_MAKER_YUZDE + A.KOMISYON_TAKER_YUZDE + A.KAYMA_YUZDE) / 100
    risk = abs(limit - sl)
    sev = o["seviyeler"]
    hedefler = [aday["tp_capa"], sev["yuksek_24s"] if long_ else sev["dusuk_24s"],
                sev["yuksek_7g"] if long_ else sev["dusuk_7g"]]
    for tp in hedefler:
        if not tp or (tp <= limit if long_ else tp >= limit):
            continue
        if (abs(tp - limit) - maliyet) / (risk + maliyet) >= A.MIN_RR:
            return {"limit": limit, "sl": sl, "tp": tp}, None
    return None, "Yapıdaki hedefler ödül/risk şartını karşılamıyor"


def _giris_karari(sembol, veriler, durum):
    o = veriler[sembol]
    kurulumlar = o.get("kurulumlar")
    if not isinstance(kurulumlar, list):
        return _bos_karar(sembol, o, f"{o.get('rejim')} rejiminde tanımlı bir kurulum oluşmadı.")

    adaylar = [k for k in kurulumlar if k["ad"] != "kalabalik_uyari"]
    if not adaylar:
        uyari = kurulumlar[0]["aciklama"] if kurulumlar else ""
        return _bos_karar(sembol, o, f"İşleme değer kurulum yok. {uyari}".strip())

    ist = durum.get("kurulum_istatistigi") or {}
    en_iyi, en_puan, en_notlar = None, -1, []
    for aday in adaylar:
        kapali, sebep = ogrenme.kapali_mi(aday["ad"], ist, durum)
        if kapali:
            continue  # Öğrenilen: bu kurulum bu piyasada kaybettiriyor
        puan, notlar = _baglam_puani(sembol, aday, veriler, durum, ist)
        if sebep:
            notlar.append(sebep)
        if puan > en_puan:
            en_iyi, en_puan, en_notlar = aday, puan, notlar

    if en_iyi is None:
        kapalilar = [ogrenme.kapali_mi(a["ad"], ist, durum)[1] for a in adaylar]
        return _bos_karar(sembol, o, "Kurulum var ama öğrenilen performansı kötü olduğu için "
                                     f"kapalı. {next((k for k in kapalilar if k), '')}")

    if en_puan < A.MIN_GUVEN:
        return _bos_karar(sembol, o, f"{en_iyi['ad']} kurulumu var ama bağlam puanı {en_puan} "
                                     f"({', '.join(en_notlar) or 'düzeltme yok'}); eşik {A.MIN_GUVEN}.")

    seviye, hata = _seviyeleri_kur(en_iyi, o)
    if not seviye:
        return _bos_karar(sembol, o, f"{en_iyi['ad']} kurulumu geçerli ama {hata.lower()}.")

    return {
        "sembol": sembol, "rejim": o["rejim"], "eylem": en_iyi["yon"], "kurulum": en_iyi["ad"],
        "giris_tipi": "LIMIT", "limit_fiyat": seviye["limit"], "guven": en_puan,
        "stop_loss": seviye["sl"], "take_profit": seviye["tp"],
        "gerekce": f"{en_iyi['ad']}: {en_iyi['aciklama']} "
                   f"Bağlam: {', '.join(en_notlar) if en_notlar else 'düzeltme yok'}.",
        "gecersiz_kilan": f"Fiyat {seviye['sl']:.6g} seviyesini görürse kurulum geçersizdir; "
                          f"emir {A.EMIR_GECERLILIK_DK} dk dolmazsa iptal edilir.",
    }


def karar_al(veriler, pozisyonlar, durum):
    """AI beyniyle aynı biçimde (cikti, kullanim) döndürür."""
    kararlar = []
    for sembol, o in veriler.items():
        if sembol in pozisyonlar:
            kararlar.append(_pozisyon_karari(sembol, pozisyonlar[sembol], o))
        else:
            kararlar.append(_giris_karari(sembol, veriler, durum))

    rejimler = ", ".join(f"{s}: {o.get('rejim')}" for s, o in veriler.items())
    giren = [k["sembol"] for k in kararlar if k["eylem"] in ("LONG", "SHORT")]
    ozet = f"Rejimler → {rejimler}. " + (
        f"Kurulum bulunan ve şartları sağlayan: {', '.join(giren)}." if giren
        else "Hiçbir coinde kurallara uyan kurulum yok; bekleniyor.")
    return {"piyasa_ozeti": ozet, "kararlar": kararlar}, {
        "saglayici": "yerel", "model": "kural-motoru", "yeni_giris": True,
        "girdi_token": 0, "cikti_token": 0}
