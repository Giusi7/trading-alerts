"""Teste de viés de futuro INDEPENDENTE do Freqtrade, no código do projeto (src/models.donchian_idea).
Para cada candle de sinal t: recalcula o sinal com os dados CORTADOS em t (4h até t; diário só até a véspera de D-1) e compara.
Uso: python research/freqtrade/bias_project.py <data/kraken>"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
from models import donchian_idea  # noqa: E402
from strategy import Engine  # noqa: E402

d = Path(sys.argv[1])
rng = np.random.default_rng(0)
checked = diff = 0
for b in ["BTC", "ETH", "SOL", "XRP", "ADA", "DOGE", "LINK", "AVAX", "DOT", "LTC"]:
    h4 = common.load_pair(d, b); h4["end"] = h4.index + pd.Timedelta(hours=4)
    dd = common.load_pair(d, b, "1d")
    full = Engine(h4, dd, "UTC")
    sig = [t for t in range(125, full.n) if donchian_idea(full, t)]
    others = list(rng.choice(np.arange(125, full.n), 40, replace=False))
    for t in sig + others:
        cut = h4.iloc[: t + 1]
        day = h4.index[t].normalize()
        dcut = dd[dd.index <= day - pd.Timedelta(days=1)]   # só dias já fechados
        e2 = Engine(cut, dcut, "UTC")
        a, c = donchian_idea(full, t), donchian_idea(e2, t)
        same = (a is None and c is None) or (a is not None and c is not None and a.direction == c.direction
                                              and abs(a.entry - c.entry) < 1e-9 and abs(a.stop - c.stop) < 1e-6 * a.entry)
        checked += 1
        diff += (not same)
print(f"candles conferidos: {checked}; diferenças entre dados completos e dados cortados: {diff}")
