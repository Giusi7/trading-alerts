"""Testa as confirmações Displacement e Premium/Discount na Varrida de liquidez.

Treino = 1º ano, Prova = 2º ano, custos descontados, 1 trade por vez por ativo.
"""

from __future__ import annotations

import os
import sys
import traceback

import data
from config import TZ_LOCAL, WATCHLIST
from models import sweep_idea
from research import Trade, cost_price, simulate, st
from strategy import Engine

VARIANTS = {
    "1 Base (varrida atual)": {},
    "2 + Displacement (corpo ≥ 0,8 ATR)": {"displacement": True, "disp_atr": 0.8},
    "3 + Displacement forte (≥ 1,0 ATR)": {"displacement": True, "disp_atr": 1.0},
    "4 + Premium/Discount": {"pd_zone": True},
    "5 + Displacement + Premium/Discount": {"displacement": True, "pd_zone": True, "disp_atr": 0.8},
}
MARKETS = {"forex": "Forex", "crypto": "Cripto", "us_stock": "Ações EUA", "eu_stock": "Ações Europa"}


def run(eng: Engine, asset, opts: dict) -> list[dict]:
    rows, busy = [], -1
    for t in range(70, eng.n):
        if t <= busy:
            continue
        idea = sweep_idea(eng, t, **opts)
        if not idea:
            continue
        tr = Trade(asset.name, asset.market, t, eng.df.index[t], idea.direction,
                   idea.entry, idea.stop, idea.tp1)
        res = simulate(eng, tr, cost_price(asset, idea.entry))
        if res is None:
            break
        rows.append({"market": asset.market, "time": tr.time, "r": res[0]})
        busy = res[1]
    return rows


def cell(s: dict) -> str:
    if s["n"] == 0:
        return "0 | – | –"
    return f"{s['n']} | {s['win']:.0f}% | {s['avg']:+.2f}R"


def main() -> int:
    os.makedirs("results", exist_ok=True)
    engines = []
    for a in WATCHLIST:
        try:
            engines.append((a, Engine(data.resample_4h(data.hourly(a, 728), a), data.daily(a, 1100), a.tz)))
            print("ok", a.name, flush=True)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
    first = min(e.df.index[0] for _, e in engines)
    last = max(e.df.index[-1] for _, e in engines)
    split = first + (last - first) / 2

    md = ["# Confirmações: Displacement e Premium/Discount", "",
          f"Treino {first.tz_convert(TZ_LOCAL):%Y-%m-%d} → {split.tz_convert(TZ_LOCAL):%Y-%m-%d} | "
          f"Prova → {last.tz_convert(TZ_LOCAL):%Y-%m-%d}. {len(engines)} ativos, custos descontados.", "",
          "## Todos os mercados (Trades | Acerto | Média)", "",
          "| Versão | TREINO | | | PROVA | | | PF prova |", "|---|---|---|---|---|---|---|---|"]
    mk = ["", "## Média por trade, por mercado (treino → prova, nº trades total)", "",
          "| Versão | " + " | ".join(MARKETS.values()) + " |", "|---" * (len(MARKETS) + 1) + "|"]
    for name, opts in VARIANTS.items():
        rows = []
        for a, eng in engines:
            rows += run(eng, a, opts)
        tr = [x for x in rows if x["time"] < split]
        te = [x for x in rows if x["time"] >= split]
        s_te = st(te)
        pf = "–" if s_te["n"] == 0 else ("∞" if s_te["pf"] == float("inf") else f"{s_te['pf']:.2f}")
        md.append(f"| {name} | {cell(st(tr))} | {cell(s_te)} | {pf} |")
        cells = []
        for m in MARKETS:
            a1 = st([x for x in tr if x["market"] == m])
            a2 = st([x for x in te if x["market"] == m])
            n = a1["n"] + a2["n"]
            cells.append("–" if n == 0 else
                         f"{a1.get('avg', 0):+.2f} → {a2.get('avg', 0):+.2f} ({n})")
        mk.append(f"| {name} | " + " | ".join(cells) + " |")
        print("done", name, flush=True)
    md += mk
    with open("results/confirm_research.md", "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
