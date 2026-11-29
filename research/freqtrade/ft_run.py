"""Roda um backtest do Freqtrade e devolve os trades com R calculado.

R = (saída − entrada)/(entrada − stop inicial)  −  custo/risco     (custo = fração ida+volta × entrada)
Os custos já vêm descontados pelo Freqtrade (fee por lado); aqui calculamos R SEM custo e depois aplicamos 0,15 % / 0,30 %.
"""
from __future__ import annotations

import json
import os
import subprocess
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

BIN = os.environ.get("FT_BIN", "freqtrade")


def run_backtest(ftdir: Path, strat: str, datadir: str, tag: str, env_extra: dict | None = None,
                 extra_args: list[str] | None = None) -> pd.DataFrame:
    env = {**os.environ, **(env_extra or {})}
    cmd = [BIN, "backtesting", "-c", "config.json", "--userdir", "user_data",
           "--strategy-path", str(Path(__file__).resolve().parent / "strategies"),
           "--strategy", strat, "--datadir", datadir, "--fee", "0.0", "--cache", "none",
           "--export", "trades", "--backtest-directory", f"user_data/bt/{tag}", *(extra_args or [])]
    r = subprocess.run(cmd, cwd=ftdir, env=env, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stdout[-2000:] + r.stderr[-2000:])
    return load_trades(ftdir, tag, strat)


def load_trades(ftdir: Path, tag: str, strat: str) -> pd.DataFrame:
    rd = ftdir / "user_data" / "bt" / tag
    last = json.loads((rd / ".last_result.json").read_text())["latest_backtest"]
    with zipfile.ZipFile(rd / last) as z:
        name = [n for n in z.namelist() if n.endswith(".json") and "_config" not in n and "meta" not in n
                and "market_change" not in n][0]
        data = json.loads(z.read(name))
    tr = pd.DataFrame(data["strategy"][strat]["trades"])
    if tr.empty:
        return tr
    tr["open_date"] = pd.to_datetime(tr["open_date"], utc=True)
    tr["close_date"] = pd.to_datetime(tr["close_date"], utc=True)
    tr["asset"] = tr["pair"].str.split("/").str[0]
    risk = tr["open_rate"] - tr["stop_loss_abs"]  # stop do custom_stoploss (constante)
    tr["risk"] = risk
    tr["r0"] = (tr["close_rate"] - tr["open_rate"]) / risk          # R sem custo
    tr["cost_frac"] = tr["open_rate"] / risk                          # custo de 1 % = 0.01 * isto em R
    tr["sig_time"] = tr["open_date"] - pd.Timedelta(hours=4)        # candle do sinal
    return tr


def r_at(tr: pd.DataFrame, cost: float) -> np.ndarray:
    return (tr["r0"] - cost * tr["cost_frac"]).to_numpy()
