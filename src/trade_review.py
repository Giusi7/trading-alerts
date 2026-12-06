"""Revisão de trades fechados: o que o preço fez entre a entrada e a saída.

Mostra, candle a candle (4h), máxima/mínima/fechamento, o quanto o trade andou a favor
(em R) antes de voltar, a tendência do diário e o BTC no mesmo período.
Uso: python src/trade_review.py   (lê os trades do mês do branch "estado" via state.json)
"""

from __future__ import annotations

import json
import os
import sys

import pandas as pd

import data
from config import TZ_LOCAL, WATCHLIST
from models import donchian_stretch
from strategy import Engine

REVIEW = os.environ.get("REVIEW", "XDC/USD,INJ/USD,XMR/USD")


def main() -> int:
    os.makedirs("results", exist_ok=True)
    try:
        state = json.load(open("state.json", encoding="utf-8"))
    except FileNotFoundError:
        state = {}
    trades = [t for t in state.get("_trades", []) if t["asset"] in REVIEW.split(",")]
    by = {a.name: a for a in WATCHLIST}
    btc = by["BTC/USD"]
    btc_eng = Engine(data.resample_4h(data.hourly(btc, 30), btc), data.daily(btc, 400), btc.tz)
    md = ["# Revisão de trades", ""]
    for t in trades[-6:]:
        a = by[t["asset"]]
        eng = Engine(data.resample_4h(data.hourly(a, 60), a), data.daily(a, 400), a.tz)
        df = eng.df
        since = pd.Timestamp(t["since"])
        i0 = int((df["end"] <= since).sum()) - 1
        bull = t["dir"] == "BUY"
        risk = abs(t["entry"] - t["stop"])
        md += [f"## {a.name} {t['dir']} — {t.get('outcome') or 'aberto'} {t.get('r')}", "",
               f"Entrada {t['entry']:.6g} · Stop {t['stop']:.6g} · TP1 {t['tp1']:.6g} · "
               f"risco {risk / t['entry'] * 100:.2f}% · esticamento na entrada "
               f"{donchian_stretch(eng, i0, bull):.2f} ATR · ATR {eng.atr[i0] / t['entry'] * 100:.2f}%", "",
               "| Candle (Suíça) | Máx | Mín | Fech | Melhor até aqui (R) | Diário | BTC fech |",
               "|---|---|---|---|---|---|---|"]
        best = 0.0
        for j in range(i0, min(df.shape[0], i0 + 30)):
            hi, lo, cl = df["high"].iloc[j], df["low"].iloc[j], df["close"].iloc[j]
            if j > i0:
                fav = (hi - t["entry"]) if bull else (t["entry"] - lo)
                best = max(best, fav / risk)
            end = df["end"].iloc[j]
            k = int((btc_eng.df["end"] <= end).sum()) - 1
            btc_c = btc_eng.df["close"].iloc[k] if k >= 0 else float("nan")
            md.append(f"| {end.tz_convert(TZ_LOCAL):%d/%m %H:%M} | {hi:.6g} | {lo:.6g} | {cl:.6g} | "
                      f"{best:+.2f} | {eng.daily_at(j)} | {btc_c:.0f} |")
            if t.get("closed") and end > pd.Timestamp(t["closed"]):
                break
        md.append("")
    with open("results/trade_review.md", "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
