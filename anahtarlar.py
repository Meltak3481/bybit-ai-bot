"""
Gizli anahtarları anahtarlar.env dosyasından yükler.
Dosya .gitignore'dadır: GitHub'a yüklenmez, kimseyle paylaşılmaz.
Dosyadaki değer, aynı adlı ortam değişkeninden önce gelir.
"""
import os

DOSYA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "anahtarlar.env")


def yukle():
    if not os.path.exists(DOSYA):
        return
    with open(DOSYA, encoding="utf-8") as f:
        for satir in f:
            satir = satir.strip()
            if not satir or satir.startswith("#") or "=" not in satir:
                continue
            ad, deger = satir.split("=", 1)
            deger = deger.strip().strip('"').strip("'")
            if deger:
                os.environ[ad.strip()] = deger


yukle()
