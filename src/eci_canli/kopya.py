# Kaynak: sentiment-eci @ 935b83e87f2f8ed5dcf314d9b1ed78810ff18e39
# Kaynak: sentiment-eci src/eci/dedup.py @ 76687f7; değiştirirken eşdeğerlik testini güncelle
"""Nedensel yakın-kopya belleği: kelime 3-gram shingle (blake2b-64 hash) + MinHash/LSH aday süzgeci + tam Jaccard."""
from __future__ import annotations

import hashlib
import unicodedata
from datetime import datetime, timedelta
from functools import lru_cache

from datasketch import MinHash, MinHashLSH

from eci_canli.metin import normalise

NUM_PERM = 128
SEED = 1


def _hash(s: str) -> int:
    return int.from_bytes(hashlib.blake2b(s.encode("utf-8"), digest_size=8).digest(), "big")


def shingle_hashleri(baslik: str, k: int) -> frozenset[int]:
    """Normalize başlığın kelime k-gramları (blake2b-64). k'dan az kelimeli başlıkta
    tüm normalize başlık tek shingle olur (araştırmadaki dedup._shingles ile aynı)."""
    kelimeler = normalise(unicodedata.normalize("NFC", baslik)).split()
    if len(kelimeler) < k:
        return frozenset([_hash(" ".join(kelimeler))])
    return frozenset(_hash(" ".join(kelimeler[i:i + k])) for i in range(len(kelimeler) - k + 1))


@lru_cache(maxsize=1)
def _bos_minhash() -> MinHash:
    return MinHash(num_perm=NUM_PERM, seed=SEED)


@lru_cache(maxsize=8192)
def _minhash(hashler: frozenset[int]) -> MinHash:
    """Saf; dönen nesne paylaşılır, değiştirilmez. Boş nesnenin kopyası permütasyonları yeniden üretmez."""
    m = _bos_minhash().copy()
    for h in sorted(hashler):
        m.update(h.to_bytes(8, "big"))
    return m


@lru_cache(maxsize=None)
def _bantlar(esik: float) -> tuple[int, int]:
    """datasketch'in bu eşik için seçtiği (b, r); arama yavaş ve saftır, süreçte bir kez yapılır."""
    lsh = MinHashLSH(threshold=esik, num_perm=NUM_PERM)
    return lsh.b, lsh.r


class KopyaBellegi:
    def __init__(self, pencere_saat: float = 48, esik: float = 0.9, k: int = 3):
        self.pencere = timedelta(hours=pencere_saat)
        self.esik = esik
        self.k = k
        # görülme sırasıyla: (kimlik, lider kimliği, zaman, shingle hash kümesi)
        self._kayit: list[tuple[str, str, datetime, frozenset[int]]] = []
        self._lsh: MinHashLSH | None = None  # ilk ``denetle``'de kurulur (yukle + temizle tek kurulum)

    def _indeks(self) -> MinHashLSH:
        if self._lsh is None:
            esik = max(self.esik - 0.2, 0.5)
            self._lsh = MinHashLSH(threshold=esik, num_perm=NUM_PERM, params=_bantlar(esik))
            for i, (_, _, _, h) in enumerate(self._kayit):
                self._lsh.insert(str(i), _minhash(h))
        return self._lsh

    def denetle(self, kimlik: str, baslik: str, zaman: datetime) -> str | None:
        """Lider kimliği ya da None. None dönerse haber bellekte lider olur; lider hiç değişmez."""
        h = shingle_hashleri(baslik, self.k)
        mh = _minhash(h)
        lsh = self._indeks()
        alt = zaman - self.pencere
        lider = None
        for j in sorted(int(x) for x in lsh.query(mh)):  # görülme sırası: en erken
            _, lid, zj, hj = self._kayit[j]
            if zj < alt:
                continue
            inter = len(h & hj)
            if inter / (len(h) + len(hj) - inter) >= self.esik:
                lider = lid
                break
        self._kayit.append((kimlik, kimlik if lider is None else lider, zaman, h))
        lsh.insert(str(len(self._kayit) - 1), mh)
        return lider

    def temizle(self, simdi: datetime) -> None:
        alt = simdi - self.pencere
        self._kayit = [r for r in self._kayit if r[2] >= alt]
        self._lsh = None

    def durum(self) -> dict:
        """JSON'a yazılabilir; yalnızca kimlik, ISO zaman ve tamsayı hash'ler (başlık metni yok)."""
        return {"kayit": [{"kimlik": k, "lider": l, "zaman": z.isoformat(), "hashler": sorted(h)}
                          for k, l, z, h in self._kayit]}

    def yukle(self, d: dict) -> None:
        self._kayit = [(r["kimlik"], r["lider"], datetime.fromisoformat(r["zaman"]), frozenset(r["hashler"]))
                       for r in d["kayit"]]
        self._lsh = None
