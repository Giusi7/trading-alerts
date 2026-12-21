"""Histórico LONGO de cripto (1h) para PESQUISA — não é usado pelo scanner.

Fonte: API pública de candles da Coinbase (300 candles por pedido). Moedas que não existem na Coinbase
ficam sem histórico longo (o relatório mostra quais). Cache em cache/coinbase/<moeda>.csv.
"""

from __future__ import annotations

import os
import sys
import time
from datetime import datetime, timedelta, timezone

import pandas as pd
import requests

URL = "https://api.exchange.coinbase.com/products/{p}/candles"
UA = {"User-Agent": "research-script"}
CACHE = os.environ.get("CB_CACHE", "cache/coinbase")
START = datetime(2016, 1, 1, tzinfo=timezone.utc)


def _get(p: str, a: datetime, b: datetime):
    for i in range(8):
        try:
            r = requests.get(URL.format(p=p), params={"granularity": 3600, "start": a.isoformat(), "end": b.isoformat()},
                             headers=UA, timeout=30)
            if r.status_code in (400, 404):
                return None  # par não existe na Coinbase
            if r.status_code == 429:
                raise RuntimeError("429")
            r.raise_for_status()
            return r.json()
        except Exception:  # noqa: BLE001
            if i == 7:
                raise
            time.sleep(min(2 * 2 ** i, 60))


def hourly(asset) -> pd.DataFrame:
    sym = asset.name.split("/")[0]
    path = os.path.join(CACHE, f"{sym}.csv")
    if os.path.exists(path):
        df = pd.read_csv(path)
    else:
        rows, a = [], START
        end = datetime.now(timezone.utc)
        while a < end:
            b = min(a + timedelta(hours=300), end)
            got = _get(f"{sym}-USD", a, b)
            if got is None:
                break
            rows += got
            a = b
            time.sleep(0.15)
        df = pd.DataFrame(rows, columns=["t", "low", "high", "open", "close", "vol"])
        os.makedirs(CACHE, exist_ok=True)
        df.to_csv(path, index=False)
    if df.empty:
        return pd.DataFrame(columns=["open", "high", "low", "close"])
    df.index = pd.to_datetime(df["t"].astype(int), unit="s", utc=True)
    df = df[~df.index.duplicated(keep="last")].sort_index()
    return df[["open", "high", "low", "close"]].astype(float)


if __name__ == "__main__":  # python src/longcrypto.py <shard> <total>
    from config import WATCHLIST
    shard, total = int(sys.argv[1]), int(sys.argv[2])
    coins = [a for a in WATCHLIST if a.market == "crypto"]
    for i, a in enumerate(coins):
        if i % total != shard:
            continue
        t0 = time.time()
        h = hourly(a)
        print(f"{a.name}: {len(h)} candles"
              + (f", {h.index.min():%Y-%m-%d} → {h.index.max():%Y-%m-%d}" if len(h) else " (sem dados)")
              + f" ({time.time() - t0:.0f}s)", flush=True)
