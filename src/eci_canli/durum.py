# Kaynak: sentiment-eci @ 49f13ea21028fc441e89acfdca1654e05800bb53
# Kaynak: sentiment-eci (yeni; araştırma karşılığı yok) @ 1eafb83
"""Canlı akışın kalıcı durumu: okuma, sıfırdan kurma ve atomik yazma.

``endeks.json`` en son yeniden adlandırılır ve görülen kimlik sayısını taşır. Yazma yarıda kesilirse diğer
dosyalardaki fazla satırlar okurken ayıklanır; tur aynen yinelenebilir.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from eci_canli.endeks import EndeksDurumu
from eci_canli.gkg import damga_zaman
from eci_canli.kopya import KopyaBellegi

SURUM = 1
KIMLIK_DISI = ("dogrulama", "basliklar_acik")  # değişmeleri durumu geçersiz kılmaz
SERI_BASLIK = "tarih,deger,n"
BIR_GUN = timedelta(days=1)


class DurumHatasi(ValueError):
    """Durum dosyaları bozuk, parametreyle uyumsuz ya da kurulamıyor."""


@dataclass
class Durum:
    endeks: EndeksDurumu  # ``kapali`` her zaman doludur (başta ewa_baslangic.tarih)
    seri: list[dict]  # kapanan günler, tohum dahil: {tarih, deger, n}
    kopya: KopyaBellegi = field(default_factory=KopyaBellegi)
    gunluk: list[dict] = field(default_factory=list)  # yalnız canlı kapanan günler
    gorulen: list[str] = field(default_factory=list)  # URL kimlikleri, geliş sırasıyla
    haberler: list[dict] = field(default_factory=list)  # canli.json haber satırları, geliş sırasıyla
    son_cekim: datetime | None = None  # GKG yüksek-su işareti
    son_doc: datetime | None = None  # son başarılı DOC çekiminin bitişi
    son_tur: datetime | None = None  # son işlenen turun anı (``simdi``)
    bekleyen: list[str] = field(default_factory=list)  # yeniden denenecek damgalar
    birakilan: int = 0
    tampon: list[dict] = field(default_factory=list)  # {kimlik, gun, etiket}: önceki gün kapanınca katılacak
    hafta_sonu: dict[str, list[str]] = field(default_factory=dict)  # pzt: pazartesi -> bekleyen kimlikler


def parametre_kimligi(parametre: dict) -> str:
    p = {k: v for k, v in parametre.items() if k not in KIMLIK_DISI}
    return hashlib.sha256(json.dumps(p, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def seri_denetle(seri: list[dict], son: date) -> None:
    """{tarih, deger, n} satırları boşluksuz günlerdir ve ``son`` gününde biter."""
    if not isinstance(seri, list) or not seri:
        raise ValueError("seri boş")
    for i, r in enumerate(seri):
        if set(r) != {"tarih", "deger", "n"}:
            raise ValueError("seri satırı {tarih, deger, n} içermeli")
        if date.fromisoformat(r["tarih"]) != son - (len(seri) - 1 - i) * BIR_GUN:
            raise ValueError(f"seri {son} gününde biten kesintisiz günlerden oluşmalı")
        if isinstance(r["deger"], bool) or not isinstance(r["deger"], (int, float)) or not math.isfinite(r["deger"]):
            raise ValueError("seri değeri sonlu bir sayı olmalı")
        if isinstance(r["n"], bool) or not isinstance(r["n"], int) or r["n"] < 0:
            raise ValueError("seri n değeri negatif olmayan tamsayı olmalı")


def yeni(parametre: dict, tohum: list[dict] | None) -> Durum:
    """Sıfırdan durum: EWA ``ewa_baslangic``'tan, kapanmış günler ``tohum``'dan."""
    b = parametre["ewa_baslangic"]
    e = EndeksDurumu(parametre["az_haber"], parametre["alpha"], parametre["mu_ref"], parametre["sigma_ref"],
                     b["E"], b["S"], b["M"])
    e.kapali = date.fromisoformat(b["tarih"])
    try:
        seri_denetle(tohum, e.kapali)
        if abs(tohum[-1]["deger"] - e.deger()) > 1e-6:
            raise ValueError("son değer ewa_baslangic ile uyuşmuyor")
    except (ValueError, TypeError) as h:
        raise DurumHatasi(f"başlangıç serisi kullanılamıyor: {h}") from h
    return Durum(endeks=e, seri=[dict(r) for r in tohum])


def _csv_yaz(satirlar: list[dict]) -> str:
    return "".join([SERI_BASLIK + "\n", *(f"{r['tarih']},{float(r['deger'])!r},{r['n']}\n" for r in satirlar)])


def _csv_oku(metin: str) -> list[dict]:
    bas, *satirlar = metin.split("\n")
    if bas != SERI_BASLIK:
        raise ValueError("csv başlığı beklenen biçimde değil")
    return [{"tarih": t, "deger": float(v), "n": int(n)} for t, v, n in (s.split(",") for s in satirlar if s)]


def _json(d) -> str:
    return json.dumps(d, ensure_ascii=False, sort_keys=True, allow_nan=False)


def oku(dizin: Path, parametre: dict) -> Durum | None:
    """``endeks.json`` yoksa None; varsa ama bir dosya bozuksa ya da parametre değiştiyse DurumHatasi."""
    dizin = Path(dizin)

    def metin(ad: str) -> str:
        return (dizin / ad).read_text(encoding="utf-8")

    try:
        ham = metin("endeks.json")
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as h:
        raise DurumHatasi(f"durum okunamadı: {dizin / 'endeks.json'} ({type(h).__name__})") from h
    ad = "endeks.json"
    try:
        u = json.loads(ham)
        if u["surum"] != SURUM:
            raise ValueError("bilinmeyen durum sürümü")
        if u["parametre"] != parametre_kimligi(parametre):
            raise DurumHatasi("parametre değişti; durum yeniden kurulmalı")
        e = EndeksDurumu.yukle(u["endeks"])
        if e.kapali is None:
            raise ValueError("son kapanan gün yok")
        for x in u["bekleyen_damga"]:
            damga_zaman(x)
        anlar = {k: datetime.fromisoformat(u[k]) if u[k] else None for k in ("son_cekim", "son_doc", "son_tur")}
        son_gun = e.kapali.isoformat()
        ad = "gorulen.txt"
        gorulen = metin(ad).split()[:u["gorulen_n"]]
        if len(gorulen) != u["gorulen_n"]:
            raise ValueError("kimlik sayısı eksik")
        kume = set(gorulen)
        ad = "kopya.json"
        kopya = KopyaBellegi()
        kopya.yukle({"kayit": [r for r in json.loads(metin(ad))["kayit"] if r["kimlik"] in kume]})
        ad = "haberler.jsonl"
        haberler = [h for h in (json.loads(s) for s in metin(ad).split("\n") if s) if h["id"] in kume]
        ad = "seri.csv"
        seri = [r for r in _csv_oku(metin(ad)) if r["tarih"] <= son_gun]
        seri_denetle(seri, e.kapali)
        ad = "gunluk.csv"
        gunluk = [r for r in _csv_oku(metin(ad)) if r["tarih"] <= son_gun]
        return Durum(endeks=e, seri=seri, kopya=kopya, gunluk=gunluk, gorulen=gorulen, haberler=haberler,
                     **anlar, bekleyen=list(u["bekleyen_damga"]), birakilan=int(u["birakilan_damga"]),
                     tampon=list(u["tampon"]), hafta_sonu=dict(u["hafta_sonu"]))
    except DurumHatasi:
        raise
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as h:
        raise DurumHatasi(f"durum dosyası bozuk: {dizin / ad} ({type(h).__name__})") from h


def dosyalar(d: Durum, parametre: dict) -> dict[str, str]:
    """Dosya adı -> içerik; ``endeks.json`` sondadır."""
    return {
        "gorulen.txt": "".join(f"{k}\n" for k in d.gorulen),
        "kopya.json": _json(d.kopya.durum()) + "\n",
        "haberler.jsonl": "".join(_json(h) + "\n" for h in d.haberler),
        "seri.csv": _csv_yaz(d.seri),
        "gunluk.csv": _csv_yaz(d.gunluk),
        "endeks.json": _json({
            "surum": SURUM, "parametre": parametre_kimligi(parametre), "endeks": d.endeks.durum(),
            **{k: t.isoformat() if (t := getattr(d, k)) else None for k in ("son_cekim", "son_doc", "son_tur")},
            "bekleyen_damga": d.bekleyen,
            "birakilan_damga": d.birakilan, "gorulen_n": len(d.gorulen), "tampon": d.tampon,
            "hafta_sonu": d.hafta_sonu}) + "\n",
    }


def atomik_yaz(icerikler: list[tuple[Path, str]]) -> None:
    """Önce bütün geçici dosyaları yazar, sonra verilen sırayla yeniden adlandırır."""
    gecici = []
    try:
        for yol, metin in icerikler:
            yol = Path(yol)
            yol.parent.mkdir(parents=True, exist_ok=True)
            tmp = yol.with_name(f"{yol.name}.{os.getpid()}.tmp")
            gecici.append((tmp, yol))
            tmp.write_text(metin, encoding="utf-8", newline="\n")
        for tmp, yol in gecici:
            os.replace(tmp, yol)
    finally:
        for tmp, _ in gecici:
            tmp.unlink(missing_ok=True)
