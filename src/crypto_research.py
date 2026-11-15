"""Estratégias pensadas para CRIPTO (tendência), 4h, 2 anos, 64 criptos.

Treino = 1º ano, Prova = 2º ano. Custos descontados (0,15% ida e volta).
1 trade por vez por moeda. Stop e alvo no mesmo candle = perda.
Stop móvel ("chandelier"): maior fechamento desde a entrada − 3 ATR, nunca desce.
Resultado passado não garante resultado futuro.
"""

from __future__ import annotations

import os
import sys
import traceback

import numpy as np
import pandas as pd

import data
from config import TZ_LOCAL, WATCHLIST
from research import cost_price, st
from strategy import Engine

MAX_HOLD = 180  # 30 dias de candles 4h


class Ind:
    def __init__(self, eng: Engine):
        c = pd.Series(eng.c)
        h = pd.Series(eng.h)
        l = pd.Series(eng.l)
        self.ema20 = c.ewm(span=20, adjust=False).mean().to_numpy()
        self.ema50 = c.ewm(span=50, adjust=False).mean().to_numpy()
        self.hh120 = h.rolling(120).max().shift(1).to_numpy()  # máxima de 20 dias (sem o candle atual)
        self.ll120 = l.rolling(120).min().shift(1).to_numpy()
        mid = c.rolling(20).mean()
        sd = c.rolling(20).std(ddof=0)
        self.bb_up = (mid + 2 * sd).to_numpy()
        self.bb_lo = (mid - 2 * sd).to_numpy()
        kc = 1.5 * pd.Series(eng.atr)
        sq = ((mid + 2 * sd) < (mid + kc)) & ((mid - 2 * sd) > (mid - kc))
        self.squeeze_run = sq.astype(int).groupby((~sq).cumsum()).cumsum().to_numpy()


def simulate(eng: Engine, t: int, bull: bool, stop: float, tp: float | None,
             trail: float | None, cost: float):
    """Entrada no fechamento de t. Retorna (R, índice de saída) ou None se ainda aberto."""
    h, l, c, a = eng.h, eng.l, eng.c, eng.atr
    entry = c[t]
    risk = abs(entry - stop)
    if risk <= 0:
        return None
    best = entry
    end = min(eng.n, t + 1 + MAX_HOLD)
    for j in range(t + 1, end):
        hit_stop = l[j] <= stop if bull else h[j] >= stop
        if hit_stop:
            exit_px = min(stop, eng.o[j]) if bull else max(stop, eng.o[j])  # gap: sai na abertura
            r = ((exit_px - entry) if bull else (entry - exit_px)) / risk
            return r - cost / risk, j
        if tp is not None and ((bull and h[j] >= tp) or (not bull and l[j] <= tp)):
            return abs(tp - entry) / risk - cost / risk, j
        if trail is not None:
            best = max(best, c[j]) if bull else min(best, c[j])
            new = best - trail * a[j] if bull else best + trail * a[j]
            stop = max(stop, new) if bull else min(stop, new)
    if end - t - 1 < MAX_HOLD:
        return None
    r = ((c[end - 1] - entry) if bull else (entry - c[end - 1])) / risk
    return r - cost / risk, end - 1


def signals_donchian(eng, ind, t):
    c = eng.c
    out = []
    if c[t] > ind.hh120[t] and c[t - 1] <= ind.hh120[t - 1]:
        out.append(True)
    if c[t] < ind.ll120[t] and c[t - 1] >= ind.ll120[t - 1]:
        out.append(False)
    return out


def signals_squeeze(eng, ind, t):
    c = eng.c
    out = []
    if ind.squeeze_run[t - 1] >= 6:
        if c[t] > ind.bb_up[t]:
            out.append(True)
        elif c[t] < ind.bb_lo[t]:
            out.append(False)
    return out


def signals_pullback(eng, ind, t):
    o, l, h, c = eng.o, eng.l, eng.h, eng.c
    out = []
    up = ind.ema20[t] > ind.ema50[t] and np.all(c[t - 5:t] > ind.ema50[t - 5:t])
    dn = ind.ema20[t] < ind.ema50[t] and np.all(c[t - 5:t] < ind.ema50[t - 5:t])
    if up and l[t] <= ind.ema20[t] < c[t] and c[t] > o[t]:
        out.append(True)
    if dn and h[t] >= ind.ema20[t] > c[t] and c[t] < o[t]:
        out.append(False)
    return out


def run(eng, ind, asset, sig_fn, long_only: bool, exit_mode: str):
    rows, busy = [], -1
    cost = None
    for t in range(130, eng.n - 1):
        if t <= busy or np.isnan(eng.atr[t]):
            continue
        for bull in sig_fn(eng, ind, t):
            if long_only and not bull:
                continue
            if eng.daily_at(t) != ("up" if bull else "down"):
                continue
            a = eng.atr[t]
            entry = eng.c[t]
            if sig_fn is signals_pullback:
                ext = eng.l[t - 4:t + 1].min() if bull else eng.h[t - 4:t + 1].max()
                stop = ext - 0.2 * a if bull else ext + 0.2 * a
                dist = abs(entry - stop)
                if dist < 0.5 * a:
                    stop = entry - 0.5 * a if bull else entry + 0.5 * a
                if dist > 3 * a:
                    continue
            else:
                stop = entry - 2 * a if bull else entry + 2 * a
            risk = abs(entry - stop)
            sign = 1 if bull else -1
            if exit_mode == "tp2":
                tp, trail = entry + sign * 2 * risk, None
            elif exit_mode == "tp3":
                tp, trail = entry + sign * 3 * risk, None
            else:
                tp, trail = None, 3.0
            cost = cost_price(asset, entry)
            res = simulate(eng, t, bull, stop, tp, trail, cost)
            if res is None:
                return rows
            rows.append({"time": eng.df.index[t], "exit": eng.df.index[res[1]], "r": res[0],
                         "asset": asset.name})
            busy = res[1]
            break
    return rows


def max_dd(rows):
    eq = peak = dd = 0.0
    for x in sorted(rows, key=lambda x: x["exit"]):
        eq += x["r"]
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    return dd


def main() -> int:
    os.makedirs("results", exist_ok=True)
    items = []
    for a in WATCHLIST:
        if a.market != "crypto":
            continue
        try:
            eng = Engine(data.resample_4h(data.hourly(a, 728), a), data.daily(a, 1100), a.tz)
            items.append((a, eng, Ind(eng)))
            print("ok", a.name, flush=True)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
    first = min(e.df.index[0] for _, e, _ in items)
    last = max(e.df.index[-1] for _, e, _ in items)
    split = first + (last - first) / 2
    weeks = (last - first).days / 7

    variants = {}
    for sname, fn in (("Donchian 20d", signals_donchian), ("Squeeze", signals_squeeze),
                      ("Pullback EMA20", signals_pullback)):
        for lo in (True, False):
            for ex in ("tp2", "tp3", "trail"):
                exl = {"tp2": "alvo 2R", "tp3": "alvo 3R", "trail": "stop móvel 3 ATR"}[ex]
                variants[f"{sname} — {'só compra' if lo else 'compra e venda'} — {exl}"] = (fn, lo, ex)

    md = ["# Estratégias para cripto (4h, diário a favor)", "",
          f"{len(items)} criptos, {first.tz_convert(TZ_LOCAL):%Y-%m-%d} → {last.tz_convert(TZ_LOCAL):%Y-%m-%d}. "
          "Custos 0,15%. 'Sinais/semana (25 moedas)' = estimativa para as 25 criptos dos dias úteis.", "",
          "> Resultado passado não garante resultado futuro.", "",
          "| Estratégia | Trades | Sinais/sem (25 moedas) | Acerto | Média | 1º ano | 2º ano | PF | Drawdown | Pior moeda / Melhor moeda |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for name, (fn, lo, ex) in variants.items():
        rows = []
        for a, e, ind in items:
            try:
                rows += run(e, ind, a, fn, lo, ex)
            except Exception:  # noqa: BLE001
                traceback.print_exc()
        s = st(rows)
        if s["n"] == 0:
            md.append(f"| {name} | 0 | – | – | – | – | – | – | – | – |")
            continue
        s1 = st([x for x in rows if x["time"] < split])
        s2 = st([x for x in rows if x["time"] >= split])
        per_coin = pd.Series([x["r"] for x in rows], index=[x["asset"] for x in rows]).groupby(level=0).sum()
        md.append(f"| {name} | {s['n']} | {s['n'] / weeks * 25 / len(items):.1f} | {s['win']:.0f}% | "
                  f"{s['avg']:+.2f}R | {s1.get('avg', 0):+.2f}R | {s2.get('avg', 0):+.2f}R | "
                  f"{s['pf']:.2f} | {max_dd(rows):.0f}R | {per_coin.idxmin()} {per_coin.min():+.0f}R / "
                  f"{per_coin.idxmax()} {per_coin.max():+.0f}R |")
        print("done", name, flush=True)
    with open("results/crypto_research.md", "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
