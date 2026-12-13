# Kaynak: sentiment-eci @ 935b83e87f2f8ed5dcf314d9b1ed78810ff18e39
# Kaynak: sentiment-eci (yeni; araştırma karşılığı yok) @ ea200e3; değiştirirken eşdeğerlik testini güncelle
"""canli-parametre.json: şema, yazma ve okuma (tasarım notu §2, §4).

Dosya başlık metni içermez. ``basliklar_acik`` verilmezse ``False`` yazılır.
"""
from __future__ import annotations

import json
import math
from datetime import date
from pathlib import Path

SURUM_SEMA = 3  # 2: skorlama alanı (batch, iş parçacığı, sıralama; canlı akış araştırmayla aynı skorlar); 3: filtreler
YONTEMLER = ("yok", "nw", "pzt")
ALANLAR = ("surum_sema", "yontem_surum", "arastirma_commit", "model", "model_revizyon", "az_haber", "alpha",
           "mu_ref", "sigma_ref", "referans", "ewa_baslangic", "konu_listeleri", "secim_listeleri",
           "basliklar_acik", "dogrulama", "skorlama", "filtreler")
SECIM_ANAHTARLARI = ("ekonomi_anahtar", "ekonomi_dislama")
FILTRE_ANAHTARLARI = ("sablon", "yabanci", "notr_yarim")
LISTE_FILTRELERI = ("sablon", "yabanci", "konu_disi")  # konu_disi isteğe bağlı (v4)
SKORLAMA_ANAHTARLARI = ("batch_size", "torch_threads", "siralama", "max_len")


class ParametreHatasi(ValueError):
    """Parametre dosyası eksik, bozuk ya da şemaya uymuyor."""


def _sayi(d: dict, k: str, yer: str) -> float:
    v = d.get(k)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ParametreHatasi(f"{yer}{k} sonlu bir sayı olmalı")
    return float(v)


def _tarih(v, ad: str) -> None:
    try:
        date.fromisoformat(v)
    except (TypeError, ValueError) as e:
        raise ParametreHatasi(f"{ad} YYYY-AA-GG biçiminde olmalı: {v!r}") from e


def _sha(v, ad: str) -> None:
    if not (isinstance(v, str) and len(v) == 64 and all(c in "0123456789abcdef" for c in v)):
        raise ParametreHatasi(f"{ad} 64 karakterlik sha256 olmalı")


def dogrula(p: dict) -> dict:
    """Şemayı denetler; sorun varsa ParametreHatasi (Türkçe). Geçerli sözlüğü döndürür."""
    if not isinstance(p, dict):
        raise ParametreHatasi("parametre dosyası bir JSON nesnesi olmalı")
    eksik = [k for k in ALANLAR if k not in p]
    if eksik:
        raise ParametreHatasi(f"eksik alan: {', '.join(eksik)}")
    fazla = sorted(set(p) - set(ALANLAR))
    if fazla:
        raise ParametreHatasi(f"bilinmeyen alan: {', '.join(fazla)}")
    if p["surum_sema"] != SURUM_SEMA:
        raise ParametreHatasi(f"surum_sema {SURUM_SEMA} olmalı")
    for k in ("yontem_surum", "model", "model_revizyon"):
        if not isinstance(p[k], str) or not p[k]:
            raise ParametreHatasi(f"{k} boş olmayan metin olmalı")
    if p["arastirma_commit"] is not None and not isinstance(p["arastirma_commit"], str):
        raise ParametreHatasi("arastirma_commit metin ya da null olmalı")
    if p["az_haber"] not in YONTEMLER:
        raise ParametreHatasi(f"az_haber şunlardan biri olmalı: {', '.join(YONTEMLER)}")
    if not 0.0 < _sayi(p, "alpha", "") <= 1.0:
        raise ParametreHatasi("alpha (0, 1] aralığında olmalı")
    _sayi(p, "mu_ref", "")
    if not _sayi(p, "sigma_ref", "") > 0.0:
        raise ParametreHatasi("sigma_ref pozitif olmalı")
    r = p["referans"]
    if not isinstance(r, dict) or {"baslangic", "bitis", "snapshot"} - set(r):
        raise ParametreHatasi("referans {baslangic, bitis, snapshot} içermeli")
    _tarih(r["baslangic"], "referans.baslangic")
    _tarih(r["bitis"], "referans.bitis")
    if not isinstance(r["snapshot"], str) or not r["snapshot"]:
        raise ParametreHatasi("referans.snapshot boş olmamalı")
    e = p["ewa_baslangic"]
    if not isinstance(e, dict) or {"tarih", "E", "S", "M"} - set(e):
        raise ParametreHatasi("ewa_baslangic {tarih, E, S, M} içermeli")
    _tarih(e["tarih"], "ewa_baslangic.tarih")
    _sayi(e, "E", "ewa_baslangic.")
    if p["az_haber"] == "nw":
        _sayi(e, "S", "ewa_baslangic.")
        if not _sayi(e, "M", "ewa_baslangic.") > 0.0:
            raise ParametreHatasi("nw yönteminde ewa_baslangic.M pozitif olmalı")
    for ad in ("konu_listeleri", "secim_listeleri"):
        d = p[ad]
        if not isinstance(d, dict) or not d:
            raise ParametreHatasi(f"{ad} boş olmayan {{ad: sha256}} olmalı")
        for k, v in d.items():
            _sha(v, f"{ad}.{k}")
    if set(p["secim_listeleri"]) != set(SECIM_ANAHTARLARI):
        raise ParametreHatasi(f"secim_listeleri yalnız {', '.join(SECIM_ANAHTARLARI)} içermeli")
    if not isinstance(p["basliklar_acik"], bool):
        raise ParametreHatasi("basliklar_acik true/false olmalı")
    d = p["dogrulama"]
    if not isinstance(d, dict) or {"dogrulandi", "n", "tarih", "text_field"} - set(d):
        raise ParametreHatasi("dogrulama {dogrulandi, n, tarih, text_field} içermeli")
    if not isinstance(d["dogrulandi"], bool):
        raise ParametreHatasi("dogrulama.dogrulandi true/false olmalı")
    if d["dogrulandi"] and (d["text_field"] != "title" or not isinstance(d["n"], int) or d["n"] < 200):
        raise ParametreHatasi("dogrulandi true için text_field 'title' ve n >= 200 gerekir")
    if d["dogrulandi"]:
        _tarih(d["tarih"], "dogrulama.tarih")
    s = p["skorlama"]
    if not isinstance(s, dict) or set(s) != set(SKORLAMA_ANAHTARLARI):
        raise ParametreHatasi(f"skorlama yalnız {{{', '.join(SKORLAMA_ANAHTARLARI)}}} içermeli")
    for k in ("batch_size", "torch_threads", "max_len"):
        if isinstance(s[k], bool) or not isinstance(s[k], int) or s[k] < 1:
            raise ParametreHatasi(f"skorlama.{k} pozitif tamsayı olmalı")
    if s["siralama"] != "uzunluk_kararli":
        raise ParametreHatasi("skorlama.siralama 'uzunluk_kararli' olmalı")
    f = p["filtreler"]
    if not isinstance(f, dict) or set(f) - {"konu_disi"} != set(FILTRE_ANAHTARLARI):
        raise ParametreHatasi(f"filtreler yalnız {{{', '.join(FILTRE_ANAHTARLARI)}}} içermeli")
    for k in LISTE_FILTRELERI:
        if f.get(k) is not None:
            _sha(f[k], f"filtreler.{k}")
    if not 0.0 <= _sayi(f, "notr_yarim", "filtreler.") < 0.5:
        raise ParametreHatasi("filtreler.notr_yarim [0, 0,5) aralığında olmalı")
    return p


def parametre_yaz(yol: Path, **alanlar) -> dict:
    """Şemayı denetleyip JSON yazar (anahtarlar sıralı). ``surum_sema`` ve ``basliklar_acik`` varsayılanlıdır."""
    p = {"surum_sema": SURUM_SEMA, "basliklar_acik": False, **alanlar}
    dogrula(p)
    yol = Path(yol)
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text(json.dumps(p, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return p


def parametre_oku(yol: Path) -> dict:
    try:
        p = json.loads(Path(yol).read_text(encoding="utf-8"))
    except OSError as e:
        raise ParametreHatasi(f"parametre dosyası okunamadı: {yol} ({e.strerror or e})") from e
    except ValueError as e:
        raise ParametreHatasi(f"parametre dosyası geçerli JSON değil: {yol}") from e
    return dogrula(p)
