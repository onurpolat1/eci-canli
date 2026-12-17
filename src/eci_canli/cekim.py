# Kaynak: sentiment-eci @ 573728c40059bb0bfa404ee93a5c6d62e0dc8d33
# Kaynak: sentiment-eci (yeni; araştırma karşılığı yok) @ 1eafb83
"""Canlı turun çekicisi: GKG çeviri dosyaları (birincil), tümüyle erişilemezse DOC 2.0 (yedek)."""
from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timezone

from eci_canli import gdelt, gkg
from eci_canli.gdelt import GdeltHatasi


YINELEME = 2  # geçici indirme hatasında ek deneme
BEKLE_SN = 5.0


@dataclass(frozen=True)
class Cekim:
    kayitlar: list[dict]  # {url, baslik, yayinci, zaman}
    kaynak: str  # "gkg" | "doc"
    basarisiz: list[str]  # denenip okunamayan GKG damgaları (pencere + bekleyenler)
    son_damga: datetime | None  # pencerede listelenen en yeni GKG damgası; DOC'ta ve boş pencerede None


class Cekici:
    """``cekici(baslangic, bitis, bekleyen)``: penceredeki ve ``bekleyen`` damgalardaki kayıtlar.

    ``doc_baslangic``: DOC yedeğinin pencere başı (verilmezse ``baslangic``)."""

    def __init__(self, oturum=None, uyku=time.sleep, saat=time.monotonic):
        self.oturum, self.uyku, self.saat = oturum, uyku, saat

    def __call__(self, baslangic: datetime, bitis: datetime, bekleyen: list[str],
                 doc_baslangic: datetime | None = None) -> Cekim:
        if self.oturum is None:
            import requests

            self.oturum = requests.Session()
        try:
            return self._gkg(baslangic, bitis, bekleyen)
        except GdeltHatasi as e:
            gkg_hatasi = str(e)
        try:
            liste = gdelt.cek(doc_baslangic or baslangic, bitis, self.oturum, uyku=self.uyku, saat=self.saat)
        except GdeltHatasi as e:
            raise GdeltHatasi(f"GKG: {gkg_hatasi}; DOC yedeği: {e}") from None
        kayitlar = [{**k, "baslik": gkg.baslik_coz(k["baslik"] or "")} for k in liste]
        return Cekim([k for k in kayitlar if k["baslik"]], "doc", [], None)

    def _gkg(self, baslangic: datetime, bitis: datetime, bekleyen: list[str]) -> Cekim:
        son = min(gkg.son_damga(self.oturum), bitis.astimezone(timezone.utc))
        pencere = gkg.dosya_listesi(son, baslangic)
        olcum: dict = {}
        kayitlar, yok = gkg.cek_damgalar(sorted({*pencere, *bekleyen}), self.oturum, olcum=olcum, saat=self.saat,
                                         yineleme=YINELEME, bekle=BEKLE_SN, uyku=self.uyku)
        neden = olcum["erisilemeyen_neden"]
        # 404 (henüz yayımlanmadı) hata değildir; penceredeki her dosya başka bir nedenle okunamadıysa GKG yok say
        if not olcum["dosya_sayisi"] and pencere and all(neden[d] != gkg.YOK_404 for d in pencere):
            raise GdeltHatasi(f"penceredeki {len(pencere)} dosyanın hiçbiri okunamadı ({neden[pencere[-1]]})")
        return Cekim(kayitlar, "gkg", yok, gkg.damga_zaman(pencere[-1]) if pencere else None)
