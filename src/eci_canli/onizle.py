# Kaynak: sentiment-eci @ 935b83e87f2f8ed5dcf314d9b1ed78810ff18e39
# Kaynak: sentiment-eci (yeni; araştırma karşılığı yok) @ Görev 7
"""Sayfanın yerel önizlemesi: site dosyaları + uydurma (ya da verilen) ``canli.json``. Ağ kullanmaz."""
from __future__ import annotations

import json
import math
import shutil
from datetime import datetime, timedelta
from pathlib import Path

from eci_canli import cikti as ck
from eci_canli.akis import KOPYA
from eci_canli.endeks import bicim
from eci_canli.resmi import AY_SAYISI, ENDEKS_AY, ENDEKSLER
from eci_canli.zaman import TZ, gun

SITE_DOSYALARI = ("index.html", "stil.css", "sayfa.js", "yontem.html")
ESKI = timedelta(minutes=45)
HABER_ARALIGI = timedelta(minutes=20)
_GIRMEYEN = {5: "konu dışı", 9: KOPYA, 13: "şablon", 17: "yabancı ekonomi", 21: "güven/anket", 25: ck.GEC,
             27: "ekonomi dışı"}


def _haber(no: str, zaman: datetime, i: int, bekler: bool) -> dict:
    neden = _GIRMEYEN.get(i % 29)
    etiket = None if neden else (1, -1, 0, 1, -1, -1)[i % 6]
    etki = None if bekler and neden is None else 0.0 if neden else round(etiket * 0.03 + (i % 3 - 1) * 0.004, 4)
    return {"id": f"ornek-{no}", "zaman": zaman.astimezone(TZ).isoformat(timespec="seconds"),
            "yayinci": f"ornek-gazete-{i % 7 + 1}.example", "baslik": None, "url": f"https://ornek.example/haber/{no}",
            "etiket": etiket, "endekse_girdi": neden is None, "neden": neden, "etki_puan": etki,
            "etki_metin": ck.BEKLEME if etki is None else bicim(etki), "olay_iklim": i % 11 == 3 and neden is None}


def _endeksler(bugun) -> list[dict]:
    """Bugünden önceki 13 ay; değerler uydurmadır."""
    y, a, aylar = bugun.year, bugun.month, []
    for _ in range(ENDEKS_AY):
        y, a = (y - 1, 12) if a == 1 else (y, a - 1)
        aylar.insert(0, f"{y}-{a:02d}")
    return [{"ad": ad, "kurum": kurum, "seri": f"ORNEK{j}", "degerler": [
        {"ay": ay, "deger": round(98 - 6 * j + 2.5 * math.sin(i / 2 + j), 2)} for i, ay in enumerate(aylar)]}
        for j, (ad, kurum, _) in enumerate(ENDEKSLER)]


def ornek(simdi: datetime) -> dict:
    """Sözleşmeye uyan uydurma ``canli.json`` içeriği."""
    an = simdi.astimezone(TZ).replace(microsecond=0)
    bugun, erken = gun(an), an.hour < 6
    seri = [{"tarih": (bugun - timedelta(days=ck.SERI_GUN - 1 - i)).isoformat(),
             "deger": round(99 + 4 * math.sin(i / 11) + 1.2 * math.sin(i / 2.3), 4), "n": 380 + 37 * i % 90,
             "gecici": i == ck.SERI_GUN - 1 or (erken and i == ck.SERI_GUN - 2)} for i in range(ck.SERI_GUN)]
    haberler, endeksler = [], _endeksler(bugun)
    for i in range(int(timedelta(hours=ck.HABER_SAAT) / HABER_ARALIGI)):
        z = an - i * HABER_ARALIGI
        haberler.append(_haber(str(i), z, i, erken and gun(z) == bugun))
    return {
        "surum_sema": ck.SURUM_SEMA, "guncelleme": an.isoformat(timespec="seconds"),
        "yontem": {"surum": "örnek veri", "arastirma_commit": "0000000", "model": "ornek/model",
                   "model_revizyon": "0", "az_haber": "yok", "alpha": 2 / 31, "mu_ref": 0.0, "sigma_ref": 1.0,
                   "konu_listeleri": {}, "filtreler": {"sablon": "0" * 64, "yabanci": "0" * 64, "notr_yarim": 0.2},
                   "filtre_notu": ck.filtre_notu({"sablon": "0" * 64})},
        "dogrulama": {"dogrulandi": False, "n": None, "tarih": None, "text_field": "title"},
        "bugun": seri[-1], "dun": seri[-2], "seri": seri, "resmi": endeksler[0]["degerler"][-AY_SAYISI:],
        "resmi_endeksler": endeksler,
        "resmi_kaynak": {"kaynak": "örnek veri", "seri": "ORNEK", "cekim_zamani": an.isoformat(timespec="seconds")},
        "haberler": haberler, "kapsam": {"bekleyen_damga": 2, "birakilan_damga": 0, "kaynak": "gkg"},
    }


def _adim(d: dict, simdi: datetime) -> dict:
    """Aynı verinin iki yeni haberli sonraki sürümü."""
    an = simdi.astimezone(TZ).replace(microsecond=0)
    alt = an - timedelta(hours=ck.HABER_SAAT)
    yeni = [_haber(f"yeni-{an:%H%M%S}-{i}", an, i, an.hour < 6) for i in (0, 1)]
    d["haberler"] = yeni + [h for h in d["haberler"] if datetime.fromisoformat(h["zaman"]) >= alt]
    d["bugun"] = d["seri"][-1] = {**d["bugun"], "deger": round(d["bugun"]["deger"] + 0.37, 4), "n": d["bugun"]["n"] + 2}
    d["guncelleme"] = an.isoformat(timespec="seconds")
    return d


def _oku(yol: Path) -> str:
    try:
        metin = yol.read_text(encoding="utf-8")
        ck.sema_denetle(json.loads(metin))
    except ck.SemaHatasi:
        raise
    except (OSError, ValueError) as e:
        raise ck.SemaHatasi(f"canli.json okunamadı: {yol} ({type(e).__name__})") from e
    return metin


def olustur(site: Path, hedef: Path, simdi: datetime, *, canli: Path | None = None, adim: bool = False,
            eski: bool = False) -> None:
    if canli is not None:
        metin = _oku(canli)
    elif adim:
        try:
            d = json.loads(_oku(hedef / "canli.json"))
        except ck.SemaHatasi:
            d = None
        ornek_mi = d is not None and d["haberler"] and d["haberler"][0]["id"].startswith("ornek-")
        ayni_gun = d is not None and d["bugun"]["tarih"] == gun(simdi).isoformat()
        metin = ck.metne(_adim(d if ornek_mi and ayni_gun else ornek(simdi), simdi))
    else:
        metin = ck.metne(ornek(simdi - ESKI if eski else simdi))
    ck.sema_denetle(json.loads(metin))
    hedef.mkdir(parents=True, exist_ok=True)
    for ad in SITE_DOSYALARI:
        if (site / ad).exists():
            shutil.copyfile(site / ad, hedef / ad)
    (hedef / "canli.json").write_text(metin, encoding="utf-8")
