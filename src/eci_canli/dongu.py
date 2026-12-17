# Kaynak: sentiment-eci @ 573728c40059bb0bfa404ee93a5c6d62e0dc8d33
# Kaynak: sentiment-eci (yeni; araştırma karşılığı yok) @ 1eafb83
"""Güncelleme turu: çekim -> gün kapatma -> süzgeçler -> skor -> endeks -> durum ve canli.json.

``tur`` bir kez çalışır; ``guncelle`` uzun arayı en çok 6 saatlik adımlara böler. Tur yarıda kalırsa hiçbir
dosya değişmez (yazma en sonda ve atomiktir). Günlüklere yalnız sayılar yazılır.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path

from eci_canli import cikti as ck
from eci_canli import durum as dr
from eci_canli.akis import SECIM_DISI, TEKRAR, Suzgec
from eci_canli.durum import BIR_GUN, Durum, DurumHatasi
from eci_canli.endeks import _hafta_sonu, _pazartesi, bicim
from eci_canli.etiket import etiket
from eci_canli.filtre import EkSuzgec, konu_yukle, sablon_yukle, yabanci_yukle
from eci_canli.gkg import damga_zaman
from eci_canli.kimlik import url_kimlik
from eci_canli.konu import dosya_sha256, liste_yukle
from eci_canli.metin import ekonomi_mi, secim_yukle
from eci_canli.skor import SkorHatasi
from eci_canli.parametre import LISTE_FILTRELERI
from eci_canli.zaman import TZ, gec_mi, gun

KOK = Path(__file__).resolve().parents[2]
ORTUSME = timedelta(minutes=20)
ADIM = timedelta(hours=6)  # gün kesinleşmesi 06:00'da olduğundan daha uzun adım haberleri "geç" yapar
DAMGA_OMRU = timedelta(hours=24)
_HIC = re.compile(r"(?!)")


class ListeHatasi(ValueError):
    """Liste dosyası eksik, bozuk ya da sha256'sı parametredekinden farklı."""


@dataclass(frozen=True)
class Listeler:
    terimler: list[str]
    dislama: dict[str, list[str]]
    konular: dict[str, list[str]]
    ek: EkSuzgec | None  # ek süzgeçler; hepsi kapalıysa None


def filtre_listesi(canli: Path, ad: str, sha: str) -> Path:
    """``{ad}_v*.txt`` içinde sha256'sı verilen dosya; yoksa v1 (sha denetimi sonra hata verir)."""
    return next((p for p in sorted(canli.glob(f"{ad}_v*.txt")) if dosya_sha256(p) == sha), canli / f"{ad}_v1.txt")


def listeler_yukle(kok: Path, parametre: dict) -> Listeler:
    """``kok/config`` altındaki listeler; sha256'lar parametre dosyasıyla birebir aynı olmalı."""
    canli, topics = Path(kok) / "config" / "canli", Path(kok) / "config" / "topics"
    f = parametre["filtreler"]
    try:
        ek_yol = {k: filtre_listesi(canli, k, f[k]) for k in LISTE_FILTRELERI if f.get(k) is not None}
        terimler, dislama, sha = secim_yukle(canli)
        konular, konu_sha = liste_yukle(topics)
        sha = {**sha, **konu_sha, **{k: dosya_sha256(y) for k, y in ek_yol.items()}}
    except (OSError, ValueError) as e:
        raise ListeHatasi(f"liste yüklenemedi: {e}") from e
    beklenen = {**parametre["secim_listeleri"], **parametre["konu_listeleri"], **{k: f[k] for k in ek_yol}}
    farkli = sorted(k for k in set(sha) | set(beklenen) if sha.get(k) != beklenen.get(k))
    if farkli:
        raise ListeHatasi(f"liste sha256'sı parametre dosyasıyla uyuşmuyor: {', '.join(farkli)}")
    if not ek_yol:
        return Listeler(terimler, dislama, konular, None)
    sablonlar = sablon_yukle(ek_yol["sablon"]) if "sablon" in ek_yol else frozenset()
    yabanci, turkiye = yabanci_yukle(ek_yol["yabanci"]) if "yabanci" in ek_yol else (_HIC, _HIC)
    konu = konu_yukle(ek_yol["konu_disi"], terimler, dislama) if "konu_disi" in ek_yol else None
    return Listeler(terimler, dislama, konular, EkSuzgec(sablonlar, yabanci, turkiye, konu))


def _ilk_an(d: Durum) -> datetime:
    """Çekimin sürdüğü an: son damga; ilk turda son kapalı günün ertesi 00:00 TSİ."""
    return d.son_cekim or datetime.combine(d.endeks.kapali + BIR_GUN, time(0), tzinfo=TZ)


# --- endekse katma --------------------------------------------------------------------------------------
def _etki_yaz(satir: dict | None, etki: float) -> None:
    if satir is not None:  # 48 saatten eski satır listeden düşmüş olabilir
        satir.update(endekse_girdi=True, neden=None, etki_puan=etki, etki_metin=bicim(etki))


def _hafta_sonu_yaz(d: Durum, satirlar: dict[str, dict]) -> None:
    """pzt: pazartesi açıldıysa bekleyen hafta sonu satırlarına katılım etkilerini yazar."""
    for p in list(d.hafta_sonu):
        etkiler = d.endeks.bekleyen_etkiler(date.fromisoformat(p))
        if etkiler:
            for kimlik, etki in zip(d.hafta_sonu.pop(p), etkiler, strict=True):
                _etki_yaz(satirlar.get(kimlik), etki)


def _kat(d: Durum, satirlar: dict[str, dict], kimlik: str, g: date, s: int) -> None:
    """Günü kapanmamış haberi endekse, tampona ya da (pzt) hafta sonu kuyruğuna ekler."""
    e = d.endeks
    hafta_sonu = e.yontem == "pzt" and _hafta_sonu(g)
    if not hafta_sonu and g > e.kapali + BIR_GUN:
        d.tampon.append({"kimlik": kimlik, "gun": g.isoformat(), "etiket": s})
        satirlar[kimlik].update(endekse_girdi=True, neden=None, etki_puan=None, etki_metin=ck.BEKLEME)
        return
    etki = e.ekle(g, s)
    if hafta_sonu and e.acik != _pazartesi(g):
        d.hafta_sonu.setdefault(_pazartesi(g).isoformat(), []).append(kimlik)
        satirlar[kimlik].update(endekse_girdi=False, neden=ck.PAZARTESI)
        return
    _etki_yaz(satirlar.get(kimlik), etki)
    _hafta_sonu_yaz(d, satirlar)


def _gunleri_kapat(d: Durum, satirlar: dict[str, dict], simdi: datetime) -> int:
    """Kesinleşme saati geçmiş günleri (boş olanlar dahil) kapatır, sonraki günün tamponunu ekler."""
    e, adet = d.endeks, 0
    while gec_mi(g := e.kapali + BIR_GUN, simdi):
        n = ck.gun_n(e, g)
        satir = {"tarih": g.isoformat(), "deger": e.kapat(g), "n": n}
        d.seri.append(satir)
        d.gunluk.append(satir)
        _hafta_sonu_yaz(d, satirlar)
        ertesi = (g + BIR_GUN).isoformat()
        simdiki = [t for t in d.tampon if t["gun"] == ertesi]
        d.tampon = [t for t in d.tampon if t["gun"] != ertesi]
        for t in simdiki:
            _kat(d, satirlar, t["kimlik"], g + BIR_GUN, t["etiket"])
        adet += 1
    return adet


# --- haberler ---------------------------------------------------------------------------------------------
def _gun_kapali(d: Durum, g: date) -> bool:
    if d.endeks.yontem == "pzt" and _hafta_sonu(g):
        g = _pazartesi(g)
    return g <= d.endeks.kapali


def _suz(d: Durum, lst: Listeler, kayitlar: list[dict], basliklar_acik: bool, satirlar: dict[str, dict],
         sayac: Counter) -> list[tuple[str, date, str]]:
    """Yeni haberleri (zaman, url) sırasıyla süzer ve satırlarını yazar; skorlanacakları döndürür."""
    suzgec = Suzgec(lst.terimler, lst.dislama, lst.konular, d.kopya, set(d.gorulen))
    giren = []
    for k in sorted(kayitlar, key=lambda k: (k["zaman"], k["url"])):
        url, baslik, g, olay = k["url"], k["baslik"], gun(k["zaman"]), False
        try:
            kimlik = url_kimlik(url)
        except ValueError:  # çözülemeyen adres (ör. bozuk IPv6): haber tanımlanamaz
            sayac["bozuk_url"] += 1
            continue
        if _gun_kapali(d, g):  # geç gelen haber kopya ve konu denetimine girmez
            if not ekonomi_mi(baslik, lst.terimler, lst.dislama):
                neden = SECIM_DISI
            elif kimlik in suzgec.gorulen:
                neden = TEKRAR
            else:
                suzgec.gorulen.add(kimlik)
                neden = ck.GEC
        else:
            r = suzgec.isle(url, baslik, k["zaman"])
            neden, olay = r["neden"], r["olay_iklim"]
            if neden is None and lst.ek is not None:
                neden = lst.ek.neden(baslik, k["yayinci"])
        sayac[neden or "giren"] += 1
        if neden in (SECIM_DISI, TEKRAR):
            continue
        d.gorulen.append(kimlik)
        satir = {"id": kimlik, "zaman": k["zaman"].astimezone(TZ).isoformat(timespec="seconds"),
                 "yayinci": k["yayinci"] if isinstance(k["yayinci"], str) else None,
                 "baslik": baslik if basliklar_acik else None,
                 "url": url if url.startswith(("http://", "https://")) else None, "etiket": None,
                 "endekse_girdi": False, "neden": neden, "etki_puan": 0.0, "etki_metin": bicim(0.0),
                 "olay_iklim": olay}
        d.haberler.append(satir)
        satirlar[kimlik] = satir
        if neden is None:
            giren.append((kimlik, g, baslik))
    return giren


def _skorla(skorlayici, basliklar: list[str]) -> list[float]:
    if not basliklar:
        return []
    p = [float(x) for x in skorlayici(basliklar)]
    if len(p) != len(basliklar) or not all(math.isfinite(x) and 0.0 <= x <= 1.0 for x in p):
        raise SkorHatasi("skorlayıcı geçersiz skor döndürdü")
    return [round(x, 6) for x in p]


def _damgalari_isle(d: Durum, c, simdi: datetime) -> None:
    """Bekleyen damgaları ve yüksek-su işaretini günceller (GKG turu); DOC turunda yalnız DOC işaretini."""
    if c.kaynak != "gkg":
        d.son_doc = simdi.astimezone(TZ)  # sonraki DOC penceresi büyümesin; GKG işareti ilerlemez
        return
    # İşaretten eski olup beklemeyen damga 20 dk örtüşmeyle yeniden listelenmiştir: ya okunmuş ya bırakılmıştır.
    yok = [x for x in sorted(c.basarisiz)
           if x in d.bekleyen or d.son_cekim is None or damga_zaman(x) > d.son_cekim]
    d.bekleyen = [x for x in yok if simdi - damga_zaman(x) <= DAMGA_OMRU]
    d.birakilan += len(yok) - len(d.bekleyen)
    if c.son_damga is not None:
        d.son_cekim = max(d.son_cekim or c.son_damga, c.son_damga)


def tur(parametre: dict, durum_dizini: Path, cikti: Path, simdi: datetime, cekici, skorlayici,
        resmi: dict | None, *, listeler: Listeler | None = None, tohum: list[dict] | None = None) -> dict:
    """Tek güncelleme turu; sayılardan oluşan özet döndürür.

    ``cekici(baslangic, bitis, bekleyen, doc_baslangic) -> cekim.Cekim``; ``skorlayici(basliklar) -> p_pos``;
    ``resmi``: ``resmi.json`` içeriği ya da None. ``tohum`` (başlangıç serisi) yalnız durum boşken gerekir.
    """
    lst = listeler if listeler is not None else listeler_yukle(KOK, parametre)
    d = dr.oku(durum_dizini, parametre) or dr.yeni(parametre, tohum)
    if gun(simdi) <= d.endeks.kapali:
        raise DurumHatasi(f"tur zamanı ({gun(simdi)}) son kapanan günden ({d.endeks.kapali}) sonra olmalı")
    baslangic = d.son_cekim - ORTUSME if d.son_cekim else _ilk_an(d)
    doc_baslangic = max(baslangic, d.son_doc - ORTUSME) if d.son_doc else baslangic
    c = cekici(baslangic, simdi, list(d.bekleyen), doc_baslangic)

    # Gelebilecek en eski haberin 48 saatlik penceresi korunur: simdi'ye göre temizlemek, uzun adımda ve geç
    # gelen dosyada pencere içindeki liderleri silerdi.
    d.kopya.temizle(min([baslangic, simdi, *map(damga_zaman, d.bekleyen)]))
    _damgalari_isle(d, c, simdi)
    d.son_tur = simdi.astimezone(TZ)
    if not parametre["basliklar_acik"]:
        for h in d.haberler:
            h["baslik"] = None
    satirlar = {h["id"]: h for h in d.haberler}
    sayac: Counter = Counter()
    kapanan = _gunleri_kapat(d, satirlar, simdi)
    giren = _suz(d, lst, c.kayitlar, parametre["basliklar_acik"], satirlar, sayac)
    for (kimlik, g, _), p in zip(giren, _skorla(skorlayici, [b for _, _, b in giren]), strict=True):
        s = etiket(p, parametre["filtreler"]["notr_yarim"])
        satirlar[kimlik]["etiket"] = s
        _kat(d, satirlar, kimlik, g, s)
    alt = simdi - timedelta(hours=ck.HABER_SAAT)
    d.haberler = [h for h in d.haberler if datetime.fromisoformat(h["zaman"]) >= alt]

    canli = ck.canli_json(parametre, d, simdi, c.kaynak, resmi)
    ck.sema_denetle(canli)
    *once, son = [(Path(durum_dizini) / ad, icerik) for ad, icerik in dr.dosyalar(d, parametre).items()]
    dr.atomik_yaz([*once, (Path(cikti), ck.metne(canli)), son])
    return {"kayit": len(c.kayitlar), "secim_disi": sayac[SECIM_DISI], "tekrar": sayac[TEKRAR],
            "bozuk_url": sayac["bozuk_url"], "endekse_giren": len(giren),
            "endekse_girmeyen": sum(sayac[n] for n in ck.NEDENLER), "gec_gelen": sayac[ck.GEC],
            "kapanan_gun": kapanan, "bekleyen_damga": len(d.bekleyen), "birakilan_damga": d.birakilan,
            "kaynak": c.kaynak}


# --- uzun ara ------------------------------------------------------------------------------------------------
def adimlar(d: Durum, simdi: datetime) -> list[datetime]:
    """Turların bitiş anları: en çok 6 saatlik adımlar, sonuncusu ``simdi``. Son işlenen tura kadar olan ara
    adımlar atlanır: DOC yedeği GKG işaretini ilerletmez, yinelenen adım canli.json'u geriye götürürdü."""
    t, sonuc = _ilk_an(d) + ADIM, []
    while t < simdi:
        if d.son_tur is None or t > d.son_tur:
            sonuc.append(t.astimezone(TZ))
        t += ADIM
    return [*sonuc, simdi]


def tohum_oku(yol: Path) -> list[dict]:
    try:
        return json.loads(Path(yol).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise DurumHatasi(f"başlangıç serisi okunamadı: {yol} ({type(e).__name__})") from e


def guncelle(parametre: dict, durum_dizini: Path, cikti: Path, simdi: datetime, cekici, skorlayici,
             resmi: dict | None, *, liste_kok: Path, tohum_yolu: Path, yaz=print) -> None:
    """``simdi``'ye kadar gereken turları çalıştırır; her adım durumu yazar, kesilirse oradan sürer."""
    listeler = listeler_yukle(liste_kok, parametre)
    d, tohum = dr.oku(durum_dizini, parametre), None
    if d is None:
        tohum = tohum_oku(tohum_yolu)
        d = dr.yeni(parametre, tohum)
    anlar = adimlar(d, simdi)
    for i, an in enumerate(anlar, 1):
        o = tur(parametre, durum_dizini, cikti, an, cekici, skorlayici, resmi, listeler=listeler, tohum=tohum)
        yaz(f"adım {i}/{len(anlar)} ({an.astimezone(TZ):%Y-%m-%d %H:%M} TSİ, {o['kaynak']}): kayıt {o['kayit']}; "
            f"endekse giren {o['endekse_giren']}; girmeyen {o['endekse_girmeyen']} (geç {o['gec_gelen']}); "
            f"tekrar {o['tekrar']}; seçim dışı {o['secim_disi']}; kapanan gün {o['kapanan_gun']}; "
            f"bekleyen dosya {o['bekleyen_damga']}; bırakılan {o['birakilan_damga']}", flush=True)
