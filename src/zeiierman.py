"""Recriação em Python do indicador "Consolidation Range with Signals (Zeiierman)".

Indicador original: © Zeiierman, licença CC BY-NC-SA 4.0
(https://creativecommons.org/licenses/by-nc-sa/4.0/). Esta é uma adaptação para
uso pessoal e não comercial, com a mesma licença, a partir do código Pine v6
fornecido pelo usuário. Configurações = as que o usuário usa no TradingView.

Única diferença conhecida: o original usa a média de 2000 candles para 'r'. Quando
há menos histórico (ex.: ações com ~1000 candles de 4h no Yahoo), usamos a média
do que existe (mínimo 300 candles). Isso só muda a escala da faixa.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

# Configurações do usuário (iguais ao TradingView dele)
METHOD = "ADX"
LEN = 10
BAND_MULT = 1.8
COOLDOWN = 20
SL_MULT, TP1_MULT, TP2_MULT, TP3_MULT = 0.4, 0.5, 1.0, 2.0
ADX_THRESH, ADX_SMOOTH = 17, 10
VOL_STD, VOL_VAR, VOL_ATR = 0.8, 0.8, 0.9
R_WINDOW, R_MIN_PERIODS = 2000, 300


def _rma(x: np.ndarray, n: int) -> np.ndarray:
    """ta.rma do Pine (média de Wilder, semente = média simples)."""
    out = np.full(len(x), np.nan)
    start = None
    for i in range(len(x)):
        if np.isnan(x[i]):
            continue
        if start is None:
            if i + 1 >= n and not np.isnan(x[i - n + 1 : i + 1]).any():
                out[i] = np.mean(x[i - n + 1 : i + 1])
                start = i
            continue
        out[i] = (out[i - 1] * (n - 1) + x[i]) / n
    return out


def adx(h: np.ndarray, l: np.ndarray, c: np.ndarray, di_len: int, smooth: int) -> np.ndarray:
    """ta.dmi(di_len, smooth) -> ADX."""
    up = np.diff(h, prepend=np.nan)
    down = -np.diff(l, prepend=np.nan)
    plus_dm = np.where((up > down) & (up > 0), up, 0.0)
    minus_dm = np.where((down > up) & (down > 0), down, 0.0)
    plus_dm[0] = minus_dm[0] = np.nan
    prev_c = np.concatenate([[np.nan], c[:-1]])
    tr = np.fmax(h - l, np.fmax(np.abs(h - prev_c), np.abs(l - prev_c)))
    tr[0] = h[0] - l[0]
    tr_r = _rma(tr, di_len)
    with np.errstate(invalid="ignore", divide="ignore"):
        plus = 100 * _rma(plus_dm, di_len) / tr_r
        minus = 100 * _rma(minus_dm, di_len) / tr_r
        s = plus + minus
        dx = 100 * np.abs(plus - minus) / np.where(s == 0, 1, s)
    return _rma(dx, smooth)


@dataclass
class ZSignal:
    t: int
    direction: str  # BUY | SELL
    entry: float
    sl: float
    tp1: float
    tp2: float
    tp3: float
    r: float
    range_hi: float  # banda da última consolidação
    range_lo: float


class Zeiierman:
    def __init__(self, df: pd.DataFrame):
        o = df["open"].to_numpy(float)
        h = df["high"].to_numpy(float)
        l = df["low"].to_numpy(float)
        c = df["close"].to_numpy(float)
        n = len(c)
        self.n = n

        if METHOD == "ADX":
            ax = adx(h, l, c, LEN, ADX_SMOOTH)
            detected = np.where(np.isnan(ax), False, ax < ADX_THRESH)
        else:
            lr = pd.Series(np.log(c / np.concatenate([[np.nan], c[:-1]])))
            std = lr.rolling(LEN).std(ddof=0)
            var = lr.rolling(LEN).var(ddof=0)
            prev_c = np.concatenate([[np.nan], c[:-1]])
            tr = pd.Series(np.fmax(h - l, np.fmax(np.abs(h - prev_c), np.abs(l - prev_c))))
            atr_now = pd.Series(_rma(tr.to_numpy(), LEN))
            detected = ((std < std.rolling(LEN).mean() * VOL_STD)
                        & (var < var.rolling(LEN).mean() * VOL_VAR)
                        & (atr_now < atr_now.rolling(LEN).mean() * VOL_ATR)).to_numpy()
        self.detected = detected

        diff = np.abs(h - np.concatenate([[np.nan], l[:-1]]))
        r = (pd.Series(2.618 * diff).rolling(R_WINDOW, min_periods=R_MIN_PERIODS).mean()
             * BAND_MULT).to_numpy()
        self.r = r

        filt = np.full(n, np.nan)
        visible = np.zeros(n, bool)
        prev_hi = np.full(n, np.nan)
        prev_lo = np.full(n, np.nan)
        signals: list[ZSignal] = []
        rv = False
        p_hi = p_lo = np.nan
        last_break = None
        rf = np.nan
        for i in range(n):
            if detected[i]:
                rv = True
            if np.isnan(r[i]):
                filt[i] = np.nan
                continue
            prev = rf if not np.isnan(rf) else 0.0  # nz(rngfilt[1])
            # rangefilter(): só muda quando o fechamento se afasta ≥ r da linha
            if c[i] >= prev + r[i] or c[i] <= prev - r[i]:
                new = c[i]
            else:
                new = prev
            step_up = not np.isnan(rf) and new > rf
            step_down = not np.isnan(rf) and new < rf
            rf = new
            filt[i] = rf
            hiband, loband = rf + r[i], rf - r[i]
            if detected[i]:
                p_hi, p_lo = hiband, loband
            if not detected[i] and i > 0 and (c[i - 1] > p_hi or c[i - 1] < p_lo):
                rv = False
            visible[i] = rv
            prev_hi[i], prev_lo[i] = p_hi, p_lo
            can = last_break is None or i - last_break >= COOLDOWN
            if rv and can and (step_up or step_down):
                bull = step_up
                base = rf
                sign = 1 if bull else -1
                signals.append(ZSignal(
                    i, "BUY" if bull else "SELL", c[i],
                    base - sign * r[i] * SL_MULT,
                    base + sign * r[i] * TP1_MULT,
                    base + sign * r[i] * TP2_MULT,
                    base + sign * r[i] * TP3_MULT,
                    r[i], p_hi, p_lo))
                last_break = i
        self.filt, self.visible = filt, visible
        self.prev_hi, self.prev_lo = prev_hi, prev_lo
        self.signals = signals
        self.by_t = {s.t: s for s in signals}
