"""Pesquisa: comprar o REPIQUE depois de uma queda forte em cripto (2 anos, treino/prova).

Ideia (ex.: BTC caiu ~19% em 2 dias e repicou +10%): depois de uma queda muito esticada,
comprar quando aparece o 1º candle 4h de reversão (fecha acima da máxima do candle anterior).
Stop abaixo da mínima da queda (mín. dos últimos 6 candles, no mínimo 1 ATR), alvo 2R.
Variantes fixadas ANTES de ver o resultado. Custos 0,15% ida e volta, 1 trade por moeda,
stop e alvo no mesmo candle = perda. Aprovado só com a regra ALTA do sistema
(n ≥ 50, média ≥ +0.15R, os dois anos > 0) — aqui ainda: ≥ 25 trades em cada ano.
Resultado passado não garante resultado futuro.
"""

from __future__ import annotations

import os
import sys
import traceback

import numpy as np
import pandas as pd

import data
from config import WATCHLIST
from research import cost_price, st
from strategy import Engine

MAX_HOLD = 90
# nome -> (queda mínima em 3 dias, esticamento mínimo abaixo da EMA20 em ATR, só BTC/ETH?)
VARIANTS = {
    "queda ≥10% e ≥3 ATR abaixo da EMA20": (0.10, 3.0, False),
    "queda ≥15% e ≥3 ATR abaixo": (0.15, 3.0, False),
    "queda ≥15% e ≥4 ATR abaixo": (0.15, 4.0, False),
    "queda ≥20% e ≥4 ATR abaixo": (0.20, 4.0, False),
    "queda ≥10% e ≥3 ATR (só BTC/ETH)": (0.10, 3.0, True),
}


def sim(eng: Engine, t: int, entry: float, stop: float, tp: float, cost: float):
    risk = entry - stop
    for j in range(t + 1, min(eng.n, t + 1 + MAX_HOLD)):
        if eng.l[j] <= stop:
            return -1.0 - cost / risk, j
        if eng.h[j] >= tp:
            return (tp - entry) / risk - cost / risk, j
    if t + MAX_HOLD < eng.n:
        return (eng.c[t + MAX_HOLD] - entry) / risk - cost / risk, t + MAX_HOLD
    return None


def trades(eng: Engine, asset, drop: float, stretch: float) -> list[dict]:
    c, h, l, a = eng.c, eng.h, eng.l, eng.atr
    ema = pd.Series(c).ewm(span=20, adjust=False).mean().to_numpy()
    out, busy = [], -1
    for t in range(60, eng.n):
        if t <= busy or np.isnan(a[t]):
            continue
        lo6 = l[t - 6:t + 1].min()
        peak = h[t - 18:t + 1].max()  # 3 dias de candles 4h
        if (peak - lo6) / peak < drop:
            continue
        k = t - 1 - int(np.argmin(c[t - 6:t][::-1]))  # candle do fechamento mais baixo recente
        if (ema[k] - c[k]) / a[k] < stretch:
            continue
        if not (c[t] > h[t - 1] and c[t] > eng.o[t]):  # 1º candle de reversão
            continue
        entry = c[t]
        stop = min(lo6, entry - a[t]) - 0.1 * a[t]
        tp = entry + 2 * (entry - stop)
        res = sim(eng, t, entry, stop, tp, cost_price(asset, entry))
        if res is None:
            break
        out.append({"time": eng.df.index[t], "r": res[0], "asset": asset.name,
                    "trend": eng.daily_at(t)})
        busy = res[1]
    return out


def main() -> int:
    os.makedirs("results", exist_ok=True)
    rows = {v: [] for v in VARIANTS}
    first = last = None
    for a in WATCHLIST:
        if a.market != "crypto":
            continue
        try:
            eng = Engine(data.resample_4h(data.hourly(a, 728), a), data.daily(a, 1100), a.tz)
            first = min(first, eng.df.index[0]) if first is not None else eng.df.index[0]
            last = max(last, eng.df.index[-1]) if last is not None else eng.df.index[-1]
            for v, (drop, stretch, majors) in VARIANTS.items():
                if majors and a.name not in ("BTC/USD", "ETH/USD"):
                    continue
                rows[v] += trades(eng, a, drop, stretch)
            print("ok", a.name, flush=True)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
    split = first + (last - first) / 2
    md = ["# Repique depois de queda forte (cripto, compra, 2 anos)", "",
          f"Corte treino/prova: {split:%Y-%m-%d}. Aprovado = n ≥ 50, média ≥ +0.15R, "
          "≥ 25 trades e média > 0 em cada ano.", "", "> Resultado passado não garante resultado futuro.", "",
          "| Variante | Trades | Acerto | Média | Total | 1º ano | 2º ano | Pior seq. | Aprovado |",
          "|---|---|---|---|---|---|---|---|---|"]
    for v, rs in rows.items():
        s = st(rs)
        if not s["n"]:
            md.append(f"| {v} | 0 | – | – | – | – | – | – | – |")
            continue
        r1 = [x for x in rs if x["time"] < split]
        r2 = [x for x in rs if x["time"] >= split]
        s1, s2 = st(r1), st(r2)
        ok = (s["n"] >= 50 and s["avg"] >= 0.15 and s1["n"] >= 25 and s2["n"] >= 25
              and s1.get("avg", 0) > 0 and s2.get("avg", 0) > 0)
        md.append(f"| {v} | {s['n']} | {s['win']:.0f}% | {s['avg']:+.2f}R | {s['tot']:+.0f}R | "
                  f"{s1.get('avg', 0):+.2f}R ({s1['n']}) | {s2.get('avg', 0):+.2f}R ({s2['n']}) | "
                  f"{s['worst']} | {'✅' if ok else '❌'} |")
    with open("results/bounce_research.md", "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
