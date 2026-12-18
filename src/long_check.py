"""Checagem: o mesmo período (últimos ~2 anos) com dados Yahoo (os do sistema) vs Dukascopy.
Se o resultado mudar muito só por trocar a fonte, a diferença 2 anos x 10 anos pode ser dos dados."""

from __future__ import annotations

import os
import sys

import pandas as pd

import data
import longdata
from config import WATCHLIST
from model_stats import trades_for
from research import st
from strategy import Engine


def main() -> int:
    os.makedirs("results", exist_ok=True)
    md = ["# Checagem Yahoo x Dukascopy (mesmo período, forex ALTA = Varrida)", "",
          "| Par | Fonte | Trades | Acerto | Média | Total | MUITO ALTA média (n) |", "|---|---|---|---|---|---|---|"]
    tot = {"Yahoo": [], "Dukascopy": [], "Yahoo_m": [], "Dukascopy_m": []}
    same = both = 0
    for a in [x for x in WATCHLIST if x.market == "forex"]:
        y = data.hourly(a, 728)
        d = longdata.forex_hourly(a, 2016)
        d = d[d.index >= y.index.min()]
        dl = data.daily(a, 1100)
        res = {}
        for name, h1 in (("Yahoo", y), ("Dukascopy", d)):
            got = trades_for(Engine(data.resample_4h(h1, a), dl, a.tz), a)
            res[name] = got
            tot[name] += got["VARRIDA"]
            tot[name + "_m"] += got["VARRIDA_PDSESS"]
            s, m = st(got["VARRIDA"]), st(got["VARRIDA_PDSESS"])
            md.append(f"| {a.name} | {name} | {s['n']} | {s.get('win', 0):.0f}% | {s.get('avg', 0):+.2f}R | "
                      f"{s.get('tot', 0):+.1f}R | {m.get('avg', 0):+.2f}R ({m['n']}) |")
        ty = {str(x["time"]) for x in res["Yahoo"]["VARRIDA"]}
        td = {str(x["time"]) for x in res["Dukascopy"]["VARRIDA"]}
        same += len(ty & td)
        both += len(ty | td)
    md += ["", "| Total | Trades | Acerto | Média | Total R |", "|---|---|---|---|---|"]
    for k, v in tot.items():
        s = st(v)
        md.append(f"| {k} | {s['n']} | {s.get('win', 0):.0f}% | {s.get('avg', 0):+.2f}R | {s.get('tot', 0):+.1f}R |")
    md += ["", f"Trades com a mesma entrada nas duas fontes: {same} de {both}."]
    out = "\n".join(md) + "\n"
    open("results/long_check.md", "w", encoding="utf-8").write(out)
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
