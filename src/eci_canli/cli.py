# Kaynak: sentiment-eci @ 573728c40059bb0bfa404ee93a5c6d62e0dc8d33
# Kaynak: sentiment-eci src/eci/cli.py (iskelet) @ 5da5d12; değiştirirken eşdeğerlik testini güncelle
"""eci-canli komut satırı."""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from eci_canli import dongu, gdelt, gkg, onizle, resmi, skor
from eci_canli.cekim import Cekici
from eci_canli.cikti import SemaHatasi
from eci_canli.durum import DurumHatasi
from eci_canli.metin import secim_yukle_yollar
from eci_canli.parametre import ParametreHatasi, parametre_oku

KOK = Path(__file__).resolve().parents[2]
VARSAYILAN_TERIMLER = KOK / "config" / "canli" / "ekonomi_anahtar_v1.txt"
VARSAYILAN_DISLAMA = KOK / "config" / "canli" / "ekonomi_dislama_v1.txt"
VARSAYILAN_PARAMETRE = KOK / "canli" / "canli-parametre.json"
VARSAYILAN_DURUM = KOK / "data" / "canli" / "durum"
VARSAYILAN_CIKTI = KOK / "data" / "canli" / "canli.json"
PENCERE = timedelta(minutes=15)
# araştırma reposunda canli/site, public repoda site
VARSAYILAN_SITE = next((s for s in (KOK / "canli" / "site", KOK / "site") if s.is_dir()), KOK / "site")
GECIKME_SINIRI = timedelta(hours=2)


class _Ayristirici(argparse.ArgumentParser):
    def error(self, message):
        print(f"eci-canli: kullanım hatası: {message}", file=sys.stderr)
        raise SystemExit(2)


def _kur() -> argparse.ArgumentParser:
    p = _Ayristirici(prog="eci-canli", add_help=True)
    alt = p.add_subparsers(dest="komut", required=True, parser_class=_Ayristirici)
    pr = alt.add_parser("prob", help="GDELT kapsam probu (başlık yazmaz)")
    pr.add_argument("--kaynak", choices=("gkg", "doc"), default="gkg",
                    help="gkg: çeviri dosyaları (birincil, varsayılan); doc: DOC 2.0 (yedek)")
    pr.add_argument("--saat", type=int, default=24, help="geriye doğru pencere (saat)")
    pr.add_argument("--cikti", required=True, help="JSON özet dosyası")
    pr.add_argument("--gkg-karsilastir", action="store_true", help="GKG çeviri dosyalarıyla URL kesişimi")
    pr.add_argument("--terimler", default=str(VARSAYILAN_TERIMLER), help="anahtar kelime listesi")
    pr.add_argument("--dislama", default=str(VARSAYILAN_DISLAMA), help="dışlama listesi")
    g = alt.add_parser("guncelle", help="yeni haberleri işler; durum ve canli.json yazar")
    g.add_argument("--parametre", default=str(VARSAYILAN_PARAMETRE),
                   help="canli-parametre.json (baslangic-seri.json aynı dizinde aranır)")
    g.add_argument("--durum", default=str(VARSAYILAN_DURUM), help="durum dizini")
    g.add_argument("--cikti", default=str(VARSAYILAN_CIKTI), help="canli.json yolu")
    g.add_argument("--resmi", help="resmi.json yolu (varsayılan: --cikti dizininde resmi.json)")
    g.add_argument("--listeler", default=str(KOK), help="config/canli ve config/topics dizinlerini içeren kök")
    r = alt.add_parser("resmi", help="resmi güven endekslerini EVDS'ten çeker (EVDS_API_KEY gerekir)")
    r.add_argument("--cikti", required=True, help="resmi.json yolu")
    n = alt.add_parser("nabiz", help="son güncelleme 2 saatten eskiyse çıkış 1")
    n.add_argument("--cikti", default=str(VARSAYILAN_CIKTI), help="canli.json yolu")
    o = alt.add_parser("onizle", help="sayfayı uydurma veriyle bir dizine kurar (ağ kullanmaz)")
    o.add_argument("--cikti", required=True, help="hedef dizin")
    o.add_argument("--site", default=str(VARSAYILAN_SITE), help="sayfa dosyalarının dizini")
    kip = o.add_mutually_exclusive_group()
    kip.add_argument("--canli", help="uydurma veri yerine bu canli.json kullanılır")
    kip.add_argument("--adim", action="store_true", help="iki yeni haberli sonraki sürümü yazar")
    kip.add_argument("--eski", action="store_true", help="45 dakika eski veri yazar (gecikme uyarısı denemesi)")
    return p


def _simdi() -> datetime:
    return datetime.now(timezone.utc)


def _hata(e, kod: int) -> int:
    print(f"eci-canli: {e}", file=sys.stderr)
    return kod


def _yazma_hatasi(e: OSError) -> str:
    return f"dosya yazılamadı: {e.filename or 'bilinmeyen dosya'} ({e.strerror or type(e).__name__})"


def guncelle(a, simdi=_simdi, cekici=None, skorlayici=None) -> int:
    """Çıkış: 0 tamam; 1 skorlama ya da dosya yazma; 2 parametre, liste ya da durum; 3 çekim hatası."""
    try:
        p = parametre_oku(Path(a.parametre))
        resmi_yolu = Path(a.resmi) if a.resmi else Path(a.cikti).parent / "resmi.json"
        try:
            tuik = resmi.resmi_oku(resmi_yolu)
        except (OSError, ValueError):
            tuik = None
            print(f"eci-canli: uyarı: {resmi_yolu} okunamadı; TÜİK değerleri boş bırakıldı", file=sys.stderr)
        dongu.guncelle(p, Path(a.durum), Path(a.cikti), simdi(), cekici or Cekici(),
                       skorlayici or skor.yukle(p["model"], p["model_revizyon"], p["skorlama"]), tuik,
                       liste_kok=Path(a.listeler), tohum_yolu=Path(a.parametre).parent / "baslangic-seri.json")
    except (ParametreHatasi, dongu.ListeHatasi, DurumHatasi, SemaHatasi) as e:
        return _hata(e, 2)
    except gdelt.GdeltHatasi as e:
        return _hata(f"çekim hatası: {e}", 3)
    except skor.SkorHatasi as e:
        return _hata(f"skorlama hatası: {e}", 1)
    except OSError as e:  # ağ ve model hataları yukarıda çevrilir; kalan: durum/canli.json yazımı
        return _hata(_yazma_hatasi(e), 1)
    print(f"Yazıldı: {a.cikti}")
    return 0


def resmi_komutu(a, oturum=None, simdi=_simdi) -> int:
    an = simdi()
    try:
        endeksler = resmi.resmi_cek(oturum=oturum, simdi=an)
    except resmi.AnahtarYok as e:
        return _hata(e, 2)
    except resmi.ResmiHatasi as e:
        return _hata(e, 1)
    try:
        resmi.resmi_yaz(Path(a.cikti), endeksler, an)
    except OSError as e:
        return _hata(_yazma_hatasi(e), 1)
    print(f"Yazıldı: {a.cikti} ({len(endeksler)} endeks, son ay {endeksler[0]['degerler'][-1]['ay']})")
    return 0


def onizle_komutu(a, simdi=_simdi) -> int:
    if not (Path(a.site) / "index.html").is_file():
        return _hata(f"sayfa bulunamadı: {a.site}", 2)
    try:
        onizle.olustur(Path(a.site), Path(a.cikti), simdi(), canli=Path(a.canli) if a.canli else None,
                       adim=a.adim, eski=a.eski)
    except SemaHatasi as e:
        return _hata(e, 2)
    except OSError as e:
        return _hata(_yazma_hatasi(e), 1)
    print(f"Yazıldı: {a.cikti}")
    return 0


def nabiz(a, simdi=_simdi) -> int:
    try:
        son = datetime.fromisoformat(json.loads(Path(a.cikti).read_text(encoding="utf-8"))["guncelleme"])
        yas = simdi() - son
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"güncelleme gecikti: {a.cikti} okunamadı ({type(e).__name__})")
        return 1
    dakika = int(yas.total_seconds() // 60)
    if yas > GECIKME_SINIRI:
        print(f"güncelleme gecikti: son güncelleme {son:%Y-%m-%d %H:%M} TSİ, {dakika} dakika önce")
        return 1
    print(f"güncel: son güncelleme {dakika} dakika önce")
    return 0


def prob(a, oturum=None, uyku=time.sleep, saat=time.monotonic, simdi=None) -> int:
    if a.saat < 1:
        print("eci-canli: kullanım hatası: --saat en az 1 olmalı", file=sys.stderr)
        return 2
    if a.gkg_karsilastir and a.kaynak != "doc":
        print("eci-canli: kullanım hatası: --gkg-karsilastir yalnızca --kaynak doc ile kullanılır", file=sys.stderr)
        return 2
    try:
        terimler, dislama, shalar = secim_yukle_yollar(Path(a.terimler), Path(a.dislama))
    except ValueError as e:
        print(f"eci-canli: {e}", file=sys.stderr)
        return 2
    simdi = simdi or (lambda: datetime.now(timezone.utc))
    bitis = simdi()  # yuvarlanmaz: en yeni pencere "şimdi"de biter ve en son çekilir
    bas = bitis - timedelta(hours=a.saat)
    kayitlar: dict[str, dict] = {}
    son_pencere = None
    ist_oturum = oturum
    if ist_oturum is None:
        import requests

        ist_oturum = requests.Session()
    gkg_olcum = None
    t = bas
    try:
        if a.kaynak == "gkg":
            olc: dict = {}
            liste, _yok = gkg.cek_gkg(bas, bitis, oturum=ist_oturum, olcum=olc, saat=saat)
            for k in liste:
                kayitlar.setdefault(k["url"], k)
            gkg_olcum = gkg.olcum_ozeti(olc)
            gkg_olcum["dosya_erisilemeyen_damga"] = _yok
            if kayitlar:
                en_yeni = max(k["zaman"] for k in kayitlar.values())
                son_pencere = (simdi(), [k for k in kayitlar.values() if k["zaman"] == en_yeni])
        else:
            istemci = gdelt.Istemci(ist_oturum, 5.5, uyku, saat)
            while t < bitis:
                liste = gdelt.cek(t, min(t + PENCERE, bitis), istemci=istemci)
                son_pencere = (simdi(), liste)
                for k in liste:
                    kayitlar.setdefault(k["url"], k)
                t += PENCERE
        sonuc = gdelt.ozet(list(kayitlar.values()), terimler, dislama, son_pencere=son_pencere)
        sonuc["liste_sha256"] = shalar
        sonuc["kaynak"] = a.kaynak
        if gkg_olcum is not None:
            sonuc.update(gkg_olcum)
        sonuc["pencere"] = {"baslangic_utc": bas.isoformat(), "bitis_utc": bitis.isoformat()}
        if a.gkg_karsilastir:
            sonuc["gkg"] = gdelt.gkg_karsilastir(set(kayitlar), bas, bitis, oturum=ist_oturum)
    except gdelt.GdeltHatasi as e:
        print(f"eci-canli: GDELT hatası: {e}", file=sys.stderr)
        return 1
    Path(a.cikti).parent.mkdir(parents=True, exist_ok=True)
    Path(a.cikti).write_text(json.dumps(sonuc, ensure_ascii=False, indent=2), encoding="utf-8")
    g = sonuc["gecikme_son_pencere"]
    print(f"Toplam Türkçe haber: {sonuc['toplam']}")
    print(f"Anahtar kelimeden geçen: {sonuc['anahtar_kelimeden_gecen']} (oran {sonuc['anahtar_kelime_gecis_orani']})")
    print(f"Dışlamayla düşen: {sonuc['dislamayla_dusen']}")
    print(f"Türkçe görünen başlık oranı: {sonuc['turkce_gorunen_orani']}")
    print(f"Gecikme son pencere medyan/p90 (sn, üst sınır): {g['medyan']} / {g['p90']}")
    if gkg_olcum is not None:
        print(f"GKG dosya: {gkg_olcum['dosya_indirilen']} indirildi, {gkg_olcum['dosya_erisilemeyen']} erişilemedi")
        print(f"Başlıksız Türkçe satır: {gkg_olcum['basliksiz_satir']}")
        print(f"Dosya boyutu (MB): {gkg_olcum['dosya_boyut_mb']}; indirme süresi (sn): {gkg_olcum['dosya_sure_sn']}")
    if "gkg" in sonuc:
        print(f"GKG kesişim oranı (DOC içinde): {sonuc['gkg']['kesisim_orani_doc']}")
    print(f"Özet yazıldı: {a.cikti}")
    return 0


def main(argv: list[str] | None = None, **enjekte) -> int:
    try:
        a = _kur().parse_args(argv)
    except SystemExit as e:
        return int(e.code or 0)
    return {"prob": prob, "guncelle": guncelle, "resmi": resmi_komutu, "nabiz": nabiz,
            "onizle": onizle_komutu}[a.komut](a, **enjekte)


if __name__ == "__main__":
    sys.exit(main())
