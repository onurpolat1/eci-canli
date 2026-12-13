# Kaynak: sentiment-eci @ 935b83e87f2f8ed5dcf314d9b1ed78810ff18e39
# Kaynak: sentiment-eci (yeni; araştırma karşılığı yok) @ ea200e3; değiştirirken eşdeğerlik testini güncelle
"""Haber başına süzgeç: canlı akış ve referans yeniden oynatması aynı sınıfı kullanır (tasarım notu §3).

Sıra: seçim (``ekonomi_mi``) -> görülmüş URL kimliği -> nedensel kopya (48 saat) -> konu işaretleri ve ana
dışlama. Skor ve endeks ayrı adımdır; süzgeç sonucu skora bağlı değildir. Başlık metni saklanmaz; kopya
belleğinde yalnız shingle hash'leri durur.
"""
from __future__ import annotations

from datetime import datetime

from eci_canli.kimlik import url_kimlik
from eci_canli.konu import konu_isaretleri, neden
from eci_canli.kopya import KopyaBellegi
from eci_canli.metin import ekonomi_mi
from eci_canli.zaman import gun

SECIM_DISI = "seçim dışı"  # anahtar listesine uymayan: canlı sayfada hiç gösterilmez
TEKRAR = "tekrar"  # aynı URL kimliği daha önce görüldü: atlanır, sayılmaz
KOPYA = "kopya"


class Suzgec:
    def __init__(self, terimler: list[str], dislama: dict[str, list[str]], listeler: dict[str, list[str]],
                 kopya: KopyaBellegi | None = None, gorulen: set[str] | None = None):
        self.terimler = terimler
        self.dislama = dislama
        self.listeler = listeler
        self.kopya = kopya if kopya is not None else KopyaBellegi()
        self.gorulen = gorulen if gorulen is not None else set()

    def isle(self, url: str, baslik: str, zaman: datetime) -> dict:
        """Çözülmüş başlıklı tek haber. Dönüş: kimlik, gun (İstanbul), neden (None ise endekse girer),
        lider (kopyaysa), olay_iklim. ``neden``: "seçim dışı", "tekrar", "kopya", "konu dışı", "güven/anket"."""
        kimlik = url_kimlik(url)
        sonuc = {"kimlik": kimlik, "gun": gun(zaman), "neden": None, "lider": None, "olay_iklim": False}
        if not ekonomi_mi(baslik, self.terimler, self.dislama):
            sonuc["neden"] = SECIM_DISI
            return sonuc
        if kimlik in self.gorulen:
            sonuc["neden"] = TEKRAR
            return sonuc
        self.gorulen.add(kimlik)
        lider = self.kopya.denetle(kimlik, baslik, zaman)
        if lider is not None:
            sonuc["neden"], sonuc["lider"] = KOPYA, lider
            return sonuc
        isaret = konu_isaretleri(baslik, self.listeler)
        sonuc["olay_iklim"] = bool(isaret["olay_iklim"])
        sonuc["neden"] = neden(isaret)
        return sonuc

    def temizle(self, simdi: datetime) -> None:
        """Kopya belleğinden pencere dışına düşenleri atar (yalnız bellek; sonuçları değiştirmez)."""
        self.kopya.temizle(simdi)
