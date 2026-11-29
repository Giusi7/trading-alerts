"""SHIB e BONK têm preço ~1e-5 e o Freqtrade 2026.10 quebra no arredondamento (tick 1e-9).
Multiplicamos os preços por 1e6 nesses dois (o R é invariante à escala). Rodar DEPOIS de prepare_data.py.
Uso: python research/freqtrade/fix_tiny_prices.py <data/kraken>"""
import sys
from pathlib import Path

import pandas as pd

d = Path(sys.argv[1])
for base in ("SHIB", "BONK"):
    for tf in ("4h", "1d"):
        f = d / f"{base}_USD-{tf}.feather"
        df = pd.read_feather(f)
        if df["close"].iloc[0] < 1e-2:
            for c in ("open", "high", "low", "close"):
                df[c] = df[c] * 1e6
            df.to_feather(f)
            print("escalado", f.name)
