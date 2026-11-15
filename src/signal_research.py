"""Como aumentar o número de sinais da Varrida sem perder qualidade?

Compara a Varrida ATUAL (4h) com variações mais permissivas e com o 1h.
4h: ~2 anos | 1h: últimos ~9 meses (o 1h tem 4x mais candles).
Custos descontados, 1 trade por vez por ativo, 1ª metade x 2ª metade do período.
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

MARKETS = {"forex": "Forex", "crypto": "Cripto", "us_stock": "Ações EUA", "eu_stock": "Ações Europa"}
VARIANTS = {
    "A 4h ATUAL (diário a favor, R:R ≥ 2)": ("4h", {"trend_mode": "with", "min_rr": 2.0}),
    "B 4h sem filtro do diário": ("4h", {"trend_mode": "any", "min_rr": 2.0}),
    "C 4h diário não contra (neutro ok)": ("4h", {"trend_mode": "not_against", "min_rr": 2.0}),
    "D 4h R:R ≥ 1,5": ("4h", {"trend_mode": "with", "min_rr": 1.5}),
    "E 4h sem diário + R:R ≥ 1,5": ("4h", {"trend_mode": "any", "min_rr": 1.5}),
    "F 1h com diário a favor": ("1h", {"trend_mode": "with", "min_rr": 2.0}),
    "G 1h sem filtro do diário": ("1h", {"trend_mode": "any", "min_rr": 2.0}),
}


def run(eng, asset, opts):
    rows, busy = [], -1
    for t in range(70, eng.n - 1):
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


def main() -> int:
    os.makedirs("results", exist_ok=True)
    engs = {"4h": [], "1h": []}
    for a in WATCHLIST:
        try:
            h1 = data.hourly(a, 728)
            d1 = data.daily(a, 1100)
            engs["4h"].append((a, Engine(data.resample_4h(h1, a), d1, a.tz)))
            h1c = data.closed_1h(h1, a)
            h1c = h1c[h1c.index >= h1c.index[-1] - __import__("pandas").Timedelta(days=270)]
            engs["1h"].append((a, Engine(h1c, d1, a.tz)))
            print("ok", a.name, flush=True)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
    md = ["# Como ter mais sinais? Varrida atual x variações", "",
          f"{len(engs['4h'])} ativos. Custos descontados. 'Sinais/semana' = soma de todos os ativos "
          "(no sistema real forex/ações só em dias úteis e 39 criptos só no fim de semana).", "",
          "> Resultado passado não garante resultado futuro.", "",
          "| Versão | Período | Trades | Sinais/semana | Acerto | Média | 1ª metade | 2ª metade | PF |",
          "|---|---|---|---|---|---|---|---|---|"]
    mk = ["", "## Média por trade, por mercado (1ª metade → 2ª metade, nº trades)", "",
          "| Versão | " + " | ".join(MARKETS.values()) + " |", "|---" * 5 + "|"]
    for name, (tf, opts) in VARIANTS.items():
        rows = []
        for a, e in engs[tf]:
            try:
                rows += run(e, a, opts)
            except Exception:  # noqa: BLE001
                traceback.print_exc()
        first = min(e.df.index[0] for _, e in engs[tf])
        last = max(e.df.index[-1] for _, e in engs[tf])
        split = first + (last - first) / 2
        weeks = (last - first).days / 7
        s, s1, s2 = st(rows), st([x for x in rows if x["time"] < split]), st([x for x in rows if x["time"] >= split])
        if s["n"] == 0:
            md.append(f"| {name} | {tf} | 0 | – | – | – | – | – | – |")
            continue
        md.append(f"| {name} | {first.tz_convert(TZ_LOCAL):%m/%y}–{last.tz_convert(TZ_LOCAL):%m/%y} | "
                  f"{s['n']} | {s['n'] / weeks:.1f} | {s['win']:.0f}% | {s['avg']:+.2f}R | "
                  f"{s1.get('avg', 0):+.2f}R | {s2.get('avg', 0):+.2f}R | {s['pf']:.2f} |")
        cells = []
        for m in MARKETS:
            a1 = st([x for x in rows if x["market"] == m and x["time"] < split])
            a2 = st([x for x in rows if x["market"] == m and x["time"] >= split])
            n = a1["n"] + a2["n"]
            cells.append("–" if n == 0 else f"{a1.get('avg', 0):+.2f} → {a2.get('avg', 0):+.2f} ({n})")
        mk.append(f"| {name} | " + " | ".join(cells) + " |")
        print("done", name, flush=True)
    md += mk
    with open("results/signal_research.md", "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
