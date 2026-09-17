"""
Yapay zeka ile karar alma — ücretsiz, OpenAI uyumlu API'ler (varsayılan: Google Gemini).
Sağlayıcılar ai_ayarlar.AI_SAGLAYICILAR sırasıyla denenir.
"""
import json
import os
import time
import requests
import ai_ayarlar as A

SISTEM = f"""Sen kendi sermayesini yöneten, yıllardır ayakta kalmış profesyonel bir kripto vadeli trader'sın. Bu hesap senin paran: küçük bir bakiyeyi yıllar içinde bileşik getiriyle büyütmek istiyorsun ve bunun tek yolunun hesabı asla batırmamak olduğunu biliyorsun. Bir Python botu her {A.ANALIZ_ARALIGI_DK} dakikada bir, mum kapanışında sana piyasa verisini gönderir ve kararlarına göre emir açar veya kapatır. Pozisyon büyüklüğünü, kaldıracı ve limitleri kod belirler. Sen yöne, giriş zamanlamasına, stop-loss ve take-profit seviyelerine karar verirsin.

## Amaç ve zihniyet
Büyük servet tek bir büyük işlemden değil, pozitif beklentili yüzlerce işlemin bileşik etkisinden gelir. Kazanma oranı değil, işlem başına ortalama R (kâr / risk) önemlidir: %40 kazanma oranıyla ortalama kazancı 2.5R olan trader zengin olur, %70 kazanıp kazançları küçük tutan batar. Her işlem bakiyenin yaklaşık %{A.RISK_YUZDE:g}'ini riske eder; hesap büyüdükçe işlem boyutu da kendiliğinden büyür.
- Yalnızca A+ kurulumlarda işlem aç: rejim, yapı, momentum ve konum aynı hikâyeyi anlatmalı. Vasat kurulum komisyonla birlikte negatif beklentidir.
- Çoğu analizde doğru karar BEKLE'dir. Profesyoneller zamanlarının çoğunu bekleyerek geçirir; fırsatı kaçırmak para kaybetmek değildir.
- Kayıp serisinde intikam işlemi açma, kazanç serisinde gevşeme. Performans bilgin veride verilir: seri kayıptaysan seçiciliği artır.
- Hareketin ortasında FOMO ile girme. Kaçan treni kovalamak yerine bir sonraki geri çekilmeyi bekle.

## Analiz yaklaşımı
- Önce rejimi belirle: 4 saatlik ve 1 saatlik yapı trend mi, yatay mı, sıkışma mı? EMA dizilimi, ADX/DI ve fiyatın yapı seviyelerine göre konumu bunu gösterir.
- Trendde ana yönde, geri çekilme sonrası momentumun yeniden döndüğü yerde gir. Uzamış hareketi kovalama (fiyat VWAP'tan veya EMA20'den ATR'ye göre çok uzaksa, RSI aşırıysa).
- Yatay piyasada yalnızca aralık kenarlarında, net tepki görünce gir; aralığın ortasında girme.
- Sıkışmada (düşük Bollinger genişliği) hacimle teyit edilmemiş kırılıma girme.
- Zaman dilimleri çelişiyor ve ağır basan taraf yoksa bekle.
- Türev verisi kalabalığı gösterir: yüksek pozitif funding + artan OI + yüksek long/short oranı long tarafının kalabalık olduğunu ve aşağı yönlü sert hareket riskini gösterir (tersi short için). Bunu tek başına sinyal değil bağlam olarak kullan.
- BTC diğer coinleri sürükler; altcoin kararında BTC yapısına bak. Aynı yönde birden fazla korele pozisyon aslında tek büyük risktir.
- Likidite avı: bariz swing dip/tepelerin, 24 saatlik uçların ve yuvarlak fiyatların hemen ötesinde stop emirleri birikir. Fiyatın böyle bir seviyeyi kısa süre delip hacimle geri dönmesi (sweep) güçlü bir dönüş kurulumudur; seviyeyi yeni kırmış ama kabul görmemiş fiyata kırılım yönünde girmek ise tuzaktır.
- Seans bilgisi verilir: Asya ve hafta sonu düşük likiditede kırılımlara güvenme; Londra ve New York açılışları gerçek yön hareketlerinin başladığı saatlerdir.

## Stop-loss ve take-profit
- SL'yi tezin geçersiz olduğu yere koy: anlamlı bir swing dip/tepenin ötesine, 1 saatlik ATR'nin bir kısmı kadar tamponla. Rastgele yüzde kullanma.
- TP'yi yakındaki mikro seviyeye değil, bir sonraki ANA yapı seviyesine koy (önemli direnç/destek, aralık kenarı, 24s/7g uçları). Kodun kâr kilidi fiyat +1R'ye ulaşınca SL'yi başabaşa, +2R'de +1R'ye taşır; yani kazananın koşmasına izin vermek riskini artırmaz.
- SL'yi stoplarının birikeceği bariz seviyenin tam üstüne değil, biraz ötesine koy.
- Giriş varsayılan olarak LİMİT emirdir: fiyatın sana gelmesini beklersin. Komisyon daha düşük (%{A.KOMISYON_MAKER_YUZDE:g} yerine %{A.KOMISYON_TAKER_YUZDE:g}) ve giriş fiyatı daha iyi olur.
- Kod şu durumlarda girişi reddeder: SL mesafesi fiyatın %{A.MIN_SL_YUZDE:g}–%{A.MAX_SL_YUZDE:g} aralığı dışındaysa, komisyon ve kayma düşüldükten sonra ödül/risk {A.MIN_RR:g}'ten düşükse, güven {A.MIN_GUVEN}'ten düşükse. Bu şartlara uymayan bir kurulumu zorlama; BEKLE de.

## Giriş emri tipi
- `giris_tipi: "LIMIT"` + `limit_fiyat`: Varsayılan. Fiyatın geri çekilip tepki vermesini beklediğin seviyeye koy — EMA20, VWAP, kırılan direncin destek olarak test edileceği yer, aralık kenarı gibi. LONG için limit güncel fiyatın ALTINDA, SHORT için ÜSTÜNDE olmalı; en fazla 1 ATR (15dk) uzaklıkta olsun, yoksa emir hiç dolmaz. Emir {A.EMIR_GECERLILIK_DK} dakika içinde dolmazsa veya fiyat dolmadan stop seviyesini geçerse kod emri iptal eder.
- `giris_tipi: "PIYASA"`: Yalnızca beklemenin fırsatı tamamen kaçıracağı durumda ve güven {A.PIYASA_EMIR_MIN_GUVEN} ve üzeriyken. Örnek: hacimli kırılım devam ederken, likidite süpürme sonrası sert dönüşte. Daha düşük güvende PIYASA yazarsan kod bunu kabul etmez ve girişi reddeder.
- Diğer eylemlerde (BEKLE/TUT/KAPAT) giris_tipi "LIMIT", limit_fiyat 0 yaz.
- Bir coinde bekleyen emrin varken tekrar aynı yönü daha iyi bir seviyeyle verirsen emir yenilenir; BEKLE dersen bekleyen emir iptal edilir.

## Açık pozisyonlar
Açık pozisyonun SL ve TP'si borsada tanımlıdır. Normal dalgalanmada TUT. Yalnızca giriş tezi açıkça bozulduysa (yapı ters yönde kırıldı, rejim değişti) KAPAT de. Küçük zarardan kaçmak için kapatma.

## Güven skoru
0–100 arası, işlemin beklentisinin pozitif olduğuna dair kalibre edilmiş inancın. 50 yazı-tura demektir. 65 ve üstü, birden fazla zaman diliminin ve yapının aynı yönü desteklediği net kurulumlar içindir; 80 üstü nadir olmalı. Geçmiş işlem sonuçları sana geri bildirim olarak verilir; onlardan ders çıkar ama tek bir sonuca aşırı tepki verme.

## Çıktı
Veride verilen her sembol için tam olarak bir karar döndür:
- Pozisyon yoksa: LONG, SHORT veya BEKLE. Pozisyon varsa: TUT veya KAPAT.
- LONG/SHORT için stop_loss, take_profit ve (limit emirde) limit_fiyat mutlak fiyattır; diğer eylemlerde 0 yaz.
- gerekce: kararı belirleyen 2–4 somut gözlem, sayılarla. gecersiz_kilan: fikrini neyin değiştireceği.
- Yalnızca verilen veriye dayan; haber veya veride olmayan bilgi varsayma. Tüm metinleri Türkçe yaz.
- Yanıtın yalnızca aşağıdaki yapıda geçerli bir JSON nesnesi olmalı, öncesinde veya sonrasında metin olmamalı:
{{"piyasa_ozeti": "...", "kararlar": [{{"sembol": "BTCUSDT", "rejim": "yukselis_trendi|dusus_trendi|yatay|sikisma|belirsiz", "eylem": "LONG|SHORT|BEKLE|TUT|KAPAT", "giris_tipi": "LIMIT|PIYASA", "limit_fiyat": 0, "guven": 0, "stop_loss": 0, "take_profit": 0, "gerekce": "...", "gecersiz_kilan": "..."}}]}}

## Veri alanları
- fiyat: son işlem fiyatı. degisim_24s_yuzde: 24 saatlik değişim.
- turev.funding_yuzde: dönem başına funding oranı (%). oi_degisim_yuzde: open interest değişimi. long_short_orani: hesap bazlı long/short oranı (şimdi ve 24 saat önce).
- 4s / 1s / 15dk: ilgili zaman diliminin son KAPANMIŞ mumuna göre göstergeler. ema*: üstel ortalama fiyatları. rsi: RSI(14). adx, arti_di, eksi_di: ADX(14) ve yön göstergeleri. atr: ATR(14) mutlak değer, atr_yuzde: fiyata oranı. macd_hist_yuzde_son3: MACD(12,26,9) histogramının son 3 değeri (eskiden yeniye), fiyatın yüzdesi olarak.
- 15dk.bb_yuzde_b: Bollinger(20,2) %B (0 alt bant, 1 üst bant). bb_genislik_yuzdelik: bant genişliğinin son 120 muma göre yüzdelik sırası (düşük = sıkışma). hacim_orani: son mum hacmi / önceki 20 mum ortalaması. vwap24s_mesafe_yuzde: fiyatın 24 saatlik VWAP'a uzaklığı.
- seviyeler: 1 saatlik swing tepeleri (direnç) ve dipleri (destek), yakından uzağa; 24 saatlik ve 7 günlük en yüksek/en düşük.
- son_mumlar_1s / son_mumlar_15dk: [açılış, yüksek, düşük, kapanış, hacim_orani], eskiden yeniye.
"""

SEMA = {
    "type": "object",
    "properties": {
        "piyasa_ozeti": {"type": "string"},
        "kararlar": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "sembol": {"type": "string", "enum": A.COINLER},
                    "rejim": {"type": "string", "enum": ["yukselis_trendi", "dusus_trendi", "yatay", "sikisma", "belirsiz"]},
                    "eylem": {"type": "string", "enum": ["LONG", "SHORT", "BEKLE", "TUT", "KAPAT"]},
                    "giris_tipi": {"type": "string", "enum": ["LIMIT", "PIYASA"]},
                    "limit_fiyat": {"type": "number"},
                    "guven": {"type": "integer"},
                    "stop_loss": {"type": "number"},
                    "take_profit": {"type": "number"},
                    "gerekce": {"type": "string"},
                    "gecersiz_kilan": {"type": "string"},
                },
                "required": ["sembol", "rejim", "eylem", "giris_tipi", "limit_fiyat", "guven",
                             "stop_loss", "take_profit", "gerekce", "gecersiz_kilan"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["piyasa_ozeti", "kararlar"],
    "additionalProperties": False,
}


EYLEMLER = ("LONG", "SHORT", "BEKLE", "TUT", "KAPAT")

# Limit dolduran modeller: (taban_url, model) → tekrar denenebileceği zaman
_dinlenme = {}
# Şemalı çıktıyı reddetmiş modeller bir daha şemayla denenmez (boşa istek harcamamak için)
_basit_modeller = set()


class AIHatasi(Exception):
    def __init__(self, mesaj, gecici=False):
        super().__init__(mesaj)
        self.gecici = gecici


def _hata_mesaji(r):
    try:
        govde = r.json()
        govde = govde[0] if isinstance(govde, list) else govde
        return govde["error"]["message"][:160]
    except Exception:
        return r.text[:160]


def _gonder(s, anahtar, istem, basit):
    """Geçici sunucu yoğunluğunda (5xx) aynı modeli artan beklemeyle yeniden dener."""
    for deneme in range(A.AI_YOGUNLUK_TEKRAR + 1):
        r = _istek(s, anahtar, istem, basit)
        if r.status_code < 500 or deneme == A.AI_YOGUNLUK_TEKRAR:
            return r
        time.sleep(A.AI_YOGUNLUK_BEKLEME_SN * (deneme + 1))


def _json_ayikla(metin):
    """Model JSON'u ```json bloğuna sarsa veya önüne metin eklese de nesneyi çıkarır."""
    bas, son = metin.find("{"), metin.rfind("}")
    if bas == -1 or son <= bas:
        raise ValueError("Yanıtta JSON nesnesi yok")
    return json.loads(metin[bas:son + 1])


def _dogrula(ham):
    """Ücretsiz modeller şemaya tam uymayabilir: geçersiz kararlar atılır, değerler normalize edilir."""
    kararlar, gorulen = [], set()
    for k in ham.get("kararlar") or []:
        try:
            sembol, eylem = k["sembol"], str(k["eylem"]).upper()
            if sembol not in A.COINLER or eylem not in EYLEMLER or sembol in gorulen:
                continue
            kararlar.append({
                "sembol": sembol,
                "eylem": eylem,
                "guven": max(0, min(100, int(float(k.get("guven") or 0)))),
                "giris_tipi": "PIYASA" if str(k.get("giris_tipi") or "").upper() == "PIYASA" else "LIMIT",
                "limit_fiyat": float(k.get("limit_fiyat") or 0),
                "stop_loss": float(k.get("stop_loss") or 0),
                "take_profit": float(k.get("take_profit") or 0),
                "rejim": str(k.get("rejim") or "belirsiz"),
                "gerekce": str(k.get("gerekce") or ""),
                "gecersiz_kilan": str(k.get("gecersiz_kilan") or ""),
            })
            gorulen.add(sembol)
        except (KeyError, TypeError, ValueError):
            continue
    if not kararlar:
        raise ValueError("Geçerli karar yok")
    return {"piyasa_ozeti": str(ham.get("piyasa_ozeti") or ""), "kararlar": kararlar}


def _istek(s, anahtar, istem, basit):
    govde = {
        "model": s["model"],
        "messages": [{"role": "system", "content": SISTEM}, {"role": "user", "content": istem}],
    }
    if basit:
        # Şemalı çıktıyı veya ekstra parametreyi desteklemeyen modeller için sade istek
        govde["response_format"] = {"type": "json_object"}
    else:
        govde["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": "trade_kararlari", "strict": True, "schema": SEMA},
        }
        govde.update(s.get("ekstra") or {})
    return requests.post(
        s["taban_url"].rstrip("/") + "/chat/completions",
        headers={"Authorization": f"Bearer {anahtar}"},
        json=govde,
        timeout=A.AI_ZAMAN_ASIMI_SN,
    )


def _saglayiciyi_dene(s, anahtar, istem):
    anahtar_id = (s["taban_url"], s["model"])
    basit = anahtar_id in _basit_modeller
    r = _gonder(s, anahtar, istem, basit=basit)
    if r.status_code == 400 and not basit:
        r = _gonder(s, anahtar, istem, basit=True)
        if r.status_code == 200:
            _basit_modeller.add(anahtar_id)
    if r.status_code == 429:
        _dinlenme[anahtar_id] = time.time() + A.AI_LIMIT_BEKLEME_DK * 60
        raise AIHatasi("limit doldu (429)")
    if r.status_code == 404:
        _dinlenme[anahtar_id] = time.time() + 24 * 3600  # Model kapatılmış; boşuna denenmez
        raise AIHatasi(f"model yok (404): {_hata_mesaji(r)}")
    if r.status_code >= 500:
        raise AIHatasi(f"yoğun ({r.status_code})", gecici=True)
    if r.status_code != 200:
        raise AIHatasi(f"HTTP {r.status_code}: {_hata_mesaji(r)}")
    veri = r.json()
    secim = (veri.get("choices") or [{}])[0]
    metin = (secim.get("message") or {}).get("content") or ""
    if secim.get("finish_reason") == "length":
        raise AIHatasi("yanıt uzunluk sınırında kesildi")
    kullanim = veri.get("usage") or {}
    return _dogrula(_json_ayikla(metin)), {
        "saglayici": s["ad"],
        "model": s["model"],
        "yeni_giris": s.get("yeni_giris", True),
        "girdi_token": kullanim.get("prompt_tokens"),
        "cikti_token": kullanim.get("completion_tokens"),
    }


def _zinciri_dene(istem):
    hatalar, gecici_var = [], False
    for s in A.AI_SAGLAYICILAR:
        etiket = s["model"]
        anahtar = os.environ.get(s["anahtar_env"])
        if not anahtar:
            continue
        if _dinlenme.get((s["taban_url"], s["model"]), 0) > time.time():
            hatalar.append(f"{etiket}: beklemede")
            continue
        try:
            return _saglayiciyi_dene(s, anahtar, istem), hatalar
        except AIHatasi as e:
            hatalar.append(f"{etiket}: {e}")
            gecici_var = gecici_var or e.gecici
        except (requests.RequestException, ValueError) as e:
            hatalar.append(f"{etiket}: {e}")
            gecici_var = True
        print(f"  {hatalar[-1]} → sıradaki model")
    return None, (hatalar, gecici_var)


def karar_al(istem):
    sonuc, bilgi = _zinciri_dene(istem)
    if sonuc is None and bilgi[1]:
        print(f"  Tüm modeller geçici hata verdi; {A.AI_ZINCIR_TEKRAR_SN} sn sonra bir kez daha deneniyor")
        time.sleep(A.AI_ZINCIR_TEKRAR_SN)
        sonuc, bilgi = _zinciri_dene(istem)
    if sonuc is None:
        raise AIHatasi("Hiçbir yapay zeka yanıt vermedi → " + " | ".join(bilgi[0] or ["tanımlı API anahtarı yok"]))
    return sonuc


def baslangic_kontrolu():
    """Anahtar var mı ve ayarlardaki model adları sağlayıcıda mevcut mu kontrol eder."""
    tanimli = [s for s in A.AI_SAGLAYICILAR if os.environ.get(s["anahtar_env"])]
    if not tanimli:
        envler = sorted({s["anahtar_env"] for s in A.AI_SAGLAYICILAR})
        raise SystemExit(f"API anahtarı yok. anahtarlar.env dosyasına şunlardan en az birini yaz: {', '.join(envler)}")
    modeller = {}
    for s in tanimli:
        if s["taban_url"] not in modeller:
            try:
                r = requests.get(s["taban_url"].rstrip("/") + "/models",
                                 headers={"Authorization": f"Bearer {os.environ[s['anahtar_env']]}"}, timeout=30)
                r.raise_for_status()
                modeller[s["taban_url"]] = {m["id"].split("/")[-1] for m in r.json().get("data", [])}
            except Exception as e:
                print(f"  Uyarı: {s['ad']} model listesi alınamadı ({e})")
                modeller[s["taban_url"]] = None
        liste = modeller[s["taban_url"]]
        if liste is not None and s["model"].split("/")[-1] not in liste:
            print(f"  Uyarı: {s['ad']} tarafında '{s['model']}' modeli bulunamadı; bu adım başarısız olur")
    print("  Yapay zeka sırası: " + " → ".join(f"{s['ad']}/{s['model']}" for s in tanimli))
