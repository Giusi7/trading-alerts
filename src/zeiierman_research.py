"""Backtest independente do Consolidation Range with Signals (Zeiierman) no 4h.

Também testa:
  • Rompimentos FALSOS da consolidação como oportunidade (fade / liquidity sweep)
  • Se a Varrida de liquidez atual funciona melhor dentro ou fora de consolidação

Treino = 1º ano, Prova = 2º ano, custos descontados, 1 trade por vez por ativo,
stop e alvo no mesmo candle = perda. Resultado passado não garante o futuro.
"""

from __future__ import annotations

import os
import sys
import traceback

import numpy as np

import data
from config import TZ_LOCAL, WATCHLIST
from models import sweep_idea
from research import BUF, Trade, clamp_stop, cost_price, simulate, st, target
from strategy import Engine
from zeiierman import Zeiierman

MARKETS = {"forex": "Forex", "crypto": "Cripto", "us_stock": "Ações EUA", "eu_stock": "Ações Europa"}


def _rec(asset, eng, t, d, entry, stop, tp, extra=None):
    tr = Trade(asset.name, asset.market, t, eng.df.index[t], d, entry, stop, tp)
    res = simulate(eng, tr, cost_price(asset, entry))
    if res is None:
        return None
    r, j = res
    row = {"market": asset.market, "time": tr.time, "exit": eng.df.index[j], "r": r, "j": j,
           "rr": abs(tp - entry) / abs(entry - stop)}
    if extra:
        row.update(extra)
    return row


def z_breakout(asset, eng, z, which: str, trend: bool = False):
    rows, busy = [], -1
    for s in z.signals:
        if s.t <= busy or s.t >= eng.n - 1:
            continue
        bull = s.direction == "BUY"
        if trend and eng.daily_at(s.t) != ("up" if bull else "down"):
            continue
        if which == "split":
            parts = [_rec(asset, eng, s.t, s.direction, s.entry, s.sl, tp) for tp in (s.tp1, s.tp2, s.tp3)]
            if any(p is None for p in parts):
                break
            row = dict(parts[0])
            row["r"] = float(np.mean([p["r"] for p in parts]))
            row["rr"] = float(np.mean([p["rr"] for p in parts]))
            row["j"] = max(p["j"] for p in parts)
            row["exit"] = eng.df.index[row["j"]]
        else:
            row = _rec(asset, eng, s.t, s.direction, s.entry, s.sl, getattr(s, which))
            if row is None:
                break
        rows.append(row)
        busy = row["j"]
    return rows


def z_failed(asset, eng, z, window: int = 3):
    """Rompimento do Zeiierman que FALHA: em até 3 candles fecha além do SL do sinal
    -> entra no sentido contrário (o rompimento foi uma caçada de liquidez)."""
    rows, busy = [], -1
    for s in z.signals:
        bull = s.direction == "BUY"
        for u in range(s.t + 1, min(eng.n - 1, s.t + 1 + window)):
            if (bull and eng.c[u] < s.sl) or (not bull and eng.c[u] > s.sl):
                if u <= busy:
                    break
                a = eng.atr[u]
                d = "SELL" if bull else "BUY"
                ext = eng.h[s.t:u + 1].max() if bull else eng.l[s.t:u + 1].min()
                entry = eng.c[u]
                stop = clamp_stop(entry, ext + BUF * a if bull else ext - BUF * a, a, d == "BUY")
                if stop is None:
                    break
                tp = target(eng, u, entry, stop, d == "BUY", "zone")
                if tp is None:
                    break
                row = _rec(asset, eng, u, d, entry, stop, tp)
                if row:
                    rows.append(row)
                    busy = row["j"]
                break
    return rows


def z_band_sweep(asset, eng, z, trend: bool = False):
    """Pavio passa da banda da consolidação e o candle fecha de volta dentro -> fade,
    alvo na banda oposta (mínimo 1:2)."""
    rows, busy = [], -1
    for t in range(70, eng.n - 1):
        if t <= busy or not z.visible[t] or np.isnan(z.prev_hi[t]) or np.isnan(eng.atr[t]):
            continue
        hi, lo, a = z.prev_hi[t], z.prev_lo[t], eng.atr[t]
        if eng.h[t] > hi and eng.c[t] < hi:
            d, entry, ext, tp = "SELL", eng.c[t], eng.h[t], lo
        elif eng.l[t] < lo and eng.c[t] > lo:
            d, entry, ext, tp = "BUY", eng.c[t], eng.l[t], hi
        else:
            continue
        bull = d == "BUY"
        if trend and eng.daily_at(t) != ("up" if bull else "down"):
            continue
        stop = clamp_stop(entry, ext - BUF * a if bull else ext + BUF * a, a, bull)
        if stop is None or abs(tp - entry) / abs(entry - stop) < 2.0:
            continue
        row = _rec(asset, eng, t, d, entry, stop, tp)
        if row is None:
            break
        rows.append(row)
        busy = row["j"]
    return rows


def sweep_split(asset, eng, z):
    """Varrida de liquidez ATUAL (sem mudanças), marcando se ocorreu em consolidação."""
    rows, busy = [], -1
    for t in range(70, eng.n - 1):
        if t <= busy:
            continue
        idea = sweep_idea(eng, t)
        if not idea:
            continue
        row = _rec(asset, eng, t, idea.direction, idea.entry, idea.stop, idea.tp1,
                   {"in_range": bool(z.visible[t])})
        if row is None:
            break
        rows.append(row)
        busy = row["j"]
    return rows


def max_dd(rows):
    eq = peak = dd = 0.0
    for x in sorted(rows, key=lambda x: x["exit"]):
        eq += x["r"]
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    return dd


def line(name, rows, split):
    tr = [x for x in rows if x["time"] < split]
    te = [x for x in rows if x["time"] >= split]
    s, s1, s2 = st(rows), st(tr), st(te)
    if s["n"] == 0:
        return f"| {name} | 0 | – | – | – | – | – | – | – |"
    pf = "∞" if s["pf"] == float("inf") else f"{s['pf']:.2f}"
    rr = np.mean([x["rr"] for x in rows])
    return (f"| {name} | {s['n']} | {s['win']:.0f}% | 1:{rr:.2f} | {s['avg']:+.2f}R | "
            f"{s1.get('avg', 0):+.2f}R | {s2.get('avg', 0):+.2f}R | {pf} | {max_dd(rows):.1f}R |")


def main() -> int:
    os.makedirs("results", exist_ok=True)
    items = []
    for a in WATCHLIST:
        try:
            df = data.resample_4h(data.hourly(a, 728), a)
            eng = Engine(df, data.daily(a, 1100), a.tz)
            items.append((a, eng, Zeiierman(df)))
            print("ok", a.name, len(items[-1][2].signals), "sinais", flush=True)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
    first = min(e.df.index[0] for _, e, _ in items)
    last = max(e.df.index[-1] for _, e, _ in items)
    split = first + (last - first) / 2

    variants = {
        "Z1 Zeiierman original, saída no TP1": lambda a, e, z: z_breakout(a, e, z, "tp1"),
        "Z2 Zeiierman original, saída no TP2": lambda a, e, z: z_breakout(a, e, z, "tp2"),
        "Z3 Zeiierman original, saída no TP3": lambda a, e, z: z_breakout(a, e, z, "tp3"),
        "Z4 Zeiierman, 1/3 em cada TP": lambda a, e, z: z_breakout(a, e, z, "split"),
        "Z5 Zeiierman TP2 + diário a favor": lambda a, e, z: z_breakout(a, e, z, "tp2", trend=True),
        "F1 Rompimento FALSO do Zeiierman (fade)": z_failed,
        "F2 Varrida da banda da consolidação": lambda a, e, z: z_band_sweep(a, e, z),
        "F3 Varrida da banda + diário a favor": lambda a, e, z: z_band_sweep(a, e, z, trend=True),
    }
    head = ["| Versão | Trades | Acerto | R:R médio | Média | 1º ano | 2º ano | PF | Drawdown máx |",
            "|---|---|---|---|---|---|---|---|---|"]
    md = ["# Backtest — Consolidation Range with Signals (Zeiierman), 4h", "",
          f"{first.tz_convert(TZ_LOCAL):%Y-%m-%d} → {last.tz_convert(TZ_LOCAL):%Y-%m-%d}, "
          f"{len(items)} ativos, configurações do usuário (ADX, período 10, mult 1,8, "
          "SL 0,4 / TP 0,5–1–2, cooldown 20). Custos descontados.", "",
          "> Resultado passado não garante resultado futuro.", "", "## Todos os mercados", ""] + head
    per_market = {m: [f"### {lbl}", ""] + head for m, lbl in MARKETS.items()}
    all_rows = {}
    for name, fn in variants.items():
        rows = []
        for a, e, z in items:
            try:
                rows += fn(a, e, z)
            except Exception:  # noqa: BLE001
                traceback.print_exc()
        all_rows[name] = rows
        md.append(line(name, rows, split))
        for m in MARKETS:
            per_market[m].append(line(name, [x for x in rows if x["market"] == m], split))
        print("done", name, flush=True)

    # Varrida de liquidez atual: dentro x fora de consolidação
    sw = []
    for a, e, z in items:
        sw += sweep_split(a, e, z)
    md += ["", "## Varrida de liquidez ATUAL: dentro x fora de consolidação (Zeiierman)", ""] + head
    md.append(line("Varrida — todas", sw, split))
    md.append(line("Varrida — DENTRO de consolidação", [x for x in sw if x["in_range"]], split))
    md.append(line("Varrida — FORA de consolidação", [x for x in sw if not x["in_range"]], split))
    for m, lbl in MARKETS.items():
        md.append(line(f"{lbl} — dentro", [x for x in sw if x["in_range"] and x["market"] == m], split))
        md.append(line(f"{lbl} — fora", [x for x in sw if not x["in_range"] and x["market"] == m], split))

    md += ["", "## Por mercado", ""]
    for m in MARKETS:
        md += per_market[m] + [""]
    with open("results/zeiierman.md", "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
