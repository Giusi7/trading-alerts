"""Pesquisa de variações da estratégia, com validação fora da amostra.

  • TREINO = 1º ano dos dados  -> onde as variações são comparadas
  • PROVA  = 2º ano dos dados  -> conferência em dados "nunca vistos"
  • Custos reais descontados em cada trade (spread / taxas)
  • Um trade por vez por ativo; stop e alvo no mesmo candle = perda

Resultado passado NÃO garante resultado futuro.
"""

from __future__ import annotations

import os
import sys
import traceback
from collections import defaultdict
from dataclasses import dataclass

import numpy as np
import pandas as pd

import data
from config import MIN_RR, TZ_LOCAL, WATCHLIST, Asset
from strategy import Engine

MAX_HOLD = 90
BUF, MIN_STOP, MAX_STOP = 0.2, 0.5, 3.0


# ---------------------------------------------------------------- custos
def cost_price(asset: Asset, price: float) -> float:
    """Custo de ida e volta, em unidades de preço."""
    if asset.market == "forex":
        pip = 0.01 if asset.currency == "JPY" else 0.0001
        pips = 1.5 if asset.name == "EUR/CHF" else 1.2
        return pips * pip
    pct = {"crypto": 0.0015, "us_stock": 0.0004, "eu_stock": 0.0008}[asset.market]
    return price * pct


# ---------------------------------------------------------------- trade
@dataclass
class Trade:
    asset: str
    market: str
    idx: int  # candle da entrada
    time: pd.Timestamp
    direction: str
    entry: float
    stop: float
    tp: float
    fill_same_bar: bool = False  # entrada a limite (FVG) no próprio candle


def simulate(eng: Engine, tr: Trade, cost: float) -> tuple[float, int] | None:
    h, l, c = eng.h, eng.l, eng.c
    bull = tr.direction == "BUY"
    risk = abs(tr.entry - tr.stop)
    rr = abs(tr.tp - tr.entry) / risk
    start = tr.idx if tr.fill_same_bar else tr.idx + 1
    end = min(eng.n, tr.idx + 1 + MAX_HOLD)
    for j in range(start, end):
        hit_stop = l[j] <= tr.stop if bull else h[j] >= tr.stop
        hit_tp = h[j] >= tr.tp if bull else l[j] <= tr.tp
        if tr.fill_same_bar and j == tr.idx:
            hit_tp = False  # no candle da entrada a limite, só o stop conta
        if hit_stop:
            return -1.0 - cost / risk, j
        if hit_tp:
            return rr - cost / risk, j
    if end - tr.idx - 1 < MAX_HOLD:
        return None  # ainda aberto
    last = end - 1
    r = ((c[last] - tr.entry) if bull else (tr.entry - c[last])) / risk
    return r - cost / risk, last


# ---------------------------------------------------------------- utilidades
def clamp_stop(entry: float, stop: float, a: float, bull: bool) -> float | None:
    risk = entry - stop if bull else stop - entry
    if risk < MIN_STOP * a:
        risk = MIN_STOP * a
    if risk > MAX_STOP * a:
        return None
    return entry - risk if bull else entry + risk


def target(eng: Engine, t: int, entry: float, stop: float, bull: bool, mode: str,
           rr_fixed: float = 2.0, min_rr: float = MIN_RR) -> float | None:
    risk = abs(entry - stop)
    sign = 1 if bull else -1
    if mode == "fixed":
        return entry + sign * rr_fixed * risk
    a = eng.atr[t]
    p = eng.p
    zs = eng.zones(t, eng.tph, eng.tpl, p.target_pivot_k, p.target_lookback)
    if bull:
        tg = sorted(z.bottom for z in zs if z.bottom > entry + 0.25 * a)
    else:
        tg = sorted((z.top for z in zs if z.top < entry - 0.25 * a), reverse=True)
    tp = tg[0] if tg else entry + sign * min_rr * risk
    if abs(tp - entry) / risk < min_rr:
        return None
    return tp


def trend_ok(eng: Engine, t: int, bull: bool, mode: str) -> bool:
    d = eng.daily_at(t)
    if mode == "any":
        return True
    if mode == "with":
        return d == ("up" if bull else "down")
    if mode == "not_against":
        return d != ("down" if bull else "up")
    raise ValueError(mode)


# ---------------------------------------------------------------- variações
def v_breakout(eng: Engine, asset: Asset, retest_all: bool):
    """Versão 1: rompimento com fechamento (+ reteste para setups médios)."""
    pending = []
    t = 1
    while t < eng.n:
        new = []
        for s in pending:
            st = eng.retest(s, t)
            if st == "confirmed":
                sig, _ = eng.levels(s, t, "MÉDIA", retest=True)
                if sig:
                    yield Trade(asset.name, asset.market, t, eng.df.index[t], sig.direction,
                                sig.entry, sig.stop, sig.tp1)
            elif st == "wait":
                new.append(s)
        pending = new
        s = eng.detect(t)
        if s and s.confidence:
            if s.confidence == "MÉDIA" or (retest_all and s.score >= 2):
                pending.append(s)
            else:
                sig, _ = eng.levels(s, t, s.confidence)
                if sig:
                    yield Trade(asset.name, asset.market, t, eng.df.index[t], sig.direction,
                                sig.entry, sig.stop, sig.tp1)
        elif s and retest_all and s.score >= 2:
            pending.append(s)
        t += 1


def _swept(eng: Engine, t: int, min_touches: int):
    """Zona varrida no candle t: pavio passa da zona e o candle FECHA de volta.

    Retorna (direção do trade, zona) — varrida de topo = VENDA, de fundo = COMPRA.
    """
    p = eng.p
    o, h, l, c = eng.o, eng.h, eng.l, eng.c
    zs = [z for z in eng.zones(t, eng.ph, eng.pl, p.pivot_k, p.zone_lookback)
          if z.touches >= min_touches and t - z.last_idx >= 5]
    best = None
    for z in zs:
        seg = c[z.last_idx + 1 : t]
        # topo varrido: pavio acima, fechamento de volta abaixo do topo da zona
        if h[t] > z.top and c[t] < z.top and (len(seg) == 0 or np.all(seg <= z.top)):
            if best is None or z.top > best[1].top:
                best = ("SELL", z)
        if l[t] < z.bottom and c[t] > z.bottom and (len(seg) == 0 or np.all(seg >= z.bottom)):
            if best is None or best[0] == "BUY" and z.bottom < best[1].bottom:
                best = ("BUY", z)
    return best


def v_sweep(eng: Engine, asset: Asset, min_touches: int, trend: str, tmode: str,
            min_wick: float):
    """Varrida de liquidez com entrada no fechamento do candle da varrida."""
    o, h, l, c = eng.o, eng.h, eng.l, eng.c
    for t in range(60, eng.n):
        a = eng.atr[t]
        if np.isnan(a):
            continue
        sw = _swept(eng, t, min_touches)
        if not sw:
            continue
        d, z = sw
        bull = d == "BUY"
        rng = max(h[t] - l[t], 1e-12)
        wick = (min(o[t], c[t]) - l[t]) / rng if bull else (h[t] - max(o[t], c[t])) / rng
        if wick < min_wick or not trend_ok(eng, t, bull, trend):
            continue
        entry = c[t]
        stop = clamp_stop(entry, (l[t] - BUF * a) if bull else (h[t] + BUF * a), a, bull)
        if stop is None:
            continue
        tp = target(eng, t, entry, stop, bull, tmode)
        if tp is None:
            continue
        yield Trade(asset.name, asset.market, t, eng.df.index[t], d, entry, stop, tp)


def v_sweep_mss(eng: Engine, asset: Asset, min_touches: int, trend: str, tmode: str,
                window: int = 6):
    """Varrida + quebra de estrutura: depois da varrida, um candle forte FECHA
    além do extremo oposto do candle da varrida (mudança de direção confirmada)."""
    o, h, l, c = eng.o, eng.h, eng.l, eng.c
    pending: list[tuple[int, str]] = []
    for t in range(60, eng.n):
        a = eng.atr[t]
        if np.isnan(a):
            continue
        keep = []
        fired = None
        for (ts, d) in pending:
            if t - ts > window:
                continue
            bull = d == "BUY"
            ext = l[ts : t].min() if bull else h[ts : t].max()  # extremo da varrida
            # invalida se o preço passar do extremo da varrida
            if (bull and l[t] < ext) or (not bull and h[t] > ext):
                continue
            trigger = h[ts] if bull else l[ts]
            body = (c[t] - o[t]) if bull else (o[t] - c[t])
            if ((bull and c[t] > trigger) or (not bull and c[t] < trigger)) and body >= 0.5 * a:
                fired = (ts, d, ext)
                continue
            keep.append((ts, d))
        pending = keep
        if fired:
            ts, d, ext = fired
            bull = d == "BUY"
            if trend_ok(eng, t, bull, trend):
                entry = c[t]
                stop = clamp_stop(entry, (ext - BUF * a) if bull else (ext + BUF * a), a, bull)
                if stop is not None:
                    tp = target(eng, t, entry, stop, bull, tmode)
                    if tp is not None:
                        yield Trade(asset.name, asset.market, t, eng.df.index[t], d, entry, stop, tp)
            pending = []
        sw = _swept(eng, t, min_touches)
        if sw:
            pending.append((t, sw[0]))


def v_fvg_pullback(eng: Engine, asset: Asset, trend: str, tmode: str, window: int = 10):
    """Continuação: na tendência do diário, candle de deslocamento forte deixa um
    FVG; entrada a limite no meio do FVG quando o preço volta (stop além do FVG)."""
    o, h, l, c = eng.o, eng.h, eng.l, eng.c
    pending: list[dict] = []
    for t in range(60, eng.n):
        a = eng.atr[t]
        if np.isnan(a):
            continue
        keep, fired = [], None
        for f in pending:
            if t - f["t"] > window:
                continue
            bull = f["d"] == "BUY"
            if (bull and c[t] < f["lo"]) or (not bull and c[t] > f["hi"]):
                continue  # FVG invalidado
            mid = (f["lo"] + f["hi"]) / 2
            if (bull and l[t] <= mid) or (not bull and h[t] >= mid):
                fired = (f, mid)
                break
            keep.append(f)
        pending = keep if not fired else []
        if fired:
            f, mid = fired
            bull = f["d"] == "BUY"
            stop = clamp_stop(mid, (f["leg"] - BUF * a) if bull else (f["leg"] + BUF * a), a, bull)
            if stop is not None:
                tp = target(eng, t, mid, stop, bull, tmode)
                if tp is not None:
                    yield Trade(asset.name, asset.market, t, eng.df.index[t], f["d"], mid, stop, tp,
                                fill_same_bar=True)
            continue
        # novo FVG com deslocamento (candle do meio forte)
        m = t - 1
        if m < 2:
            continue
        body = c[m] - o[m]
        if l[t] > h[t - 2] and body >= 1.0 * a and trend_ok(eng, t, True, trend):
            pending.append({"t": t, "d": "BUY", "lo": h[t - 2], "hi": l[t],
                            "leg": min(l[t - 2], l[m])})
        elif h[t] < l[t - 2] and -body >= 1.0 * a and trend_ok(eng, t, False, trend):
            pending.append({"t": t, "d": "SELL", "lo": h[t], "hi": l[t - 2],
                            "leg": max(h[t - 2], h[m])})


VARIANTS = {
    "A1 Rompimento (versão 1)": lambda e, a: v_breakout(e, a, retest_all=False),
    "A2 Rompimento, só no reteste": lambda e, a: v_breakout(e, a, retest_all=True),
    "B1 Varrida, qualquer zona, alvo na zona": lambda e, a: v_sweep(e, a, 1, "any", "zone", 0.0),
    "B2 Varrida, zona de liquidez (2+ toques)": lambda e, a: v_sweep(e, a, 2, "any", "zone", 0.0),
    "B3 Varrida, a favor do diário": lambda e, a: v_sweep(e, a, 1, "with", "zone", 0.0),
    "B4 Varrida, pavio ≥ 50% do candle": lambda e, a: v_sweep(e, a, 1, "any", "zone", 0.5),
    "B5 Varrida, alvo fixo 2R": lambda e, a: v_sweep(e, a, 1, "any", "fixed", 0.0),
    "C1 Varrida + quebra de estrutura": lambda e, a: v_sweep_mss(e, a, 1, "any", "zone"),
    "C2 Varrida + quebra, a favor do diário": lambda e, a: v_sweep_mss(e, a, 1, "with", "zone"),
    "C3 Varrida + quebra, diário não contra": lambda e, a: v_sweep_mss(e, a, 1, "not_against", "zone"),
    "D1 FVG na tendência, alvo na zona": lambda e, a: v_fvg_pullback(e, a, "with", "zone"),
    "D2 FVG na tendência, alvo fixo 2R": lambda e, a: v_fvg_pullback(e, a, "with", "fixed"),
}


def run_variant(gen, eng: Engine, asset: Asset) -> list[dict]:
    rows = []
    busy = -1
    for tr in gen(eng, asset):
        if tr.idx <= busy:
            continue
        res = simulate(eng, tr, cost_price(asset, tr.entry))
        if res is None:
            busy = eng.n
            continue
        r, j = res
        busy = j
        rows.append({"asset": tr.asset, "market": tr.market, "time": tr.time,
                     "dir": tr.direction, "r": r})
    return rows


def st(rows: list[dict]) -> dict:
    n = len(rows)
    if n == 0:
        return {"n": 0}
    rs = np.array([x["r"] for x in rows])
    gw, gl = rs[rs > 0].sum(), -rs[rs < 0].sum()
    streak = worst = 0
    for x in sorted(rows, key=lambda x: x["time"]):
        streak = streak + 1 if x["r"] < 0 else 0
        worst = max(worst, streak)
    return {"n": n, "win": (rs > 0).mean() * 100, "avg": rs.mean(), "tot": rs.sum(),
            "pf": gw / gl if gl else float("inf"), "worst": worst}


def cell(s: dict) -> str:
    if s["n"] == 0:
        return "0 | – | – | –"
    pf = "∞" if s["pf"] == float("inf") else f"{s['pf']:.2f}"
    return f"{s['n']} | {s['win']:.0f}% | {s['avg']:+.2f}R | {pf}"


def main() -> int:
    os.makedirs("results", exist_ok=True)
    engines: dict[str, tuple[Asset, Engine]] = {}
    errors = {}
    for a in WATCHLIST:
        try:
            h1 = data.hourly(a, days=728)
            d1 = data.daily(a, days=1100)
            engines[a.name] = (a, Engine(data.resample_4h(h1, a), d1, a.tz))
            print("ok", a.name, flush=True)
        except Exception as e:  # noqa: BLE001
            errors[a.name] = f"{type(e).__name__}: {e}"
            traceback.print_exc()

    t_first = min(e.df.index[0] for _, e in engines.values())
    t_last = max(e.df.index[-1] for _, e in engines.values())
    split = t_first + (t_last - t_first) / 2

    lines = [
        "# Pesquisa de variações — 4h", "",
        f"Treino: {t_first.tz_convert(TZ_LOCAL):%Y-%m-%d} → {split.tz_convert(TZ_LOCAL):%Y-%m-%d} | "
        f"Prova: {split.tz_convert(TZ_LOCAL):%Y-%m-%d} → {t_last.tz_convert(TZ_LOCAL):%Y-%m-%d}", "",
        "Custos descontados: forex 1,2–1,5 pip, cripto 0,15%, ações EUA 0,04%, Europa 0,08% (ida e volta).",
        "", "> Resultado passado não garante resultado futuro.", "",
        "## Comparação (Trades | Acerto | Média por trade | Profit factor)", "",
        "| Variação | TREINO | | | | PROVA | | | | Pior seq. (prova) |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    per_market_lines = ["", "## Média por trade na PROVA, por mercado", "",
                        "| Variação | Forex | Cripto | Ações EUA | Ações Europa |", "|---|---|---|---|---|"]
    per_asset: dict[str, dict] = {}
    for name, gen in VARIANTS.items():
        rows = []
        for a, eng in engines.values():
            try:
                rows += run_variant(gen, eng, a)
            except Exception:  # noqa: BLE001
                traceback.print_exc()
        tr = [x for x in rows if x["time"] < split]
        te = [x for x in rows if x["time"] >= split]
        s_tr, s_te = st(tr), st(te)
        worst = s_te.get("worst", "–")
        lines.append(f"| {name} | {cell(s_tr)} | {cell(s_te)} | {worst} |")
        mk = []
        for m in ("forex", "crypto", "us_stock", "eu_stock"):
            s = st([x for x in te if x["market"] == m])
            mk.append("–" if s["n"] == 0 else f"{s['avg']:+.2f}R ({s['n']})")
        per_market_lines.append(f"| {name} | " + " | ".join(mk) + " |")
        by = defaultdict(list)
        for x in rows:
            by[x["asset"]].append(x)
        per_asset[name] = {k: st(v) for k, v in by.items()}
        print("done", name, s_tr, s_te, flush=True)

    lines += per_market_lines
    if errors:
        lines += ["", "## Erros de dados", ""] + [f"- {k}: {v}" for k, v in errors.items()]
    with open("results/research.md", "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
