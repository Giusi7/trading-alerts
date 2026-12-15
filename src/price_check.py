"""Checagem rápida (não faz parte do sistema): preço e caminho desde o sinal."""
import sys
import pandas as pd
import data
from config import WATCHLIST

CHECK = {"ONDO/USD": "2026-12-15T00:00:00Z", "NEAR/USD": "2026-12-14T16:00:00Z"}
for a in WATCHLIST:
    if a.name not in CHECK:
        continue
    h = data.hourly(a, 5)
    h = h[h.index >= pd.Timestamp(CHECK[a.name])]
    print(f"== {a.name}: último {h['close'].iloc[-1]:.5f} em {h.index[-1]} | "
          f"mín {h['low'].min():.5f} ({h['low'].idxmin()}) | máx {h['high'].max():.5f} ({h['high'].idxmax()})")
    print(h[["open", "high", "low", "close"]].tail(10).round(5).to_string())
sys.exit(0)
