# Kaynak: sentiment-eci @ 769539c6152e9a4839e9360ab9fd34061060aaae
# Kaynak: sentiment-eci src/eci/topics.py @ 5da5d12; değiştirirken eşdeğerlik testini güncelle
"""Sürümlü anahtar kelime listeleriyle konu işaretleri (yalnızca başlık)."""
from __future__ import annotations

import hashlib
from pathlib import Path

from eci_canli.metin import load_terms, normalise

KONULAR = ("ekonomi_disi", "olay_iklim", "guven_anket", "resmi_veri")
BASLIK_ONEKI = "# Kaynak: sentiment-eci @"


def konu_isaretleri(baslik: str, listeler: dict[str, list[str]]) -> dict[str, bool]:
    t = normalise(baslik)
    return {k: any(term in t for term in listeler[k]) for k in KONULAR}


def baslik_at(veri: bytes) -> bytes:
    """Varsa ilk satırdaki eşitleme başlığını çıkarır (sha256 bu bayt dizisi üzerinden hesaplanır)."""
    ilk, ayirac, kalan = veri.partition(b"\n")
    if ilk.lstrip(b"\xef\xbb\xbf").startswith(BASLIK_ONEKI.encode("utf-8")):
        return kalan if ayirac else b""
    return veri


def dosya_sha256(yol: Path) -> str:
    """``liste_yukle`` ile aynı kural: eşitleme başlığı hariç dosya baytlarının sha256'sı."""
    return hashlib.sha256(baslik_at(Path(yol).read_bytes())).hexdigest()


def liste_yukle(
    dizin: Path, surum: str = "v1"
) -> tuple[dict[str, list[str]], dict[str, str]]:
    """Dönüş: ({konu: normalize terimler}, {konu: sha256}).

    sha256, dosya baytlarından (varsa) ilk satırdaki eşitleme başlığı çıkarıldıktan sonra hesaplanır;
    araştırma dosyalarında bu satır yoktur, bu yüzden sha topic_flags metasıyla aynıdır.
    """
    listeler: dict[str, list[str]] = {}
    shalar: dict[str, str] = {}
    for konu in KONULAR:
        yol = Path(dizin) / f"{konu}_{surum}.txt"
        veri = yol.read_bytes()
        veri = baslik_at(veri)
        terimler = load_terms(veri.decode("utf-8-sig"))
        if not terimler:
            raise ValueError(f"konu listesi boş: {yol}")
        listeler[konu] = terimler
        shalar[konu] = hashlib.sha256(veri).hexdigest()
    return listeler, shalar


def neden(
    isaretler: dict[str, bool], ana_dislama: tuple[str, ...] = ("ekonomi_disi", "guven_anket")
) -> str | None:
    if isaretler.get("ekonomi_disi") and "ekonomi_disi" in ana_dislama:
        return "konu dışı"
    if isaretler.get("guven_anket") and "guven_anket" in ana_dislama:
        return "güven/anket"
    return None
