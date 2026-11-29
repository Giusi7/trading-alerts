"""Simulador numpy da MESMA moldura (stop 2 ATR, alvo 2R, 90 candles), usado no controle aleatório e como conferência do Freqtrade.

Entrada no ABRIR do candle seguinte ao sinal (como o Freqtrade). Stop e alvo no mesmo candle = perda.
Gap (abre além do stop) sai no stop exato (suposição do projeto) — o Freqtrade pode sair na abertura; a diferença é medida.
"""
from __future__ import annotations

import numpy as np
import talib

MAX_HOLD = 90


def atr14(h, l, c):
    return talib.ATR(h.astype(float), l.astype(float), c.astype(float), timeperiod=14)


def outcome_arrays(o, h, l, c, mult: float = 2.0, rr: float = 2.0, gap_at_open: bool = False, short: bool = False,
                   entry_close: bool = False):
    """Para CADA candle t como candle do sinal: (r0, índice de saída) da entrada em o[t+1].
    r0 = R sem custo. NaN se não dá para calcular (ATR NaN ou dados acabam antes do fim)."""
    n = len(c)
    a = atr14(h, l, c)
    r0 = np.full(n, np.nan)
    ex = np.full(n, -1)
    for t in range(n - 1):
        if np.isnan(a[t]):
            continue
        entry = c[t] if entry_close else o[t + 1]
        risk = mult * a[t]
        sg = -1.0 if short else 1.0
        stop = entry - sg * risk
        tp = entry + sg * rr * risk
        end = min(n, t + 1 + MAX_HOLD)  # candles t+1 .. t+MAX_HOLD
        done = False
        for j in range(t + 1, end):
            hit_stop = (h[j] >= stop) if short else (l[j] <= stop)
            hit_tp = (l[j] <= tp) if short else (h[j] >= tp)
            if hit_stop:
                px = stop
                if gap_at_open:
                    px = max(stop, o[j]) if short else min(stop, o[j])
                r0[t], ex[t], done = sg * (px - entry) / risk, j, True
                break
            if hit_tp:
                r0[t], ex[t], done = rr, j, True
                break
        if not done and end - t - 1 >= MAX_HOLD:
            r0[t], ex[t] = sg * (c[end - 1] - entry) / risk, end - 1
    return r0, ex, a


def trades_from_signal(sig: np.ndarray, r0: np.ndarray, ex: np.ndarray, first: int = 0):
    """1 trade por vez: percorre os sinais em ordem e pula os que caem dentro de um trade aberto."""
    out = []
    busy = -1
    for t in np.flatnonzero(sig):
        if t < first or t <= busy or np.isnan(r0[t]):
            continue
        out.append(t)
        busy = ex[t]
    return out
