# Kaynak: sentiment-eci @ 935b83e87f2f8ed5dcf314d9b1ed78810ff18e39
# Kaynak: sentiment-eci src/eci/label.py @ 5da5d12; değiştirirken eşdeğerlik testini güncelle
"""Haber etiketi (skaler label_pm1). Girdi 6 ondalığa yuvarlanmış p_pos'tur."""
from __future__ import annotations


def label_pm1(p_pos: float) -> int:
    """p_pos > 0.5 -> +1, aksi -1 (tam 0.5 -> -1)."""
    return 1 if p_pos > 0.5 else -1


def etiket(p_pos: float, notr_yarim: float) -> int:
    """notr_yarim 0 ise ``label_pm1``; değilse |p - 0.5| (6 ondalık) < notr_yarim -> 0, aksi ±1.

    Araştırmadaki ``label_neutral_band`` ile eşdeğerdir (girdi 6 ondalığa yuvarlanır).
    """
    if not notr_yarim:
        return label_pm1(p_pos)
    if round(abs(round(p_pos, 6) - 0.5), 6) < notr_yarim:
        return 0
    return label_pm1(round(p_pos, 6))
