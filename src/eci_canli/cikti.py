# Kaynak: sentiment-eci @ 935b83e87f2f8ed5dcf314d9b1ed78810ff18e39
# Kaynak: sentiment-eci (yeni; araştırma karşılığı yok) @ 1eafb83
"""``canli.json``: durumdan üretim ve sözleşme denetimi (tasarım notu §6)."""
from __future__ import annotations

import copy
import json
import math
from datetime import date, datetime, timedelta

from eci_canli.akis import KOPYA
from eci_canli.durum import BIR_GUN, Durum
from eci_canli.endeks import EndeksDurumu
from eci_canli.resmi import endeksleri_denetle, resmi_degerleri_denetle
from eci_canli.zaman import TZ, gun

SURUM_SEMA = 1
SERI_GUN = 90
HABER_SAAT = 48
GEC = "geç geldi"
PAZARTESI = "pazartesi sayılacak"
NEDENLER = ("konu dışı", "güven/anket", KOPYA, GEC, PAZARTESI, "şablon", "yabancı ekonomi", "ekonomi dışı")
BEKLEME = "06:00'da katılacak"  # günü henüz açılamayan haber (önceki gün 06:00'da kapanır)

# Sözleşme: nesne -> alan adları (tam küme)
ALANLAR = {
    "kok": {"surum_sema", "guncelleme", "yontem", "dogrulama", "bugun", "dun", "seri", "resmi", "resmi_kaynak",
            "resmi_endeksler", "haberler", "kapsam"},
    "yontem": {"surum", "arastirma_commit", "model", "model_revizyon", "az_haber", "alpha", "mu_ref", "sigma_ref",
               "konu_listeleri", "filtreler", "filtre_notu"},
    "dogrulama": {"dogrulandi", "n", "tarih", "text_field"},
    "gun": {"tarih", "deger", "n", "gecici"},
    "resmi_kaynak": {"kaynak", "seri", "cekim_zamani"},
    "endeks": {"ad", "kurum", "seri", "degerler"},
    "haber": {"id", "zaman", "yayinci", "baslik", "url", "etiket", "endekse_girdi", "neden", "etki_puan",
              "etki_metin", "olay_iklim"},
    "kapsam": {"bekleyen_damga", "birakilan_damga", "kaynak"},
}


class SemaHatasi(ValueError):
    """canli.json sözleşmeye uymuyor."""


def filtre_notu(filtreler: dict) -> str:
    """Şablon ve yabancı haber sınırlamasının sayfada gösterilen, sürüme bağlı metni."""
    return ("Şablon başlıklar (fiyat bülteni vb.) ve yabancı ülke haberleri: "
            + ("kural tabanlı süzgeçle azaltılır, tamamen giderilmez." if filtreler["sablon"] is not None
               else "süzülmez; gürültü yaratır."))


def gun_n(e: EndeksDurumu, g: date) -> int:
    """Açık ya da henüz açılmamış g gününde endekse giren haber sayısı (pzt: bekleyen hafta sonu dahil)."""
    return e.n if e.acik == g else len(e.bekleyen.get(g.isoformat(), []))


def _gecici(e: EndeksDurumu, g: date) -> dict:
    return {"tarih": g.isoformat(), "deger": e.gecici(g), "n": gun_n(e, g), "gecici": True}


def _acik_gunler(d: Durum, bugun: date) -> list[dict]:
    """Kapanmamış günler (06:00'dan önce dün + bugün; sonra yalnız bugün). Durumun kopyasında hesaplanır."""
    e = copy.deepcopy(d.endeks)
    cikti = []
    while True:
        g = e.kapali + BIR_GUN
        cikti.append(_gecici(e, g))
        if g >= bugun:
            return cikti
        e.kapat(g)
        for t in d.tampon:
            if t["gun"] == (g + BIR_GUN).isoformat():
                e.ekle(g + BIR_GUN, t["etiket"])


def canli_json(parametre: dict, d: Durum, simdi: datetime, kaynak: str, resmi: dict | None) -> dict:
    p = parametre
    seri = ([{**r, "gecici": False} for r in d.seri[-SERI_GUN:]] + _acik_gunler(d, gun(simdi)))[-SERI_GUN:]
    haberler = sorted(reversed(d.haberler), key=lambda h: datetime.fromisoformat(h["zaman"]), reverse=True)
    return {
        "surum_sema": SURUM_SEMA,
        "guncelleme": simdi.astimezone(TZ).isoformat(timespec="seconds"),
        "yontem": {"surum": p["yontem_surum"],
                   **{k: p[k] for k in ("arastirma_commit", "model", "model_revizyon", "az_haber", "alpha", "mu_ref",
                                        "sigma_ref", "konu_listeleri", "filtreler")},
                   "filtre_notu": filtre_notu(p["filtreler"])},
        "dogrulama": {k: p["dogrulama"][k] for k in ("dogrulandi", "n", "tarih", "text_field")},
        "bugun": seri[-1],
        "dun": seri[-2],
        "seri": seri,
        "resmi": resmi["degerler"] if resmi else [],
        "resmi_kaynak": {k: resmi[k] for k in ("kaynak", "seri", "cekim_zamani")} if resmi else None,
        "resmi_endeksler": resmi.get("endeksler", []) if resmi else [],
        "haberler": haberler,
        "kapsam": {"bekleyen_damga": len(d.bekleyen), "birakilan_damga": d.birakilan, "kaynak": kaynak},
    }


def metne(d: dict) -> str:
    return json.dumps(d, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n"


# --- denetim ------------------------------------------------------------------------------------------
def _ister(kosul: bool, mesaj: str) -> None:
    if not kosul:
        raise SemaHatasi(f"canli.json: {mesaj}")


def _alanlar(d, ad: str, yer: str) -> None:
    _ister(isinstance(d, dict), f"{yer} nesne olmalı")
    fark = set(d) ^ ALANLAR[ad]
    _ister(not fark, f"{yer}: eksik ya da fazla alan: {', '.join(sorted(map(str, fark)))}")


def _sayi(v) -> bool:
    return not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(v)


def _tam(v) -> bool:
    return not isinstance(v, bool) and isinstance(v, int) and v >= 0


def _zaman(v, yer: str) -> datetime:
    try:
        t = datetime.fromisoformat(v)
    except (TypeError, ValueError):
        t = None
    _ister(t is not None and t.utcoffset() == timedelta(hours=3), f"{yer} TSİ (+03:00) ISO zaman olmalı")
    return t


def _gun_denetle(r, yer: str) -> date:
    _alanlar(r, "gun", yer)
    _ister(_sayi(r["deger"]) and _tam(r["n"]) and isinstance(r["gecici"], bool), f"{yer}: deger/n/gecici geçersiz")
    try:
        return date.fromisoformat(r["tarih"])
    except (TypeError, ValueError):
        raise SemaHatasi(f"canli.json: {yer}.tarih YYYY-AA-GG olmalı") from None


def _haber_denetle(h, yer: str) -> datetime:
    _alanlar(h, "haber", yer)
    _ister(isinstance(h["id"], str) and bool(h["id"]), f"{yer}.id metin olmalı")
    for k in ("yayinci", "baslik", "url"):
        _ister(h[k] is None or isinstance(h[k], str), f"{yer}.{k} metin ya da null olmalı")
    _ister(h["url"] is None or h["url"].startswith(("http://", "https://")), f"{yer}.url http/https olmalı")
    _ister(isinstance(h["olay_iklim"], bool) and isinstance(h["endekse_girdi"], bool), f"{yer}: bool alan geçersiz")
    _ister(h["neden"] is None or h["neden"] in NEDENLER, f"{yer}.neden bilinmiyor")
    _ister(h["endekse_girdi"] == (h["neden"] is None), f"{yer}: endekse_girdi ile neden çelişiyor")
    skorlu = h["neden"] in (None, PAZARTESI)
    _ister((type(h["etiket"]) is int and h["etiket"] in (-1, 0, 1)) if skorlu else h["etiket"] is None,
           f"{yer}.etiket geçersiz")
    _ister(isinstance(h["etki_metin"], str) and bool(h["etki_metin"]), f"{yer}.etki_metin metin olmalı")
    if h["etki_puan"] is None:
        _ister(h["endekse_girdi"] and h["etki_metin"] == BEKLEME, f"{yer}.etki_puan yalnız beklemede null olabilir")
    else:
        _ister(_sayi(h["etki_puan"]) and (h["endekse_girdi"] or h["etki_puan"] == 0), f"{yer}.etki_puan geçersiz")
    return _zaman(h["zaman"], f"{yer}.zaman")


def sema_denetle(d: dict) -> None:
    """Sözleşmeye uymayan ``canli.json`` için SemaHatasi (ValueError). Mesajlar haber içeriği taşımaz."""
    _alanlar(d, "kok", "kök")
    _ister(d["surum_sema"] == SURUM_SEMA, f"surum_sema {SURUM_SEMA} olmalı")
    an = _zaman(d["guncelleme"], "guncelleme")
    y = d["yontem"]
    _alanlar(y, "yontem", "yontem")
    _ister(all(_sayi(y[k]) for k in ("alpha", "mu_ref", "sigma_ref")), "yontem sayıları sonlu olmalı")
    _ister(isinstance(y["konu_listeleri"], dict) and isinstance(y["filtreler"], dict),
           "yontem.konu_listeleri ve filtreler nesne olmalı")
    _ister(isinstance(y["filtre_notu"], str) and bool(y["filtre_notu"]), "yontem.filtre_notu metin olmalı")
    _alanlar(d["dogrulama"], "dogrulama", "dogrulama")
    _ister(isinstance(d["dogrulama"]["dogrulandi"], bool), "dogrulama.dogrulandi bool olmalı")
    s = d["seri"]
    _ister(isinstance(s, list) and 2 <= len(s) <= SERI_GUN, f"seri 2–{SERI_GUN} günlük liste olmalı")
    gunler = [_gun_denetle(r, f"seri[{i}]") for i, r in enumerate(s)]
    _ister(all(b - a == BIR_GUN for a, b in zip(gunler, gunler[1:])), "seri kesintisiz günlerden oluşmalı")
    _ister(all(not r["gecici"] for r in s[:-2]), "yalnız bugün ve dün geçici olabilir")
    _ister(d["bugun"] == s[-1] and d["bugun"]["gecici"] and gunler[-1] == an.date(),
           "bugun, serinin geçici son günü ve güncelleme günü olmalı")
    _ister(d["dun"] == s[-2], "dun, serinin sondan ikinci günü olmalı")
    try:
        resmi_degerleri_denetle(d["resmi"])
        endeksleri_denetle(d["resmi_endeksler"])
    except ValueError as e:
        raise SemaHatasi(f"canli.json: {e}") from None
    if d["resmi_kaynak"] is not None:
        _alanlar(d["resmi_kaynak"], "resmi_kaynak", "resmi_kaynak")
    _ister(isinstance(d["haberler"], list), "haberler liste olmalı")
    z = [_haber_denetle(h, f"haberler[{i}]") for i, h in enumerate(d["haberler"])]
    _ister(all(a >= b for a, b in zip(z, z[1:])), "haberler en yeni üstte olmalı")
    _ister(all(t >= an - timedelta(hours=HABER_SAAT) for t in z), f"haberler son {HABER_SAAT} saatten olmalı")
    k = d["kapsam"]
    _alanlar(k, "kapsam", "kapsam")
    _ister(_tam(k["bekleyen_damga"]) and _tam(k["birakilan_damga"]) and k["kaynak"] in ("gkg", "doc"),
           "kapsam geçersiz")
