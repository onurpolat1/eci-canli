# Kaynak: sentiment-eci @ 935b83e87f2f8ed5dcf314d9b1ed78810ff18e39
# Kaynak: sentiment-eci src/eci/smooth.py @ d9c3e9e; değiştirirken eşdeğerlik testini güncelle
"""Canlı endeks durumu ve haber başına marjinal etki (tasarım notu §5).

Yöntemler:
- ``yok`` (0): günlük ortalama denge b, E_t = α·b + (1−α)·E_{t−1} (araştırma ``ewa``).
- ``nw`` (a): S_t = α·Σ_t + (1−α)·S_{t−1}, M_t = α·n_t + (1−α)·M_{t−1}, E_t = S_t/M_t
  (araştırma ``ewa_weighted``).
- ``pzt`` (b): (0) gibi; cumartesi/pazar haberleri izleyen pazartesiye geliş sırasıyla aktarılır.

Boş gün EWA'yı değiştirmez (``yok``/``pzt`` E'yi taşır; ``nw`` S ve M'yi (1−α) ile bozundurur).
Günler sırayla kapatılır; kapatılmış ya da açık günden önceki bir güne ``ekle`` ValueError verir.
"""
from __future__ import annotations

import copy
from datetime import date, timedelta

YONTEMLER = ("yok", "nw", "pzt")
EKSI = "−"


def deger(E: float, mu_ref: float, sigma_ref: float) -> float:
    return 100.0 + 10.0 * (E - mu_ref) / sigma_ref


def bicim(etki: float) -> str:
    """"+0,04 puan" biçimi; |etki| < 0,005 ise "≈0"; eksi işareti U+2212."""
    if abs(etki) < 0.005:
        return "≈0"
    isaret = "+" if etki > 0 else EKSI
    return f"{isaret}{abs(etki):.2f}".replace(".", ",") + " puan"


def _hafta_sonu(d: date) -> bool:
    return d.weekday() >= 5


def _pazartesi(d: date) -> date:
    return d + timedelta(days=7 - d.weekday())


class EndeksDurumu:
    def __init__(self, yontem: str, alpha: float, mu_ref: float, sigma_ref: float, E0: float,
                 S0: float | None = None, M0: float | None = None):
        if yontem not in YONTEMLER:
            raise ValueError(f"bilinmeyen yöntem: {yontem!r} (beklenen: {', '.join(YONTEMLER)})")
        if not 0.0 < alpha <= 1.0:
            raise ValueError("alpha (0, 1] aralığında olmalı")
        if not sigma_ref > 0.0:
            raise ValueError("sigma_ref pozitif olmalı")
        self.yontem = yontem
        self.alpha = float(alpha)
        self.mu_ref = float(mu_ref)
        self.sigma_ref = float(sigma_ref)
        self.E = float(E0)  # son kapatılan günün EWA'sı
        if yontem == "nw":
            if S0 is None or M0 is None or not M0 > 0.0:
                raise ValueError("nw yöntemi S0 ve pozitif M0 ister")
            if abs(S0 / M0 - E0) > 1e-12:
                raise ValueError("nw yönteminde E0, S0/M0'a eşit olmalı")
            self.S: float | None = float(S0)
            self.M: float | None = float(M0)
            self.E = self.S / self.M
        else:
            self.S = self.M = None
        self.kapali: date | None = None  # son kapatılan gün
        self.acik: date | None = None  # açık gün
        self.n = 0  # açık günün haber sayısı
        self.toplam = 0  # açık günün ±1 toplamı
        self.bekleyen: dict[str, list[int]] = {}  # pazartesi (iso) -> hafta sonu etiketleri
        self.bekleyen_etki: dict[str, list[float]] = {}  # pazartesi (iso) -> etkiler

    # --- iç durum ---------------------------------------------------------------------------
    def _gecici_E(self) -> float:
        a = self.alpha
        if self.yontem == "nw":
            S_t = a * self.toplam + (1 - a) * self.S
            M_t = a * self.n + (1 - a) * self.M
            return S_t / M_t
        if self.n == 0:
            return self.E
        return a * (self.toplam / self.n) + (1 - a) * self.E

    def _etki(self, s: int) -> float:
        """Haberin geçici endekse marjinal etkisi (puan), durum güncellenmeden önce."""
        a = self.alpha
        if self.yontem == "nw":
            S_t = a * self.toplam + (1 - a) * self.S
            M_t = a * self.n + (1 - a) * self.M
            dE = a * (s - S_t / M_t) / (M_t + a)
        elif self.n == 0:
            dE = a * (s - self.E)
        else:
            dE = a * (s - self.toplam / self.n) / (self.n + 1)
        return 10.0 * dE / self.sigma_ref

    def _ekle_ic(self, s: int) -> float:
        etki = self._etki(s)
        self.n += 1
        self.toplam += s
        return etki

    def _kapat_ic(self) -> float:
        a = self.alpha
        if self.yontem == "nw":
            self.S = a * self.toplam + (1 - a) * self.S
            self.M = a * self.n + (1 - a) * self.M
            self.E = self.S / self.M
        elif self.n > 0:
            self.E = a * (self.toplam / self.n) + (1 - a) * self.E
        self.kapali = self.acik
        self.acik = None
        self.n = self.toplam = 0
        sinir = (self.kapali - timedelta(days=14)).isoformat()
        self.bekleyen_etki = {k: v for k, v in self.bekleyen_etki.items() if k >= sinir}
        return self.deger()

    def _ac(self, d: date) -> None:
        """d gününü açar; araya giren günleri boş (ya da yalnız bekleyenli) gün olarak kapatır."""
        if self.acik is not None:
            raise ValueError(f"{self.acik} açık; {d} açılmadan önce kapatılmalı")
        if self.kapali is not None:
            g = self.kapali + timedelta(days=1)
            while g < d:
                self.acik = g
                self._bekleyenleri_kat(g)
                self._kapat_ic()
                g += timedelta(days=1)
        self.acik = d
        self._bekleyenleri_kat(d)

    def _bekleyenleri_kat(self, d: date) -> None:
        if self.yontem != "pzt":
            return
        liste = self.bekleyen.pop(d.isoformat(), None)
        if liste:
            self.bekleyen_etki[d.isoformat()] = [self._ekle_ic(s) for s in liste]

    def _sira_denetle(self, d: date) -> None:
        if self.kapali is not None and d <= self.kapali:
            raise ValueError(f"{d} kapatılmış (son kesin gün {self.kapali}); haber 'geç geldi'")
        if self.acik is not None and d < self.acik:
            raise ValueError(f"{d}, açık günden ({self.acik}) önce; haber 'geç geldi'")

    # --- arayüz -----------------------------------------------------------------------------
    def deger(self, E: float | None = None) -> float:
        return deger(self.E if E is None else E, self.mu_ref, self.sigma_ref)

    def ekle(self, gun: date, s: int) -> float:
        """Haberi ekler; geçici endekse marjinal etkisini (puan) döndürür."""
        if s not in (1, 0, -1):
            raise ValueError("etiket −1, 0 ya da +1 olmalı")
        if self.yontem == "pzt" and _hafta_sonu(gun):
            # Hafta sonu haberi izleyen pazartesiye aittir; yalnız o pazartesi kapanınca 'geç'.
            pzt = _pazartesi(gun)
            if self.kapali is not None and pzt <= self.kapali:
                raise ValueError(f"{gun} haberinin pazartesisi ({pzt}) kapatılmış; haber 'geç geldi'")
            if self.acik == pzt:
                return self._ekle_ic(int(s))  # pazartesi açık: geliş sırasıyla doğrudan katılır
            self.bekleyen.setdefault(pzt.isoformat(), []).append(int(s))
            return 0.0
        self._sira_denetle(gun)
        if self.acik is None:
            self._ac(gun)
        elif gun > self.acik:
            raise ValueError(f"{self.acik} kapatılmadan {gun} gününe haber eklenemez")
        return self._ekle_ic(int(s))

    def gecici(self, gun: date) -> float:
        """Günün o anki (geçici) endeks değeri.

        Son kapatılan gün için kesin değeri döndürür. Daha önce kapatılmış günler ve açık
        günden önceki günler için ValueError verir. Henüz açılmamış ileri bir gün için değer,
        durumun kopyası üzerinde hesaplanır (yan etki yok).
        """
        if self.kapali is not None and gun == self.kapali and self.acik is None:
            return self.deger()
        if self.acik is not None and gun == self.acik:
            return self.deger(self._gecici_E())
        self._sira_denetle(gun)
        if self.acik is not None:
            raise ValueError(f"{self.acik} açıkken {gun} için geçici değer yok")
        kopya = copy.deepcopy(self)
        kopya._ac(gun)
        return kopya.deger(kopya._gecici_E())

    def kapat(self, gun: date) -> float:
        """Günü kesinleştirir ve kesin endeks değerini döndürür."""
        self._sira_denetle(gun)
        if self.acik is None:
            self._ac(gun)
        elif gun != self.acik:
            raise ValueError(f"önce açık gün ({self.acik}) kapatılmalı")
        return self._kapat_ic()

    def bekleyen_etkiler(self, pazartesi: date) -> list[float]:
        """pzt: hafta sonundan aktarılan haberlerin pazartesi katılımındaki etkileri (geliş sırası).

        Yan etkisizdir: durumu değiştirmez, günü açmaz. Kuyruk pazartesi açıldığında (o günün ilk
        ``ekle``'si, ``kapat`` ya da sonraki bir güne geçiş) katılır; ondan önce boş liste döner.
        Pazartesi açıkken gelen hafta sonu haberinin etkisi burada değil, ``ekle``'nin dönüşündedir.
        """
        return list(self.bekleyen_etki.get(pazartesi.isoformat(), []))

    def durum(self) -> dict:
        """JSON'a yazılabilir durum (float'lar json'un repr gösterimiyle birebir geri döner)."""
        return {
            "yontem": self.yontem, "alpha": self.alpha, "mu_ref": self.mu_ref,
            "sigma_ref": self.sigma_ref, "E": self.E, "S": self.S, "M": self.M,
            "kapali": self.kapali.isoformat() if self.kapali else None,
            "acik": self.acik.isoformat() if self.acik else None,
            "n": self.n, "toplam": self.toplam,
            "bekleyen": {k: list(v) for k, v in self.bekleyen.items()},
            "bekleyen_etki": {k: list(v) for k, v in self.bekleyen_etki.items()},
        }

    @classmethod
    def yukle(cls, d: dict) -> EndeksDurumu:
        e = cls.__new__(cls)
        e.yontem = d["yontem"]
        if e.yontem not in YONTEMLER:
            raise ValueError(f"bilinmeyen yöntem: {e.yontem!r}")
        e.alpha, e.mu_ref, e.sigma_ref = float(d["alpha"]), float(d["mu_ref"]), float(d["sigma_ref"])
        e.E = float(d["E"])
        e.S = None if d["S"] is None else float(d["S"])
        e.M = None if d["M"] is None else float(d["M"])
        e.kapali = date.fromisoformat(d["kapali"]) if d["kapali"] else None
        e.acik = date.fromisoformat(d["acik"]) if d["acik"] else None
        e.n, e.toplam = int(d["n"]), int(d["toplam"])
        e.bekleyen = {k: [int(s) for s in v] for k, v in d["bekleyen"].items()}
        e.bekleyen_etki = {k: [float(x) for x in v] for k, v in d["bekleyen_etki"].items()}
        return e
