# Kaynak: sentiment-eci @ 49f13ea21028fc441e89acfdca1654e05800bb53
# Kaynak: sentiment-eci (yeni; araştırma karşılığı yok) @ cfa90ca
"""GDELT GKG 2.1 çeviri dosyalarından canlı okuyucu (birincil kaynak; DOC 2.0 yalnızca yedek).

Her şey bellekte yapılır: zip diske yazılmaz. Ağ işlevleri enjekte edilebilir oturum
(``requests.Session`` benzeri: ``get(url, timeout=)``) alır; testler ağa çıkmaz.
"""
from __future__ import annotations

import csv
import html
import io
import re
import time
import zipfile
import zlib
from datetime import datetime, timedelta, timezone

from eci_canli.gdelt import GKG_URL, GdeltHatasi

SON_URL = "http://data.gdeltproject.org/gdeltv2/lastupdate-translation.txt"
ADIM = timedelta(minutes=15)
YOK_404 = "dosya henüz yok (404)"
_BASLIK = re.compile(r"<PAGE_TITLE>(.*?)</PAGE_TITLE>", re.S)
_DAMGA = re.compile(r"/(\d{14})\.translation\.gkg")
# GKG başlıkları 1254 (Türkçe) kodlamasının Latin-1 okunmuş hâliyle gelebilir.
_ONARIM = str.maketrans({"ý": "ı", "Ý": "İ", "þ": "ş", "Þ": "Ş", "ð": "ğ", "Ð": "Ğ"})


_MOJIBAKE_HARF = frozenset("ýÝþÞðÐ")
_DOGRU_HARF = frozenset("ıİşŞğĞ")
_TURKCE_LATIN1 = frozenset("çÇöÖüÜâÂîÎûÛ")


def _mojibake_mi(t: str) -> bool:
    """1254 -> Latin-1 yanlış çözmesinin imzası.

    En az bir ý Ý þ Þ ð Ð VAR; doğru Türkçe harf ı İ ş Ş ğ Ğ HİÇ YOK (yanlış çözülen başlık hepsini birden
    kaybeder); Latin-1 dışı harf (ř, ą ...) ve Türkçede bulunmayan Latin-1 vurgulu harf (á é í ó ú æ ø ß ...) YOK
    (bunlar yabancı özel ad işaretidir: "Þór Guðmundsson", "Rýmařov"). Bilinen kalan sınır: yabancı addaki tek
    vurgulu harf ð/þ/ý ise ve başlıkta ı/ş/ğ yoksa ("Guðmundsson Türkiye'de") onarım yanlışlıkla uygulanır;
    Türkçe başlıkların neredeyse hepsi ı/ş/ğ içerdiği için nadirdir. Yalnızca ş/ğ kaybı olan, ý/ð/þ'ın hiç
    olmadığı başlıklar onarılmaz (bozmak yerine kaçırmayı yeğleriz).
    """
    if not any(c in _MOJIBAKE_HARF for c in t) or any(c in _DOGRU_HARF for c in t):
        return False
    for c in t:
        if c in _MOJIBAKE_HARF or c in _TURKCE_LATIN1:
            continue
        if c.isalpha() and ord(c) > 0xBF:  # ASCII dışı, Türkçe'de olmayan harf
            return False
    return True


def baslik_coz(ham: str) -> str:
    """HTML varlıklarını çözer; 1254 imzası varsa (``_mojibake_mi``) ý->ı vb. onarır; kenar boşluklarını atar."""
    t = html.unescape(ham)
    if _mojibake_mi(t):
        t = t.translate(_ONARIM)
    return t.strip()


def damga_zaman(s: str) -> datetime:
    return datetime.strptime(s, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)


def dosya_listesi(son: datetime, ilk: datetime) -> list[str]:
    """[ilk, son] aralığındaki 15 dakikalık damgalar (YYYYMMDDHHMMSS, UTC), eskiden yeniye."""
    if son.tzinfo is None or ilk.tzinfo is None:
        raise ValueError("zaman damgası saat dilimi içermeli")
    son, ilk = son.astimezone(timezone.utc), ilk.astimezone(timezone.utc)

    def taban(t: datetime) -> datetime:
        return t.replace(minute=t.minute - t.minute % 15, second=0, microsecond=0)

    t = taban(ilk)
    if t < ilk:
        t += ADIM
    son = taban(son)
    sonuc = []
    while t <= son:
        sonuc.append(f"{t:%Y%m%d%H%M%S}")
        t += ADIM
    return sonuc


def son_damga(oturum) -> datetime:
    """lastupdate-translation.txt'teki en yeni çeviri dosyasının damgası (UTC)."""
    try:
        yanit = oturum.get(SON_URL, timeout=30)
    except OSError as e:
        raise GdeltHatasi(f"lastupdate-translation.txt alınamadı: {type(e).__name__}") from e
    kod = getattr(yanit, "status_code", 200)
    if kod != 200:
        raise GdeltHatasi(f"lastupdate-translation.txt alınamadı: HTTP {kod}")
    m = _DAMGA.search(yanit.text or "")
    if not m:
        raise GdeltHatasi("lastupdate-translation.txt çözülemedi: damga bulunamadı")
    return damga_zaman(m.group(1))


def oku_say(zip_bayt: bytes) -> tuple[list[dict], dict]:
    """Zip'teki ``srclc:tur`` satırları ve sayımlar.

    Kayıt: ``{url, baslik, yayinci, zaman}`` (zaman = DATE, UTC). Aynı URL dosya içinde bir kez (ilk gelen).
    Başlıksız satırlar döndürülmez; sayımda ``basliksiz`` olarak kalır.
    Sayımlar: ``satir`` (tüm satırlar), ``turkce`` (srclc:tur), ``basliksiz``, ``tarihsiz`` (DATE çözülemedi).
    """
    csv.field_size_limit(max(csv.field_size_limit(), 1 << 26))
    sayim = {"satir": 0, "turkce": 0, "basliksiz": 0, "tarihsiz": 0}
    gorulen: dict[str, dict | None] = {}  # None: URL görüldü ama DATE çözülemedi (ilk gelen kazanır; döndürülmez)
    with zipfile.ZipFile(io.BytesIO(zip_bayt)) as z:
        for ad in z.namelist():
            metin = io.TextIOWrapper(z.open(ad), encoding="utf-8", errors="replace", newline="")
            for satir in csv.reader(metin, delimiter="\t", quoting=csv.QUOTE_NONE):
                sayim["satir"] += 1
                if len(satir) < 27 or not satir[25].startswith("srclc:tur"):
                    continue
                sayim["turkce"] += 1
                url = satir[4]
                m = _BASLIK.search(satir[26])
                baslik = baslik_coz(m.group(1)) if m else ""
                if not baslik or not url:
                    sayim["basliksiz"] += 1
                    continue
                if url in gorulen:
                    continue
                try:
                    zaman = damga_zaman(satir[1])
                except ValueError:
                    sayim["tarihsiz"] += 1
                    gorulen[url] = None
                    continue
                gorulen[url] = {"url": url, "baslik": baslik, "yayinci": satir[3], "zaman": zaman}
    return [k for k in gorulen.values() if k is not None], sayim


def oku(zip_bayt: bytes) -> list[dict]:
    """``oku_say`` kayıtları; başlıksız satır sayımı için ``oku_say`` kullanın."""
    return oku_say(zip_bayt)[0]


def _yuzdelik90(d: list[float]) -> float:
    s = sorted(d)
    return s[max(int(0.9 * len(s)) - 1, 0)]


def _dosya_oku(ts: str, oturum, saat) -> tuple[list[dict], dict, int, float] | tuple[str, bool]:
    """(kayıtlar, sayımlar, bayt, süre) ya da (Türkçe neden, hata geçici olabilir mi)."""
    t0 = saat()
    try:
        yanit = oturum.get(GKG_URL.format(ts=ts), timeout=120)
    except OSError as e:
        return f"bağlantı hatası ({type(e).__name__})", True
    kod = getattr(yanit, "status_code", 200)
    if kod == 404:
        return YOK_404, False
    if kod != 200:
        return f"HTTP {kod}", kod == 429 or kod >= 500
    sure = saat() - t0
    try:
        liste, say = oku_say(yanit.content)
    except (zipfile.BadZipFile, zipfile.LargeZipFile, zlib.error, EOFError):
        return "bozuk zip", True
    except (csv.Error, UnicodeError):
        return "bozuk csv", False
    return liste, say, len(yanit.content), sure


def cek_damgalar(damgalar: list[str], oturum, *, olcum: dict | None = None, saat=time.monotonic,
                 yineleme: int = 0, bekle: float = 5.0, uyku=time.sleep) -> tuple[list[dict], list[str]]:
    """Verilen damgaların çeviri dosyalarındaki Türkçe kayıtlar (damga sırasıyla) ve erişilemeyen damgalar.

    Geçici hatalı damgalar (ağ, 429, 5xx, bozuk zip; 404 değil) listenin sonunda topluca, ``bekle`` saniye
    arayla en çok ``yineleme`` kez yeniden denenir. ``olcum`` son sonuçlara göre doldurulur (bkz. ``cek_gkg``).
    Diske hiçbir şey yazılmaz.
    """
    sonuc = {ts: _dosya_oku(ts, oturum, saat) for ts in damgalar}
    for _ in range(yineleme):
        gecici = [ts for ts, r in sonuc.items() if len(r) == 2 and r[1]]
        if not gecici:
            break
        uyku(bekle)
        for ts in gecici:
            sonuc[ts] = _dosya_oku(ts, oturum, saat)
    olc = olcum if olcum is not None else {}
    olc.update({"dosya_sayisi": 0, "boyut_bayt": [], "sure_sn": [], "nedenler": {}, "erisilemeyen_neden": {},
                "basliksiz": 0, "turkce_satir": 0})
    kayitlar: list[dict] = []
    yok: list[str] = []
    for ts, r in sonuc.items():
        if len(r) == 2:
            yok.append(ts)
            olc["erisilemeyen_neden"][ts] = r[0]
            olc["nedenler"][r[0]] = olc["nedenler"].get(r[0], 0) + 1
            continue
        liste, say, bayt, sure = r
        olc["dosya_sayisi"] += 1
        olc["boyut_bayt"].append(bayt)
        olc["sure_sn"].append(sure)
        olc["basliksiz"] += say["basliksiz"]
        olc["turkce_satir"] += say["turkce"]
        kayitlar.extend(liste)
    return kayitlar, yok


def cek_gkg(baslangic: datetime, bitis: datetime, oturum=None, *, olcum: dict | None = None,
            saat=time.monotonic) -> tuple[list[dict], list[str]]:
    """[baslangic, bitis] aralığındaki çeviri dosyalarının Türkçe kayıtları ve erişilemeyen damgalar.

    Liste ``son_damga``'dan (en çok ``bitis``) geriye ``baslangic``'a kadar kurulur. 404 hata değildir:
    damga erişilemeyenlere eklenir (çağıran sonraki turda yeniden dener). Diğer HTTP/ağ/zip/csv hataları da
    erişilemeyenlere yazılır. Kayıtlar dosya sırasıyla (eskiden yeniye) döner; dosyalar arası URL tekilleştirme
    çağırana aittir. ``olcum`` verilirse sayımlarla doldurulur: dosya_sayisi, boyut_bayt, sure_sn, nedenler
    (Türkçe neden -> adet), erisilemeyen_neden (damga -> neden), basliksiz, turkce_satir. Diske hiçbir şey yazılmaz.
    """
    if baslangic.tzinfo is None or bitis.tzinfo is None:
        raise ValueError("zaman damgası saat dilimi içermeli")
    if oturum is None:
        import requests

        oturum = requests.Session()
    son = min(son_damga(oturum), bitis.astimezone(timezone.utc))
    return cek_damgalar(dosya_listesi(son, baslangic), oturum, olcum=olcum, saat=saat)


def olcum_ozeti(olcum: dict) -> dict:
    """``cek_gkg`` ölçümünden JSON'a yazılabilir sayılar (başlık/URL yok)."""
    import statistics

    b, s = olcum["boyut_bayt"], olcum["sure_sn"]
    return {
        "dosya_indirilen": olcum["dosya_sayisi"],
        "dosya_erisilemeyen": len(olcum["erisilemeyen_neden"]),
        "erisilemeyen_nedenler": dict(olcum["nedenler"]),
        "turkce_satir": olcum["turkce_satir"],
        "basliksiz_satir": olcum["basliksiz"],
        "dosya_boyut_mb": {"medyan": round(statistics.median(b) / 1e6, 2), "en_buyuk": round(max(b) / 1e6, 2)} if b else None,
        "dosya_sure_sn": {"medyan": round(statistics.median(s), 2), "p90": round(_yuzdelik90(s), 2)} if s else None,
    }
