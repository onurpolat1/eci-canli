# Canlı başlık endeksi

Türkçe ekonomi haber başlıklarının tonundan hesaplanan günlük endeks. Yöntem ve bilinen sınırlamalar: [`site/yontem.html`](site/yontem.html). Endeks, elle etiketlenmiş başlıklarla henüz doğrulanmadı.

Haber kaynağı: [The GDELT Project](https://www.gdeltproject.org/) (GKG 2.1 çeviri dosyaları). Resmi veri: TÜİK Ekonomik Güven Endeksi ve TCMB Reel Kesim Güven Endeksi, TCMB EVDS aracılığıyla. Haber başlıkları ve metinleri bu repoda ve sayfada yer almaz; yalnızca yayıncı adı ve habere bağlantı bulunur.

## Repo düzeni

Bu repodaki kod bir araştırma reposundan eşitleme betiğiyle kopyalanır; değişiklikler orada yapılır.

| Yer | İçerik |
|---|---|
| `src/eci_canli/`, `config/` | güncelleme kodu ve sürümlü sözcük listeleri |
| `canli-parametre.json`, `baslangic-seri.json` | donuk yöntem parametreleri ve başlangıç serisi |
| `site/` | sayfa |
| `gunluk.csv` | kesinleşmiş günlük değerler (bu repoda üretilir) |
| `veri` dalı | `durum/`, `canli.json`, `resmi.json`; hep tek commit |

## İş akışları

| Dosya | Zaman | İş |
|---|---|---|
| `guncelle.yml` | 15 dakikada bir dış zamanlayıcıyla (`workflow_dispatch`); yedek olarak saatte bir | yeni haberleri işler, `veri` dalına yazar, sayfayı yayımlar |
| `yayinla.yml` | `guncelle` çağırır; elle de çalışır | sayfayı GitHub Pages'e gönderir |
| `gunluk.yml` | her gün 06:20 TSİ | kesinleşen günü `gunluk.csv`'ye ekler |
| `resmi.yml` | ayın 5'i ve 20'si | resmi endeksleri EVDS'ten çeker |
| `nabiz.yml` | pazartesi | veri 2 saatten eskiyse issue açar |

GitHub zamanlanmış işleri geciktirebilir ya da atlayabilir. `guncelle` ve `resmi` aynı sırayı kullanır; sırada bekleyen `resmi` işi yeni bir `guncelle` gelince iptal edilebilir. Bu durumda `resmi` elle yeniden çalıştırılır ya da sonraki zamanı beklenir. GDELT'e erişilemezse `guncelle` uyarı yazar ve sonraki tur kaldığı yerden sürer.

## Kurulum

1. `veri` dalı, yerelde doldurulmuş `durum/`, `canli.json` ve `resmi.json` ile tek commit olarak oluşturulur. Dal yoksa `guncelle` çalışmaz.
2. Settings → Pages → Source: **GitHub Actions**.
3. Settings → Secrets and variables → Actions → New repository secret: adı `EVDS_API_KEY`. Yalnızca `resmi.yml` kullanır; yoksa diğer işler etkilenmez.
4. Actions → Güncelle → Run workflow.
5. Dış zamanlayıcı (ör. cron-job.org), 15 dakikada bir `guncelle.yml` için `workflow_dispatch` isteği gönderir. Anahtarın yetkisi yalnızca bu repo ve yalnızca `Actions: Read and write` olmalıdır; anahtar repoya yazılmaz.

Parametre ya da liste değişirse eski durum geçersiz olur ("parametre değişti; durum yeniden kurulmalı"); `veri` dalı yeniden doldurulur.

## Lisans

Lisans henüz belirlenmedi.
