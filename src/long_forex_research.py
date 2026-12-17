"""Pesquisa (17/12/2026): o forex ALTA (Varrida) e MUITO ALTA (Varrida + PD+SESS) em ~10 anos.

Só pesquisa: nada no sistema muda. Mesmos modelos, custos e simulação do model_stats (que usa 2 anos).
Mostra o resultado ano a ano, a pior sequência de stops e a maior queda da conta com 5% e 10% de risco
(trades em ordem de entrada, um de cada vez — na vida real trades simultâneos podem piorar a queda).
Resultado passado não garante resultado futuro.
"""

from __future__ import annotations

import os
import sys
import traceback

import pandas as pd

import data
import longdata
from config import WATCHLIST
from model_stats import trades_for
from research import st
from strategy import Engine


def streak(rs: list[float]) -> int:
    worst = cur = 0
    for r in rs:
        cur = cur + 1 if r < 0 else 0
        worst = max(worst, cur)
    return worst


def drawdown(rs: list[float], pct: float) -> tuple[float, float]:
    """(maior queda %, saldo final em múltiplos) com risco fixo de pct% do saldo atual."""
    bal = peak = 1.0
    dd = 0.0
    for r in rs:
        bal *= 1 + r * pct / 100
        peak = max(peak, bal)
        dd = max(dd, 1 - bal / peak)
    return dd * 100, bal


def main() -> int:
    os.makedirs("results", exist_ok=True)
    rows = {"VARRIDA": [], "VARRIDA_PDSESS": []}
    info = []
    for a in [x for x in WATCHLIST if x.market == "forex"]:
        try:
            h1 = longdata.forex_hourly(a, 2016)
            eng = Engine(data.resample_4h(h1, a), data.daily(a, 4200), a.tz)
            got = trades_for(eng, a)
            for k in rows:
                rows[k] += got[k]
            info.append(f"{a.name}: {h1.index.min():%Y-%m-%d} → {h1.index.max():%Y-%m-%d}, {len(h1)} candles 1h")
            print("ok", info[-1], flush=True)
        except Exception:  # noqa: BLE001
            traceback.print_exc()

    md = ["# Forex ALTA e MUITO ALTA em ~10 anos (dados Dukascopy)", "",
          "> Só pesquisa — nada no sistema mudou. Resultado passado não garante resultado futuro.", "",
          *[f"- {x}" for x in info], ""]
    for key, name in (("VARRIDA", "ALTA (Varrida forex)"), ("VARRIDA_PDSESS", "MUITO ALTA (Varrida + PD+SESS)")):
        df = pd.DataFrame(rows[key])
        if df.empty:
            md += [f"## {name}", "", "sem trades", ""]
            continue
        df["time"] = pd.to_datetime(df["time"], utc=True)
        df = df.sort_values("time")
        s = st(df.to_dict("records"))
        md += [f"## {name}", "",
               f"Total: {s['n']} trades, acerto {s.get('win', 0):.0f}%, média {s.get('avg', 0):+.2f}R, "
               f"total {s.get('tot', 0):+.1f}R", "",
               "| Ano | Trades | Acerto | Média | Total | Pior sequência de stops | Maior queda com 5% | com 10% |",
               "|---|---|---|---|---|---|---|---|"]
        for y, sub in df.groupby(df["time"].dt.year):
            sy = st(sub.to_dict("records"))
            rs = sub["r"].tolist()
            md.append(f"| {y} | {sy['n']} | {sy.get('win', 0):.0f}% | {sy.get('avg', 0):+.2f}R | "
                      f"{sy.get('tot', 0):+.1f}R | {streak(rs)} | {drawdown(rs, 5)[0]:.0f}% | {drawdown(rs, 10)[0]:.0f}% |")
        rs = df["r"].tolist()
        d5, d10 = drawdown(rs, 5), drawdown(rs, 10)
        md += ["", f"Pior sequência de stops em ~10 anos: **{streak(rs)}**. "
               f"Maior queda da conta: **{d5[0]:.0f}%** com 5% de risco, **{d10[0]:.0f}%** com 10%.", ""]
        pair = df.groupby("asset")["r"].agg(["count", "mean", "sum"]).sort_values("sum", ascending=False)
        md += ["| Par | Trades | Média | Total |", "|---|---|---|---|"]
        md += [f"| {p} | {int(r['count'])} | {r['mean']:+.2f}R | {r['sum']:+.1f}R |" for p, r in pair.iterrows()]
        md.append("")
    out = "\n".join(md) + "\n"
    with open("results/long_forex.md", "w", encoding="utf-8") as fh:
        fh.write(out)
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
