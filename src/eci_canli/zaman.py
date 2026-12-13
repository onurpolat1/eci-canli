# Kaynak: sentiment-eci @ 49f13ea21028fc441e89acfdca1654e05800bb53
# Kaynak: docs/canli-akis-tasarim-notu.md §3 @ cad746d
"""İstanbul günü ataması ve D+1 06:00 TSİ kesinleşme."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Istanbul")
KESINLESME_SAATI = time(6, 0)


def _farkinda(t: datetime) -> None:
    if t.tzinfo is None or t.utcoffset() is None:
        raise ValueError("zaman damgası saat dilimi içermeli (naive datetime kabul edilmez)")


def gun(t: datetime) -> date:
    """Zaman damgasının Europe/Istanbul takvim günü."""
    _farkinda(t)
    return t.astimezone(TZ).date()


def kesinlesme_ani(d: date) -> datetime:
    """D günü D+1 06:00 TSİ'de kesinleşir."""
    return datetime.combine(d + timedelta(days=1), KESINLESME_SAATI, tzinfo=TZ)


def gec_mi(haber_gunu: date, simdi: datetime) -> bool:
    """Haber, günü kesinleştikten sonra (06:00 dahil) geldiyse True: "geç geldi"."""
    _farkinda(simdi)
    return simdi >= kesinlesme_ani(haber_gunu)
