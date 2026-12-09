"""Etiqueta "Zona do diário (Alex G)" — SÓ INFORMATIVA, não muda nenhum sinal.

Inspirada no estilo "Set and Forget" (FXAlexG): áreas de interesse marcadas no DIÁRIO pelos
FECHAMENTOS (corpo), não pavios. Pesquisa alexg_research (2 anos, forex): sinais da Varrida
numa zona do diário deram +0.39R; fora dela, -0.03R. Ainda não provado no 1º ano → só etiqueta.
Desligar: ALEX_G_ZONA_DIARIO = False em config.py.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

LOOKBACK_DAYS = 120
NEAR_ATR = 0.5  # a no máximo 0.5 ATR diário de um topo/fundo de fechamento


def _naive(idx) -> pd.DatetimeIndex:
    idx = pd.DatetimeIndex(idx)
    return idx.tz_convert(None) if idx.tz is not None else idx


def daily_zone(daily: pd.DataFrame, when, price: float) -> float | None:
    """Nível da zona do diário mais perto do preço (topos/fundos por fechamento, k=3, dos
    últimos 120 dias até o dia ANTERIOR), ou None se o preço não está numa zona."""
    if daily is None or daily.empty:
        return None
    d = daily.copy()
    d.index = _naive(d.index)
    when = pd.Timestamp(when)
    when = when.tz_convert(None) if when.tzinfo is not None else when
    d = d[d.index < when.normalize()]
    if len(d) < 30:
        return None
    h, l, c = d["high"], d["low"], d["close"]
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    atr_d = float(tr.rolling(14).mean().iloc[-1])
    if np.isnan(atr_d):
        return None
    cl = c.tail(LOOKBACK_DAYS).to_numpy()
    levels = [cl[i] for i in range(3, len(cl) - 3)
              if cl[i] == cl[i - 3:i + 4].max() or cl[i] == cl[i - 3:i + 4].min()]
    near = [x for x in levels if abs(price - x) <= NEAR_ATR * atr_d]
    return min(near, key=lambda x: abs(price - x)) if near else None


def annotate(idea, daily: pd.DataFrame, when) -> None:
    """Acrescenta a linha do Alex G ao e-mail e guarda a etiqueta no trade (para medir depois)."""
    from strategy import fmt
    lvl = daily_zone(daily, when, float(idea.entry))
    idea.tags["alexg_zona"] = lvl is not None
    if lvl is not None:
        idea.reasons.append(f"📍 Zona do diário (Alex G): SIM ✅ — o sinal está numa zona forte do diário "
                            f"(~{fmt(lvl)}). Nos testes de 2 anos esses deram +0,39R por trade.")
    else:
        idea.reasons.append("📍 Zona do diário (Alex G): não — sinal fora das zonas do diário. Nos testes "
                            "de 2 anos esses renderam bem menos (~0R). Só informativo.")
