# Kaynak: sentiment-eci @ 935b83e87f2f8ed5dcf314d9b1ed78810ff18e39
# Kaynak: sentiment-eci src/eci/select.py @ 5da5d12; değiştirirken eşdeğerlik testini güncelle
"""Metin normalizasyonu ve terim listesi okuma (select._normalise/_load_terms kopyası)."""
from __future__ import annotations

import hashlib
import re
import unicodedata
from pathlib import Path


def normalise(text: str) -> str:
    # Önce NFC: "I"+U+0307 (NFD "İ") -> "İ". Sonra casefold'dan önce "I" -> "ı", "İ" -> "i"
    # (aksi halde "İ" casefold'da "i̇" olur). str.lower()'dan gelen "i̇" (i+U+0307) de "i"ye indirilir.
    # Pilot anlık görüntüsünde U+0307 içeren ve NFC olmayan metin sayısı 0'dır; araştırma çıktıları değişmez.
    t = unicodedata.normalize("NFC", text).replace("I", "ı").replace("İ", "i").casefold()
    return t.replace("i\u0307", "i")


def load_terms(raw: str) -> list[str]:
    terms = []
    for line in raw.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        terms.append(normalise(s))
    return terms


def anahtar_kelime(baslik: str, terimler: list[str]) -> bool:
    """keyword_filter ile aynı altdizge eşleşmesi, yalnızca başlıkta; terimler load_terms'ten gelir."""
    t = normalise(baslik)
    return any(term in t for term in terimler)


BASLIK_ONEKI = "# Kaynak: sentiment-eci @"


def load_dislama(raw: str, terimler: list[str]) -> dict[str, list[str]]:
    """`<terim> | <dışlayıcı, ...>` satırlarını okur; terim anahtar listesinde (ya da "*") olmalı.

    Dışlayıcı sözdizimi: düz sözcük/ifade sözcük BAŞI eşleşir ("maç" -> "maçta", "amaç" değil);
    sonu `$` ile biten dışlayıcı yalnızca TAM sözcük olarak eşleşir ("konser$" -> "konser", "konserve" değil).
    Koruyucu: `!` önekli öğe ("!ekonomik cinayet") dışlayıcı sayılmaz; aynı terimin (anahtar) dışlayıcı listesinde
    koruyucuyla eşleşen bir ifade başlıkta varsa o listenin dışlayıcıları o başlık için yok sayılır (aynı sözcük-başı/`$`
    kuralı). Koruyucu listede "!" önekiyle saklanır; kapsamı aynı terimin tüm satırlarıdır ("*" için yalnızca genel liste,
    terime özgü dışlayıcılara etki etmez). Bir satırda en az bir gerçek dışlayıcı bulunmalıdır.
    """
    sonuc: dict[str, list[str]] = {}
    for no, line in enumerate(raw.splitlines(), 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        terim, ayirac, sag = s.partition("|")
        terim = normalise(terim.strip())
        dislayicilar = [normalise(x.strip()) for x in sag.split(",") if x.strip()]
        if not ayirac or not terim or not any(d != "!" and not d.startswith("!") for d in dislayicilar):
            raise ValueError(f"dışlama listesi satır {no}: biçim '<terim> | <dışlayıcı1>, <dışlayıcı2>' olmalı: {s!r}")
        if terim != "*" and terim not in terimler:
            raise ValueError(f"dışlama listesi satır {no}: bilinmeyen terim (anahtar listesinde yok): {terim!r}")
        mevcut = sonuc.setdefault(terim, [])
        mevcut.extend(d for d in dislayicilar if d not in mevcut)
    return sonuc


def _eslesir(t: str, d: str) -> bool:
    tam = d.endswith("$")
    return bool(re.search(r"(?<!\w)" + re.escape(d[:-1] if tam else d) + (r"(?!\w)" if tam else ""), t))


def _dislayici_var(t: str, dislayicilar: list[str]) -> bool:
    """Dışlayıcılardan biri başlıkta var ve listenin hiçbir koruyucusu (`!`) başlıkta yok."""
    if any(d.startswith("!") and _eslesir(t, d[1:].strip()) for d in dislayicilar):
        return False
    for d in dislayicilar:
        if not d.startswith("!") and _eslesir(t, d):
            return True
    return False


def ekonomi_mi(baslik: str, terimler: list[str], dislama: dict[str, list[str]]) -> bool:
    """En az bir anahtar terim altdizge olarak eşleşir ve o terimin (+ "*") dışlayıcıları başlıkta yoktur."""
    t = normalise(baslik)
    genel = dislama.get("*", [])
    for term in terimler:
        if term in t and not _dislayici_var(t, dislama.get(term, [])) and not _dislayici_var(t, genel):
            return True
    return False


def _sha_baytlari(yol: Path) -> bytes:
    try:
        veri = yol.read_bytes()
    except OSError as e:
        raise ValueError(f"liste dosyası okunamadı: {yol} ({e.strerror or e})") from e
    ilk, ayirac, kalan = veri.partition(b"\n")
    if ilk.lstrip(b"\xef\xbb\xbf").startswith(BASLIK_ONEKI.encode("utf-8")):
        veri = kalan if ayirac else b""
    return veri


def secim_yukle_yollar(anahtar: Path, dislama: Path) -> tuple[list[str], dict[str, list[str]], dict[str, str]]:
    """Açık dosya yollarıyla yükler; eksik dosya, boş liste ya da bozuk satırda ValueError."""
    va, vd = _sha_baytlari(Path(anahtar)), _sha_baytlari(Path(dislama))
    terimler = load_terms(va.decode("utf-8-sig"))
    if not terimler:
        raise ValueError(f"anahtar listesi boş: {anahtar}")
    sozluk = load_dislama(vd.decode("utf-8-sig"), terimler)
    return terimler, sozluk, {
        "ekonomi_anahtar": hashlib.sha256(va).hexdigest(),
        "ekonomi_dislama": hashlib.sha256(vd).hexdigest(),
    }


def secim_yukle(dizin: Path, surum: str = "v1") -> tuple[list[str], dict[str, list[str]], dict[str, str]]:
    """Anahtar + dışlama dosyalarını yükler; {"ekonomi_anahtar": sha256, "ekonomi_dislama": sha256} döner."""
    dizin = Path(dizin)
    return secim_yukle_yollar(dizin / f"ekonomi_anahtar_{surum}.txt", dizin / f"ekonomi_dislama_{surum}.txt")
