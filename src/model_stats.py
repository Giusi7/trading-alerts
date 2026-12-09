"""Histórico dos 2 modelos por mercado (2 anos, custos descontados).

Gera results/model_stats.json (usado pelo scanner como 'nota de confiança')
e results/model_stats.md (relatório legível).
"""

from __future__ import annotations

import json
import os
import sys
import traceback

import numpy as np

import data
from config import TZ_LOCAL, WATCHLIST
from models import donchian_alta, donchian_idea, pd_sess_confluence, fvg_fill, fvg_idea, sweep_idea, wide_sweep_idea
from research import Trade, cost_price, simulate, st
from strategy import Engine

MARKETS = ("forex", "crypto", "us_stock", "eu_stock")
LABEL = {"forex": "Forex", "crypto": "Cripto", "us_stock": "Ações EUA", "eu_stock": "Ações Europa"}


def hrs(eng: Engine, i: int, j: int) -> float:
    """Horas reais (relógio) entre o fechamento do candle de entrada e o de saída."""
    return (eng.df["end"].iloc[j] - eng.df["end"].iloc[i]).total_seconds() / 3600


def timing(sel: list[dict]) -> dict:
    """Quanto tempo os acertos levaram até o TP1 e as perdas até o stop."""
    wins = [x["hours"] for x in sel if x["r"] > 0]
    loss = [x["hours"] for x in sel if x["r"] < 0]
    if len(wins) < 10:
        return {}
    q = np.percentile(wins, [25, 50, 75])
    out = {"tp_h25": round(float(q[0]), 1), "tp_h50": round(float(q[1]), 1),
           "tp_h75": round(float(q[2]), 1), "n_win": len(wins)}
    if len(loss) >= 10:
        out["sl_h50"] = round(float(np.median(loss)), 1)
    return out


def trades_for(eng: Engine, asset) -> dict[str, list[dict]]:
    out = {"VARRIDA": [], "VARRIDA_PDSESS": [], "VARRIDA_AMPLA": [], "DONCHIAN": [], "DONCHIAN_ALTA": [], "FVG": []}
    cost = lambda p: cost_price(asset, p)  # noqa: E731

    # VARRIDA: entrada a mercado no fechamento
    busy = -1
    for t in range(60, eng.n):
        if t <= busy:
            continue
        idea = sweep_idea(eng, t)
        if not idea:
            continue
        tr = Trade(asset.name, asset.market, t, eng.df.index[t], idea.direction,
                   idea.entry, idea.stop, idea.tp1)
        res = simulate(eng, tr, cost(idea.entry))
        if res is None:
            break
        out["VARRIDA"].append({"asset": asset.name, "market": asset.market,
                               "time": tr.time, "r": res[0],
                 "hours": hrs(eng, tr.idx, res[1])})
        if asset.market == "forex" and all(pd_sess_confluence(eng, t, idea.direction == "BUY")):
            out["VARRIDA_PDSESS"].append(out["VARRIDA"][-1])  # subconjunto MUITO ALTA
        busy = res[1]

    # VARRIDA AMPLA (extra): só os sinais que a Varrida atual não pega
    busy = -1
    for t in range(60, eng.n):
        if t <= busy:
            continue
        idea = wide_sweep_idea(eng, t)
        if not idea:
            continue
        tr = Trade(asset.name, asset.market, t, eng.df.index[t], idea.direction,
                   idea.entry, idea.stop, idea.tp1)
        res = simulate(eng, tr, cost(idea.entry))
        if res is None:
            break
        out["VARRIDA_AMPLA"].append({"asset": asset.name, "market": asset.market,
                                     "time": tr.time, "r": res[0],
                 "hours": hrs(eng, tr.idx, res[1])})
        busy = res[1]

    # DONCHIAN (extra, cripto): rompimento de 20 dias a favor do diário
    busy = -1
    for t in range(60, eng.n):
        if t <= busy:
            continue
        idea = donchian_idea(eng, t)
        if not idea:
            continue
        tr = Trade(asset.name, asset.market, t, eng.df.index[t], idea.direction,
                   idea.entry, idea.stop, idea.tp1)
        res = simulate(eng, tr, cost(idea.entry))
        if res is None:
            break
        out["DONCHIAN"].append({"asset": asset.name, "market": asset.market,
                                "time": tr.time, "r": res[0],
                 "hours": hrs(eng, tr.idx, res[1])})
        if donchian_alta(eng, t, idea):  # subconjunto ALTA (venda + não esticado)
            out["DONCHIAN_ALTA"].append(out["DONCHIAN"][-1])
        busy = res[1]

    # FVG: ordem limite; executa se o preço voltar ao meio do FVG
    busy = -1
    t = 60
    while t < eng.n:
        if t <= busy:
            t += 1
            continue
        idea = fvg_idea(eng, t)
        if not idea:
            t += 1
            continue
        filled_at = None
        for u in range(t + 1, eng.n):
            s = fvg_fill(eng, idea, u)
            if s == "filled":
                filled_at = u
                break
            if s == "cancel":
                break
        if filled_at is None:
            t += 1
            continue
        tr = Trade(asset.name, asset.market, filled_at, eng.df.index[filled_at],
                   idea.direction, idea.entry, idea.stop, idea.tp1, fill_same_bar=True)
        res = simulate(eng, tr, cost(idea.entry))
        if res is None:
            break
        out["FVG"].append({"asset": asset.name, "market": asset.market,
                           "time": tr.time, "r": res[0],
                 "hours": hrs(eng, tr.idx, res[1])})
        busy = res[1]
        t += 1
    return out


def clean(s: dict) -> dict:
    return {k: (round(float(v), 3) if isinstance(v, (float, np.floating)) else int(v))
            for k, v in s.items() if v != float("inf")}


def main() -> int:
    os.makedirs("results", exist_ok=True)
    rows = {"VARRIDA": [], "VARRIDA_PDSESS": [], "VARRIDA_AMPLA": [], "DONCHIAN": [], "DONCHIAN_ALTA": [], "FVG": []}
    first = last = None
    for a in WATCHLIST:
        try:
            eng = Engine(data.resample_4h(data.hourly(a, 728), a), data.daily(a, 1100), a.tz)
            for k, v in trades_for(eng, a).items():
                rows[k] += v
            first = min(first, eng.df.index[0]) if first is not None else eng.df.index[0]
            last = max(last, eng.df.index[-1]) if last is not None else eng.df.index[-1]
            print("ok", a.name, flush=True)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
    split = first + (last - first) / 2

    stats: dict = {}
    md = ["# Histórico dos modelos (2 anos, custos descontados)", "",
          f"{first.tz_convert(TZ_LOCAL):%Y-%m-%d} → {last.tz_convert(TZ_LOCAL):%Y-%m-%d}. "
          "1º ano = treino, 2º ano = prova.", "",
          "> Resultado passado não garante resultado futuro.", ""]
    for model, rs in rows.items():
        stats[model] = {}
        md += [f"## {model}", "", "| Mercado | Trades | Acerto | Média | PF | 1º ano | 2º ano |",
               "|---|---|---|---|---|---|---|"]
        for m in (*MARKETS, "all"):
            sel = rs if m == "all" else [x for x in rs if x["market"] == m]
            s = st(sel)
            s1 = st([x for x in sel if x["time"] < split])
            s2 = st([x for x in sel if x["time"] >= split])
            stats[model][m] = {**clean(s), "avg_1": round(float(s1.get("avg", 0)), 3),
                               "avg_2": round(float(s2.get("avg", 0)), 3), **timing(sel)}
            name = "**Todos**" if m == "all" else LABEL[m]
            if s["n"] == 0:
                md.append(f"| {name} | 0 | – | – | – | – | – |")
                continue
            pf = "∞" if s["pf"] == float("inf") else f"{s['pf']:.2f}"
            md.append(f"| {name} | {s['n']} | {s['win']:.0f}% | {s['avg']:+.2f}R | {pf} | "
                      f"{s1.get('avg', 0):+.2f}R | {s2.get('avg', 0):+.2f}R |")
        md.append("")
    with open("results/model_stats.json", "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=1, ensure_ascii=False)
    with open("results/model_stats.md", "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
