"""Histórico LONGO de forex (1h) para PESQUISA — não é usado pelo scanner.

Fonte: arquivos públicos de candles da Dukascopy (BID, 1h, um arquivo por mês, LZMA).
Os meses que ainda não têm arquivo (mês atual) são completados com o Yahoo.
"""

from __future__ import annotations

import lzma
import os
import struct
import sys
import time
from datetime import datetime, timezone

import pandas as pd
import requests

import data

URL = "https://datafeed.dukascopy.com/datafeed/{sym}/{y}/{m:02d}/BID_candles_hour_1.bi5"
UA = {"User-Agent": "Mozilla/5.0 (research script)"}


CACHE = os.environ.get("DUKAS_CACHE", "cache/dukas")


def _month(sym: str, y: int, m: int, point: float) -> list[tuple]:
    path = os.path.join(CACHE, sym, f"{y}-{m:02d}.csv")
    if os.path.exists(path):
        df = pd.read_csv(path)
        return list(df.itertuples(index=False, name=None))
    rows = _download(sym, y, m, point)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    pd.DataFrame(rows, columns=["t", "open", "high", "low", "close"]).to_csv(path, index=False)
    return rows


def _download(sym: str, y: int, m: int, point: float) -> list[tuple]:
    url = URL.format(sym=sym, y=y, m=m - 1)  # mês começa em 00 na Dukascopy
    time.sleep(1.0)  # a Dukascopy limita pedidos rápidos (503)
    for i in range(8):
        try:
            r = requests.get(url, headers=UA, timeout=60)
            if r.status_code == 404:
                return []
            r.raise_for_status()
            break
        except Exception:  # noqa: BLE001
            if i == 7:
                raise
            time.sleep(min(10 * 2 ** i, 120))
    if not r.content:
        return []
    raw = lzma.decompress(r.content)
    start = datetime(y, m, 1, tzinfo=timezone.utc).timestamp()
    out = []
    for off in range(0, len(raw) - 23, 24):
        t, o, c, lo, hi, vol = struct.unpack(">5if", raw[off:off + 24])
        if vol <= 0:  # fim de semana / sem negociação
            continue
        out.append((start + t, o * point, hi * point, lo * point, c * point))
    return out


def forex_hourly(asset, start_year: int = 2016) -> pd.DataFrame:
    sym = asset.yahoo.replace("=X", "")
    point = 0.001 if sym.endswith("JPY") else 0.00001
    now = datetime.now(timezone.utc)
    rows = []
    for y in range(start_year, now.year + 1):
        for m in range(1, 13):
            if (y, m) >= (now.year, now.month):
                break
            rows += _month(sym, y, m, point)
    df = pd.DataFrame(rows, columns=["t", "open", "high", "low", "close"])
    df.index = pd.to_datetime(df["t"], unit="s", utc=True)
    df = df.drop(columns="t")
    recent = data.hourly(asset, 60)
    recent = recent[recent.index > df.index.max()]
    df = pd.concat([df, recent])
    df = df[~df.index.duplicated(keep="last")].sort_index()
    return df.astype(float)


if __name__ == "__main__":  # baixa um par para o cache: python src/longdata.py EURUSD
    from config import WATCHLIST, _fx
    a = next((x for x in WATCHLIST if x.yahoo == sys.argv[1] + "=X"), None) or _fx(sys.argv[1])
    t0 = time.time()
    df = forex_hourly(a, 2016)
    print(f"{sys.argv[1]}: {len(df)} candles, {df.index.min()} → {df.index.max()} ({time.time() - t0:.0f}s)")
