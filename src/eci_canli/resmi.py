# Kaynak: sentiment-eci @ 49f13ea21028fc441e89acfdca1654e05800bb53
# Kaynak: sentiment-eci src/eci/adapters/evds.py @ 1eafb83; uç nokta ve başlık biçimi oradan alındı
"""TÜİK Ekonomik Güven Endeksi'nin son aylarını TCMB EVDS'ten çeker (``resmi.json``).

Anahtar yalnız ortam değişkeninden okunur ve yalnız ``key`` istek başlığında gönderilir. Hata mesajları URL,
başlık, yanıt gövdesi ya da alttaki istisnanın metnini içermez.
"""
from __future__ import annotations

import json
import math
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from eci_canli.durum import atomik_yaz
from eci_canli.zaman import TZ

BASE_URL = "https://evds3.tcmb.gov.tr/igmevdsms-dis/"
SERI = "TP.EKONGUV.EKGE"  # mevsimsellikten arındırılmamış
KAYNAK = "TCMB EVDS, TÜİK"
AY_SAYISI = 4
GERI = timedelta(days=370)  # yayım gecikmesi ve eksik aylar için pay
_AY = re.compile(r"(\d{4})-(\d{1,2})")


class ResmiHatasi(RuntimeError):
    """EVDS isteği ya da yanıtı kullanılamaz."""


class AnahtarYok(ResmiHatasi):
    pass


def _istek(oturum, url: str, anahtar: str):
    """(gövde, None) ya da (None, hata metni). İstisna dışarı sızmaz; zincirinde anahtar kalabilir."""
    try:
        # Özel başlıklar yönlendirmede başka sunucuya da gider: yönlendirme izlenmez.
        yanit = oturum.get(url, headers={"key": anahtar}, timeout=30, allow_redirects=False)
    except (OSError, ValueError) as e:  # requests istisnaları OSError/ValueError alt sınıfıdır
        return None, f"EVDS'e bağlanılamadı ({type(e).__name__})"
    kod = getattr(yanit, "status_code", 200)
    if kod in (401, 403):
        return None, f"EVDS isteği reddedildi (HTTP {kod}): anahtar eksik ya da geçersiz"
    if kod != 200:
        return None, f"EVDS isteği başarısız (HTTP {kod})"
    try:
        return yanit.json(), None
    except (OSError, ValueError):
        return None, "EVDS yanıtı JSON olarak okunamadı"


def _ayikla(govde, seri: str) -> tuple[list[dict], str | None]:
    items = govde.get("items") if isinstance(govde, dict) else None
    if not isinstance(items, list) or not items:
        return [], "EVDS yanıtında veri yok (items boş)"
    degerler: dict[str, float] = {}
    for it in items:
        m = _AY.fullmatch(str(it.get("Tarih"))) if isinstance(it, dict) else None
        if not m or not 1 <= int(m[2]) <= 12:
            return [], "EVDS yanıtında geçersiz Tarih alanı"
        try:
            v = float(it.get(seri.replace(".", "_")))  # None, "" ve "ND": değer yok
        except (TypeError, ValueError):
            continue
        if math.isfinite(v):
            degerler[f"{m[1]}-{int(m[2]):02d}"] = v
    if not degerler:
        return [], "EVDS serisi yanıtta yok ya da bütün değerleri eksik"
    return [{"ay": a, "deger": degerler[a]} for a in sorted(degerler)[-AY_SAYISI:]], None


def resmi_cek(seri: str = SERI, oturum=None, anahtar_ortam: str = "EVDS_API_KEY",
              simdi: datetime | None = None) -> list[dict]:
    """Değeri olan son 4 ay: [{ay: "YYYY-AA", deger}], eskiden yeniye."""
    anahtar = os.environ.get(anahtar_ortam, "").strip()
    if not anahtar:
        raise AnahtarYok(f"{anahtar_ortam} tanımlı değil")
    if oturum is None:
        import requests

        oturum = requests.Session()
    bitis = (simdi or datetime.now(timezone.utc)).astimezone(TZ).date()
    url = (f"{BASE_URL}series={seri}&startDate={bitis - GERI:%d-%m-%Y}&endDate={bitis:%d-%m-%Y}"
           "&type=json&frequency=5")
    govde, hata = _istek(oturum, url, anahtar)
    if hata is None:
        sonuc, hata = _ayikla(govde, seri)
    if hata is not None:
        raise ResmiHatasi(hata)
    return sonuc


def resmi_yaz(yol: Path, degerler: list[dict], simdi: datetime, seri: str = SERI) -> dict:
    d = {"kaynak": KAYNAK, "seri": seri, "cekim_zamani": simdi.astimezone(TZ).isoformat(timespec="seconds"),
         "degerler": degerler}
    atomik_yaz([(Path(yol), json.dumps(d, ensure_ascii=False, indent=2, allow_nan=False) + "\n")])
    return d


def resmi_oku(yol: Path) -> dict | None:
    """Dosya yoksa None; bozuksa ValueError."""
    try:
        d = json.loads(Path(yol).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    if not isinstance(d, dict) or set(d) != {"kaynak", "seri", "cekim_zamani", "degerler"}:
        raise ValueError("resmi.json beklenen alanları içermiyor")
    resmi_degerleri_denetle(d["degerler"])
    return d


def resmi_degerleri_denetle(degerler) -> None:
    if not isinstance(degerler, list) or len(degerler) > AY_SAYISI:
        raise ValueError(f"resmi en çok {AY_SAYISI} aylık bir liste olmalı")
    for r in degerler:
        if not isinstance(r, dict) or set(r) != {"ay", "deger"} or not re.fullmatch(r"\d{4}-\d{2}", str(r["ay"])):
            raise ValueError("resmi satırı {ay: YYYY-AA, deger} olmalı")
        if isinstance(r["deger"], bool) or not isinstance(r["deger"], (int, float)) or not math.isfinite(r["deger"]):
            raise ValueError("resmi değeri sonlu bir sayı olmalı")
