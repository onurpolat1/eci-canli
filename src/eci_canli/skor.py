# Kaynak: sentiment-eci @ 935b83e87f2f8ed5dcf314d9b1ed78810ff18e39
# Kaynak: sentiment-eci src/eci/score.py @ 1eafb83; değiştirirken eşdeğerlik testini güncelle
"""Canlı skorlayıcı: araştırma ``Scorer`` ile aynı gruplama, kesme ve softmax; p_pos 6 ondalığa yuvarlanır."""
from __future__ import annotations

from typing import Callable


class SkorHatasi(RuntimeError):
    """Model yüklenemedi ya da skorlar kullanılamaz (mesaj başlık metni içermez)."""


def _skorla(tok, model, basliklar: list[str], batch: int, max_len: int) -> list[float]:
    """Token uzunluğuna göre kararlı sıralı gruplar, dinamik dolgu; çıktı girdi sırasıyla (yuvarlanmamış)."""
    import torch

    uzunluk = [len(x) for x in tok(basliklar, truncation=False, add_special_tokens=True)["input_ids"]]
    sira = sorted(range(len(basliklar)), key=lambda i: uzunluk[i])
    p = [0.0] * len(basliklar)
    with torch.no_grad():
        for i in range(0, len(sira), batch):
            idx = sira[i:i + batch]
            enc = tok([basliklar[j] for j in idx], truncation=True, max_length=max_len, padding=True,
                      return_tensors="pt").to("cpu")
            for j, v in zip(idx, torch.softmax(model(**enc).logits.float(), dim=-1)[:, 1].tolist()):
                p[j] = v
    return p


def _kur(model: str, revizyon: str, skorlama: dict) -> Callable[[list[str]], list[float]]:
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    torch.manual_seed(0)
    torch.use_deterministic_algorithms(True)
    torch.set_num_threads(skorlama["torch_threads"])
    tok = AutoTokenizer.from_pretrained(model, revision=revizyon)
    m = AutoModelForSequenceClassification.from_pretrained(model, revision=revizyon)
    m.to("cpu").eval()
    return lambda b: _skorla(tok, m, b, skorlama["batch_size"], skorlama["max_len"])


def yukle(model: str, revizyon: str, skorlama: dict) -> Callable[[list[str]], list[float]]:
    """``skorlayici(basliklar) -> p_pos``. Model ilk boş olmayan çağrıda yüklenir (tembel)."""
    if not revizyon:
        raise ValueError("model revizyonu zorunlu (boş olamaz)")
    kurulu = None

    def skorlayici(basliklar: list[str]) -> list[float]:
        nonlocal kurulu
        if not basliklar:
            return []
        if kurulu is None:
            try:
                kurulu = _kur(model, revizyon, skorlama)
            except (OSError, ValueError, ImportError) as e:
                raise SkorHatasi(f"model yüklenemedi: {model}@{revizyon[:8]} ({type(e).__name__})") from e
        return [round(v, 6) for v in kurulu(list(basliklar))]

    return skorlayici
