# Kaynak: sentiment-eci @ 935b83e87f2f8ed5dcf314d9b1ed78810ff18e39
# Kaynak: sentiment-eci (yeni; araştırma karşılığı yok) @ 2ee9eca
"""GDELT DOC 2.0 istemcisi, kapsam özeti ve GKG çeviri dosyasıyla karşılaştırma.

Ağ işlevleri enjekte edilebilir oturum (``requests.Session`` benzeri: ``get(url, params=, timeout=)``),
uyku ve saat alır; testler ağa çıkmaz.
"""
from __future__ import annotations

import csv
import io
import json
import re
import statistics
import time
import zipfile
from collections import Counter
from datetime import datetime, timedelta, timezone

from eci_canli.metin import anahtar_kelime, ekonomi_mi, normalise
from eci_canli.zaman import TZ

DOC_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
GKG_URL = "http://data.gdeltproject.org/gdeltv2/{ts}.translation.gkg.csv.zip"
MAKS_KAYIT = 250
MAKS_BOLME = 6
DENEME = 3
BEKLEMELER = (10, 30, 60)
_TURKCE_HARF = set("çğıöşüİ")
_TURKCE_DURAK = frozenset(
    {"ve", "bir", "bu", "için", "ile", "da", "de", "ne", "mi", "çok", "daha", "gibi", "olarak", "ama", "değil"}
)


class GdeltHatasi(RuntimeError):
    pass


def _ts(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y%m%d%H%M%S")


def _zaman(s: str) -> datetime:
    return datetime.strptime(s, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)


class Istemci:
    """İstek aralığı ve yeniden deneme durumunu taşır; birden çok ``cek`` çağrısı arasında paylaşılabilir."""

    def __init__(self, oturum, bekle, uyku, saat):
        if oturum is None:
            import requests

            oturum = requests.Session()
        self.oturum, self.bekle, self.uyku, self.saat = oturum, bekle, uyku, saat
        self.son: float | None = None

    def _aralik(self) -> None:
        if self.son is not None:
            fark = self.saat() - self.son
            if fark < self.bekle:
                self.uyku(self.bekle - fark)
        self.son = self.saat()

    def getir(self, params: dict) -> dict:
        son_hata = "bilinmiyor"
        for deneme in range(DENEME):
            self._aralik()
            try:
                yanit = self.oturum.get(DOC_URL, params=params, timeout=60)
                kod = getattr(yanit, "status_code", 200)
                if kod == 429 or kod >= 500:
                    son_hata = f"HTTP {kod}"
                else:
                    if not (yanit.text or "").strip():
                        return {}  # boş gövde: sonuç yok, yeniden deneme yok
                    try:
                        veri = json.loads(yanit.text)
                    except ValueError:
                        son_hata = "JSON olmayan gövde"
                    else:
                        if isinstance(veri, dict):
                            return veri
                        son_hata = "beklenmeyen JSON türü"
            except OSError as e:  # requests.RequestException de OSError alt sınıfıdır
                son_hata = f"bağlantı hatası ({type(e).__name__})"
            if deneme < DENEME - 1:
                self.uyku(BEKLEMELER[deneme])
        raise GdeltHatasi(f"GDELT yanıtı alınamadı ({DENEME} deneme): {son_hata}")


def _ayikla(veri: dict) -> list[dict]:
    cikti = []
    try:
        for a in veri.get("articles") or []:
            cikti.append(
                {
                    "url": a["url"],
                    "baslik": a.get("title", ""),
                    "yayinci": a.get("domain", ""),
                    "zaman": _zaman(a["seendate"]),
                    "dil": a.get("language", ""),
                }
            )
    except (KeyError, ValueError, TypeError, AttributeError) as e:
        raise GdeltHatasi(f"GDELT kaydı beklenen biçimde değil ({type(e).__name__})") from e
    return cikti


def _pencere(ist: Istemci, b: datetime, e: datetime, derinlik: int) -> list[dict]:
    veri = ist.getir(
        {
            "query": "sourcelang:turkish",
            "mode": "ArtList",
            "maxrecords": MAKS_KAYIT,
            "format": "json",
            "sort": "DateAsc",
            "startdatetime": _ts(b),
            "enddatetime": _ts(e),
        }
    )
    kayitlar = _ayikla(veri)
    if len(kayitlar) < MAKS_KAYIT:
        return kayitlar
    if derinlik >= MAKS_BOLME or (e - b) < timedelta(seconds=2):
        raise GdeltHatasi("pencere bölünemedi")
    orta = b + (e - b) / 2
    orta = orta.replace(microsecond=0)
    return _pencere(ist, b, orta, derinlik + 1) + _pencere(ist, orta, e, derinlik + 1)


def cek(baslangic: datetime, bitis: datetime, oturum=None, bekle: float = 5.5,
        uyku=time.sleep, saat=time.monotonic, istemci: Istemci | None = None) -> list[dict]:
    """[baslangic, bitis] penceresindeki Türkçe haberler; URL'ye göre tekil, sıra korunur.

    ``istemci`` verilirse istek aralığı çağrılar arasında da korunur (oturum/bekle/uyku/saat ondan alınır).
    """
    if baslangic.tzinfo is None or bitis.tzinfo is None:
        raise ValueError("zaman damgası saat dilimi içermeli")
    ist = istemci or Istemci(oturum, bekle, uyku, saat)
    gorulen: dict[str, dict] = {}
    for k in _pencere(ist, baslangic, bitis, 0):
        gorulen.setdefault(k["url"], k)
    return list(gorulen.values())


def turkce_gorunuyor(baslik: str) -> bool:
    if any(c in _TURKCE_HARF for c in baslik):
        return True
    kelimeler = re.findall(r"[^\W\d_]+", normalise(baslik))
    return any(k in _TURKCE_DURAK for k in kelimeler)


def _yuzdelik(degerler: list[float], q: float) -> float:
    s = sorted(degerler)
    if len(s) == 1:
        return s[0]
    poz = q * (len(s) - 1)
    alt = int(poz)
    ust = min(alt + 1, len(s) - 1)
    return s[alt] + (s[ust] - s[alt]) * (poz - alt)


def ozet(kayitlar: list[dict], terimler: list[str], dislama: dict[str, list[str]] | None = None, *, son_pencere: tuple[datetime, list[dict]] | None = None) -> dict:
    """Sayımlar ve oranlar; başlık metni ve URL içermez.

    son_pencere: (çekim anı, en yeni pencerenin kayıtları). ``gecikme_son_pencere`` = çekim anı - seendate;
    çekim süresini de içerdiğinden gerçek gecikmenin ÜST SINIRIDIR. Yalnızca en yeni pencere kullanılır
    (eski pencereler geriye dönük çekildiği için gecikmeyi şişirir).
    """
    saatlik: Counter = Counter()
    gunluk: Counter = Counter()
    saatlik_gecen: Counter = Counter()
    gunluk_gecen: Counter = Counter()
    yayinci: Counter = Counter()
    dislama = dislama or {}
    gecen = turkce = dusen = 0
    for k in kayitlar:
        yerel = k["zaman"].astimezone(TZ)
        sa = yerel.strftime("%Y-%m-%dT%H:00")
        gu = yerel.strftime("%Y-%m-%d")
        saatlik[sa] += 1
        gunluk[gu] += 1
        yayinci[k["yayinci"]] += 1
        if ekonomi_mi(k["baslik"], terimler, dislama):
            gecen += 1
            saatlik_gecen[sa] += 1
            gunluk_gecen[gu] += 1
        elif anahtar_kelime(k["baslik"], terimler):
            dusen += 1
        if turkce_gorunuyor(k["baslik"]):
            turkce += 1
    n = len(kayitlar)
    gecikme: list[float] = []
    if son_pencere:
        an, liste = son_pencere
        gecikme = [(an - k["zaman"]).total_seconds() for k in liste]
    return {
        "toplam": n,
        "anahtar_kelimeden_gecen": gecen,
        "dislamayla_dusen": dusen,
        "anahtar_kelime_gecis_orani": round(gecen / n, 4) if n else None,
        "turkce_gorunen": turkce,
        "turkce_gorunen_orani": round(turkce / n, 4) if n else None,
        "saatlik": dict(sorted(saatlik.items())),
        "saatlik_anahtar_kelimeden_gecen": dict(sorted(saatlik_gecen.items())),
        "gunluk": dict(sorted(gunluk.items())),
        "gunluk_anahtar_kelimeden_gecen": dict(sorted(gunluk_gecen.items())),
        "yayinci_ilk20": [{"yayinci": y, "sayi": c} for y, c in yayinci.most_common(20)],
        "gecikme_son_pencere": {
            "n": len(gecikme),
            "medyan": round(statistics.median(gecikme), 1) if gecikme else None,
            "p90": round(_yuzdelik(gecikme, 0.9), 1) if gecikme else None,
            "birim": "sn",
            "not": "çekim anı - seendate; çekim süresini içerir (üst sınır); yalnızca en yeni pencere",
        },
    }


def gkg_karsilastir(urller: set[str], baslangic: datetime, bitis: datetime, oturum=None) -> dict:
    """Penceredeki her saat için 4 GKG çeviri dosyasını indirir (srclc:tur satırları) ve URL kesişimini sayar.

    Yalnızca sayı ve oran döndürür.
    """
    if oturum is None:
        import requests

        oturum = requests.Session()
    csv.field_size_limit(1 << 24)
    gkg: set[str] = set()
    indirilen = eksik = 0
    t = baslangic.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
    bitis_u = bitis.astimezone(timezone.utc)
    while t < bitis_u:
        for dk in (0, 15, 30, 45):
            ts = (t + timedelta(minutes=dk)).strftime("%Y%m%d%H%M%S")
            try:
                yanit = oturum.get(GKG_URL.format(ts=ts), timeout=120)
                ok = getattr(yanit, "status_code", 200) == 200
            except OSError:
                ok = False
            if not ok:
                eksik += 1
                continue
            try:
                with zipfile.ZipFile(io.BytesIO(yanit.content)) as z:
                    for ad in z.namelist():
                        metin = io.TextIOWrapper(z.open(ad), encoding="utf-8", errors="replace", newline="")
                        for satir in csv.reader(metin, delimiter="\t", quoting=csv.QUOTE_NONE):
                            if len(satir) > 25 and satir[25].startswith("srclc:tur"):
                                gkg.add(satir[4])
            except (zipfile.BadZipFile, zipfile.LargeZipFile, csv.Error):
                eksik += 1
                continue
            indirilen += 1
        t += timedelta(hours=1)
    kesisim = len(urller & gkg)
    return {
        "dosya_indirilen": indirilen,
        "dosya_eksik": eksik,
        "doc_url": len(urller),
        "gkg_tur_url": len(gkg),
        "kesisim": kesisim,
        "kesisim_orani_doc": round(kesisim / len(urller), 4) if urller else None,
        "kesisim_orani_gkg": round(kesisim / len(gkg), 4) if gkg else None,
    }
