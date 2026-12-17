# Kaynak: sentiment-eci @ 573728c40059bb0bfa404ee93a5c6d62e0dc8d33
# Kaynak: sentiment-eci (yeni; araştırma karşılığı yok) @ 76687f7; değiştirirken eşdeğerlik testini güncelle
"""Haber URL'sinden kararlı kimlik."""
from __future__ import annotations

import hashlib
from urllib.parse import parse_qsl, urlencode, urlsplit


def url_kimlik(url: str) -> str:
    """Şema ve `www.` atılır, `utm_*` sorgu parametreleri silinir, sondaki `/` atılır; sha256 hex ilk 16 karakter."""
    p = urlsplit(url.strip())
    host = p.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    path = p.path.rstrip("/")
    sorgu = urlencode([(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
                       if not k.lower().startswith("utm_")])
    norm = host + path + ("?" + sorgu if sorgu else "")
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]
