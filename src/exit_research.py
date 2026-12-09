"""Pesquisa de SAÍDAS: proteger o lucro ajuda? (2 anos, treino/prova, custos)

Mesmas entradas do sistema (cripto ALTA = Donchian venda não esticada; forex = Varrida).
Só a forma de sair muda. Regras conservadoras: dentro do candle, o stop é checado ANTES
do ganho (se o candle toca os dois, conta o pior); stop movido só vale a partir do
candle seguinte; prazo máximo 90 candles (igual ao acompanhamento do sistema).
Resultado passado não garante resultado futuro.
"""

from __future__ import annotations

import os
import sys
import traceback

import data
from config import WATCHLIST
from models import donchian_alta, donchian_idea, sweep_idea
from research import cost_price, st
from strategy import Engine

MAX_HOLD = 90
VARIANTS = {
    "atual (stop fixo, alvo 2R)": dict(tp=2.0),
    "stop no zero a zero após +0.5R": dict(tp=2.0, be=0.5),
    "stop no zero a zero após +1R": dict(tp=2.0, be=1.0),
    "metade em +1R, resto em 2R (stop no zero)": dict(tp=2.0, part=1.0),
    "alvo menor: 1.5R": dict(tp=1.5),
    "alvo menor: 1R": dict(tp=1.0),
    "sai se não chegar a +1R em 24h (6 candles)": dict(tp=2.0, stall=(6, 1.0)),
    "sai se não chegar a +1R em 48h (12 candles)": dict(tp=2.0, stall=(12, 1.0)),
    "sai se não chegar a +0.5R em 24h": dict(tp=2.0, stall=(6, 0.5)),
}


def sim(eng: Engine, t: int, bull: bool, entry: float, stop: float, cost: float,
        tp: float, be: float | None = None, part: float | None = None,
        stall: tuple[int, float] | None = None) -> tuple[float, int] | None:
    risk = abs(entry - stop)
    sign = 1 if bull else -1
    s, size, realized, pending = stop, 1.0, 0.0, None
    best = 0.0
    for j in range(t + 1, min(eng.n, t + 1 + MAX_HOLD)):
        if pending is not None:
            s, pending = pending, None
        hi, lo = eng.h[j], eng.l[j]
        if (bull and lo <= s) or (not bull and hi >= s):
            return realized + size * (s - entry) * sign / risk - cost / risk, j
        fav = ((hi - entry) if bull else (entry - lo)) / risk
        best = max(best, fav)
        if part is not None and size == 1.0 and fav >= part:
            realized, size, pending = 0.5 * part, 0.5, entry
        if fav >= tp:
            return realized + size * tp - cost / risk, j
        if be is not None and fav >= be:
            pending = entry
        if stall is not None and j - t >= stall[0] and best < stall[1]:
            return realized + size * (eng.c[j] - entry) * sign / risk - cost / risk, j  # empacou: sai no fechamento
    if t + MAX_HOLD < eng.n:
        j = t + MAX_HOLD
        return realized + size * (eng.c[j] - entry) * sign / risk - cost / risk, j
    return None


def main() -> int:
    os.makedirs("results", exist_ok=True)
    rows = {(g, v): [] for g in ("Cripto ALTA", "Forex Varrida") for v in VARIANTS}
    first = last = None
    for a in WATCHLIST:
        if a.market not in ("crypto", "forex"):
            continue
        try:
            eng = Engine(data.resample_4h(data.hourly(a, 728), a), data.daily(a, 1100), a.tz)
            first = min(first, eng.df.index[0]) if first is not None else eng.df.index[0]
            last = max(last, eng.df.index[-1]) if last is not None else eng.df.index[-1]
            group = "Cripto ALTA" if a.market == "crypto" else "Forex Varrida"
            for v, kw in VARIANTS.items():
                busy = -1
                for t in range(60, eng.n):
                    if t <= busy:
                        continue
                    idea = donchian_idea(eng, t) if a.market == "crypto" else sweep_idea(eng, t)
                    if not idea or (a.market == "crypto" and not donchian_alta(eng, t, idea)):
                        continue
                    res = sim(eng, t, idea.direction == "BUY", idea.entry, idea.stop,
                              cost_price(a, idea.entry), **kw)
                    if res is None:
                        break
                    rows[(group, v)].append({"time": eng.df.index[t], "r": res[0]})
                    busy = res[1]
            print("ok", a.name, flush=True)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
    split = first + (last - first) / 2
    md = ["# Pesquisa de saídas (2 anos, custos, conservadora)", "",
          f"Corte treino/prova: {split:%Y-%m-%d}.", "", "> Resultado passado não garante resultado futuro.", ""]
    for g in ("Cripto ALTA", "Forex Varrida"):
        md += [f"## {g}", "", "| Saída | Trades | Acerto | Média | Total | 1º ano | 2º ano | Pior sequência |",
               "|---|---|---|---|---|---|---|---|"]
        for v in VARIANTS:
            rs = rows[(g, v)]
            s = st(rs)
            if not s["n"]:
                continue
            s1 = st([x for x in rs if x["time"] < split])
            s2 = st([x for x in rs if x["time"] >= split])
            md.append(f"| {v} | {s['n']} | {s['win']:.0f}% | {s['avg']:+.2f}R | {s['tot']:+.0f}R | "
                      f"{s1.get('avg', 0):+.2f}R | {s2.get('avg', 0):+.2f}R | {s['worst']} perdas |")
        md.append("")
    with open("results/exit_research.md", "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
