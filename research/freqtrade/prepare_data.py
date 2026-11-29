"""Baixa 2 anos de candles 1h (Yahoo) das criptos do WATCHLIST e grava no formato do Freqtrade.

- Candles de 4h: MESMA função do projeto (data.resample_4h, âncora 00:00 UTC), com volume somado.
- Candles diários (1d): usados só para a tendência do diário (como no projeto).
- Saída: <userdir>/data/kraken/BASE_USD-4h.feather e BASE_USD-1d.feather
Uso:  python research/freqtrade/prepare_data.py <userdir> [dias=728]
"""
from __future__ import annotations

import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
import data  # noqa: E402
from config import WATCHLIST  # noqa: E402


def yahoo_ohlcv(symbol: str, interval: str, days: int) -> pd.DataFrame:
    now = int(time.time())
    params = {"interval": interval, "period1": now - days * 86400, "period2": now,
              "includePrePost": "false"}
    d = None
    for host in ("query1", "query2"):
        try:
            d = data._get(f"https://{host}.finance.yahoo.com/v8/finance/chart/{symbol}", params)
            break
        except RuntimeError:
            continue
    r = d["chart"]["result"][0]
    q = r["indicators"]["quote"][0]
    df = pd.DataFrame({c: q.get(c) for c in ["open", "high", "low", "close", "volume"]},
                      index=pd.to_datetime(r["timestamp"], unit="s", utc=True)).dropna(subset=["open", "high", "low", "close"])
    df["volume"] = df["volume"].fillna(0.0)
    df = df[~df.index.duplicated(keep="last")].sort_index()
    return df.astype(float)


def main() -> None:
    userdir = Path(sys.argv[1])
    days = int(sys.argv[2]) if len(sys.argv) > 2 else 728
    out = userdir / "data" / "kraken"
    out.mkdir(parents=True, exist_ok=True)
    ok = []
    for a in WATCHLIST:
        if a.market != "crypto":
            continue
        try:
            h1 = yahoo_ohlcv(a.yahoo, "1h", days)
            h4 = data.resample_4h(h1[["open", "high", "low", "close"]], a, datetime.now(timezone.utc))
            vol = h1["volume"].resample("4h").sum()
            h4["volume"] = vol.reindex(h4.index).fillna(0.0)
            d1 = yahoo_ohlcv(a.yahoo, "1d", 1100)
            d1.index = d1.index.normalize()  # Yahoo diário cripto = dia UTC
            d1 = d1[~d1.index.duplicated(keep="last")]
            base = a.name.split("/")[0]
            for tf, df in (("4h", h4[["open", "high", "low", "close", "volume"]]),
                           ("1d", d1[["open", "high", "low", "close", "volume"]])):
                x = df.copy()
                x.index.name = "date"
                x = x.reset_index()
                x["date"] = x["date"].astype("datetime64[ms, UTC]")
                x.to_feather(out / f"{base}_USD-{tf}.feather")
            ok.append(base)
            print("ok", base, len(h4), flush=True)
        except Exception as e:  # noqa: BLE001
            print("ERRO", a.name, e, flush=True)
    (out / "_pairs.txt").write_text("\n".join(f"{b}/USD" for b in ok))


if __name__ == "__main__":
    main()
