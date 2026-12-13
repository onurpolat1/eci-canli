# Kaynak: sentiment-eci @ 935b83e87f2f8ed5dcf314d9b1ed78810ff18e39
# Kaynak: sentiment-eci scripts/canli_v2_oynat.py @ 28d66b6; değiştirirken eşdeğerlik testini güncelle
"""canli-baslik-v2 ek süzgeçleri: şablon ve yabancı ekonomi (plan §16.9).

Yalnız ``Suzgec.isle`` sonucu ``neden is None`` olan haberlere sonradan uygulanır; haber kopya
belleğinde kalır. Başlık metni saklanmaz; şablon listesi yalnız sha256 anahtarları içerir.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

from eci_canli.metin import ekonomi_mi, load_dislama

AYLAR = "ocak|şubat|mart|nisan|mayıs|haziran|temmuz|ağustos|eylül|ekim|kasım|aralık"
_ONEK = re.compile(r"^son dakika( haberleri)?\s*[|:\-–]\s*")
_AYIRICI = re.compile(r"\s+[-|–]\s+")
_SONEK_ISARET = r"\.com|\.net|\.org|\.tr\b|haber|son dakika|gazete"
_ANAHTAR = re.compile(r"[0-9a-f]{16}")


def kucuk(t: str) -> str:
    return t.replace("I", "ı").replace("İ", "i").lower().replace("’", "'").replace("‘", "'")


def sonek_kirp(t: str, yayinci: str | None) -> tuple[str, bool]:
    """Türkçe küçük harfli başlıktan site önek/soneklerini kırpar; (metin, kırpıldı mı)."""
    s, kirp = kucuk(t).strip(), False
    s2 = _ONEK.sub("", s)
    kirp |= s2 != s
    s = s2
    kok = ""
    if isinstance(yayinci, str):
        kok = kucuk(yayinci).split(".")[0]
    desen = re.compile(_SONEK_ISARET + (f"|{re.escape(kok)}" if len(kok) >= 4 else ""))
    while True:
        parcalar = _AYIRICI.split(s)
        if len(parcalar) < 2 or not desen.search(parcalar[-1]):
            break
        s = " - ".join(parcalar[:-1]).strip() if len(parcalar) > 2 else parcalar[0].strip()
        kirp = True
    return s, kirp


def normalize(kirpilmis: str) -> str:
    s = re.sub(r"\([^)]*\)", " ", kirpilmis)
    s = re.sub(r"\d{1,2}[./]\d{1,2}[./]\d{2,4}", " ", s)
    s = re.sub(rf"\b\d{{1,2}}\s+({AYLAR})(\s+\d{{4}})?", " ", s)
    s = re.sub(rf"\b({AYLAR})\s+\d{{4}}", " ", s)
    s = re.sub(r"\d+([.,]\d+)*", " ", s)
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def sablon_anahtari(baslik: str, yayinci: str | None) -> str:
    return hashlib.sha256(normalize(sonek_kirp(baslik, yayinci)[0]).encode()).hexdigest()[:16]


def yabanci_yukle(yol: Path) -> tuple[re.Pattern, re.Pattern]:
    bolum, ter = None, {"yabanci": [], "turkiye": []}
    for satir in Path(yol).read_text(encoding="utf-8").splitlines():
        satir = satir.strip()
        if not satir or satir.startswith("#"):
            continue
        if satir.startswith("["):
            bolum = satir.strip("[]")
            continue
        if satir.startswith("-"):  # önceki terimin istisnası: "türk" / "-türkmen"
            onceki, tam, ist = ter[bolum][-1]
            ter[bolum][-1] = (onceki, tam, ist + [kucuk(satir[1:])])
            continue
        tam = satir.endswith("$")
        ter[bolum].append((kucuk(satir.rstrip("$")), tam, []))

    def desen(liste):
        parca = []
        for t, tam, ist in liste:
            r = rf"(?<!\w){re.escape(t)}" + (r"(?!\w)" if tam else "")
            r += "".join(f"(?!{re.escape(i[len(t):])})" for i in ist if i.startswith(t))
            parca.append(r)
        return re.compile("|".join(parca))

    return desen(ter["yabanci"]), desen(ter["turkiye"])


def sablon_yukle(yol: Path) -> frozenset[str]:
    """Satır başına bir 16'lık hex anahtar; ``#`` satırları ve boş satırlar atlanır."""
    anahtarlar = set()
    for no, satir in enumerate(Path(yol).read_text(encoding="utf-8").splitlines(), 1):
        satir = satir.strip()
        if not satir or satir.startswith("#"):
            continue
        if not _ANAHTAR.fullmatch(satir):
            raise ValueError(f"şablon listesi bozuk ({yol}, satır {no}): 16 karakterlik küçük harfli hex bekleniyor")
        anahtarlar.add(satir)
    return frozenset(anahtarlar)


def konu_yukle(yol: Path, terimler: list[str], dislama: dict[str, list[str]]) -> tuple[list[str], dict[str, list[str]]]:
    """Konu süzgeci (plan §16.13): seçim dışlamasına ``konu_disi`` listesini ekler; (terimler, birleşik dışlama)."""
    birlesik = {k: list(v) for k, v in dislama.items()}
    for terim, liste in load_dislama(Path(yol).read_text(encoding="utf-8"), terimler).items():
        birlesik.setdefault(terim, []).extend(liste)
    return terimler, birlesik


class EkSuzgec:
    def __init__(self, sablonlar: frozenset[str], yabanci_desen: re.Pattern, turkiye_desen: re.Pattern,
                 konu: tuple[list[str], dict[str, list[str]]] | None = None):
        self.sablonlar = sablonlar
        self.yabanci = yabanci_desen
        self.turkiye = turkiye_desen
        self.konu = konu

    def neden(self, baslik: str, yayinci: str | None) -> str | None:
        """"şablon" | "yabancı ekonomi" | "ekonomi dışı" | None (bu öncelikle)."""
        kirp = sonek_kirp(baslik, yayinci)[0]
        if hashlib.sha256(normalize(kirp).encode()).hexdigest()[:16] in self.sablonlar:
            return "şablon"
        if self.yabanci.search(kirp) and not self.turkiye.search(kirp):
            return "yabancı ekonomi"
        if self.konu is not None and not ekonomi_mi(kirp, *self.konu):
            return "ekonomi dışı"
        return None
