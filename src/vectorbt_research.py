"""Pesquisa com vectorbt: reprodução, pares extras de forex, robustez e "MUITO ALTA".

SÓ PESQUISA — nada daqui é usado pelo scanner de produção.

Como rodar (precisa do vectorbt, que NÃO está no requirements.txt de produção):

    python -m venv .venv && .venv/bin/pip install vectorbt requests pandas numpy
    .venv/bin/python src/vectorbt_research.py            # baixa os dados do Yahoo
    .venv/bin/python src/vectorbt_research.py --cache /tmp/vbt_cache   # reaproveita o download

Gera results/research_vectorbt.md e results/research_vectorbt.json.

Divisão de trabalho:
  • Os SINAIS (varrida, stop, alvo) vêm do próprio projeto: _swept / trend_ok / clamp_stop /
    target (mesma lógica de models.sweep_idea; conferida candle a candle na etapa 1).
  • O vectorbt faz o que ele faz bem: executar as ordens (stop, alvo, saída por prazo,
    1 posição por vez) de uma vez só, para varrer muitas variações.
  • Custos: descontados DEPOIS, em R (custo / risco), igual ao backtest do projeto.

Resultado passado NÃO garante resultado futuro.
"""

from __future__ import annotations

import argparse
import itertools
import json
import os
import pickle
import sys
import time
import traceback
from contextlib import contextmanager
from dataclasses import dataclass, replace

import numpy as np
import pandas as pd

import data
import research
from config import Asset, _fx
from models import PD_LOOKBACK, dealing_range, is_displacement, sweep_idea
from research import Trade, _swept, clamp_stop, cost_price, simulate, st, target, trend_ok
from strategy import Engine

# ------------------------------------------------------------------ universo
CURRENT = ["EURUSD", "GBPUSD", "USDJPY", "USDCHF", "AUDUSD", "USDCAD", "EURCHF"]
EXTRAS = ["EURGBP", "EURJPY", "GBPJPY", "AUDJPY", "CADJPY", "CHFJPY", "NZDUSD", "EURAUD",
          "GBPAUD", "GBPCHF", "AUDNZD", "NZDJPY", "EURCAD", "AUDCAD", "GBPCAD"]

# Custo de ida e volta (spread + deslizamento), em pips. Os pares atuais usam o custo da
# produção (cost_price: 1,2 pip; EUR/CHF 1,5). Para os extras: valores CONSERVADORES,
# acima do que uma corretora de varejo costuma cobrar em horário normal.
EXTRA_PIPS = {
    "EURGBP": 1.5, "EURJPY": 1.8, "GBPJPY": 2.5, "AUDJPY": 2.2, "CADJPY": 2.5, "CHFJPY": 3.0,
    "NZDUSD": 1.8, "EURAUD": 2.5, "GBPAUD": 3.0, "GBPCHF": 3.0, "AUDNZD": 3.0, "NZDJPY": 3.0,
    "EURCAD": 2.5, "AUDCAD": 2.5, "GBPCAD": 3.5,
}


def cost_of(pair: str, a: Asset, mult: float = 1.0) -> float:
    if pair in CURRENT:
        return cost_price(a, 0.0) * mult
    pip = 0.01 if a.currency == "JPY" else 0.0001
    return EXTRA_PIPS[pair] * pip * mult


# ------------------------------------------------------------------ configuração
@dataclass(frozen=True)
class Cfg:
    buf: float = 0.2  # buffer do stop além do pavio, em ATR (produção: 0.2)
    min_stop: float = 0.5  # stop mínimo em ATR (produção: 0.5)
    max_stop: float = 3.0  # stop máximo em ATR; acima disso o sinal é descartado (produção: 3.0)
    tp_mode: str = "zone"  # zone = próxima zona; fixed = R fixo
    min_rr: float = 2.0  # R:R mínimo (modo zone)
    rr_fixed: float = 2.0  # alvo em R (modo fixed)
    max_hold: int = 90  # candles de 4h até a saída forçada (produção: 90)
    filt: tuple[str, ...] = ()  # filtros extras (etapa 4)


BASE = Cfg()


@contextmanager
def patched(cfg: Cfg):
    """clamp_stop lê MIN_STOP/MAX_STOP do módulo research; trocamos só durante a chamada."""
    old = (research.MIN_STOP, research.MAX_STOP)
    research.MIN_STOP, research.MAX_STOP = cfg.min_stop, cfg.max_stop
    try:
        yield
    finally:
        research.MIN_STOP, research.MAX_STOP = old


# ------------------------------------------------------------------ dados
def load_raw(pair: str, cache: str | None):
    f = os.path.join(cache, f"{pair}.pkl") if cache else None
    if f and os.path.exists(f):
        with open(f, "rb") as fh:
            return pickle.load(fh)
    a = _fx(pair)
    h, d = data.hourly(a, 728), data.daily(a, 1100)
    if f:
        os.makedirs(cache, exist_ok=True)
        with open(f, "wb") as fh:
            pickle.dump((h, d), fh)
    time.sleep(1)
    return h, d


def build(pair: str, cache: str | None, cutoff: pd.Timestamp | None = None):
    a = _fx(pair)
    h, d = load_raw(pair, cache)
    now = None
    if cutoff is not None:
        h, d = h[h.index < cutoff], d[d.index < cutoff]
        now = cutoff.to_pydatetime()
    return a, Engine(data.resample_4h(h, a, now), d, a.tz), h


def quality(pair: str, h1: pd.DataFrame, eng: Engine) -> dict:
    """Checagens simples da qualidade dos dados de 1h/4h do Yahoo."""
    idx = eng.df.index
    gaps = pd.Series(idx[1:] - idx[:-1], index=idx[1:])
    # buracos > 12h que não são fim de semana (sex→dom)
    wk = gaps[(gaps > pd.Timedelta(hours=12)) & (gaps < pd.Timedelta(hours=60))]
    big = gaps[gaps >= pd.Timedelta(hours=60)]
    flat = float(((eng.df["high"] - eng.df["low"]) <= 1e-12).mean() * 100)
    rng = (eng.h - eng.l) / np.where(eng.atr > 0, eng.atr, np.nan)
    outl = int(np.nansum(rng > 8))
    return {"pair": pair, "bars_1h": len(h1), "bars_4h": eng.n,
            "first": str(idx[0].date()), "last": str(idx[-1].date()),
            "gaps_12_60h": int(len(wk)), "gaps_60h+": int(len(big)),
            "flat_pct": round(flat, 2), "range_gt8atr": outl,
            "dup_1h": int(h1.index.duplicated().sum())}


# ------------------------------------------------------------------ sinais (lógica da Varrida)
def candidates(eng: Engine, cfg: Cfg) -> list[dict]:
    """Todos os candles com sinal de Varrida (sem olhar posição aberta).

    Com os parâmetros padrão isto é IDÊNTICO a models.sweep_idea (conferido na etapa 1).
    """
    out = []
    a_arr, o, h, l, c = eng.atr, eng.o, eng.h, eng.l, eng.c
    ends = eng.df["end"].dt.tz_convert("America/New_York").dt.hour.to_numpy()
    with patched(cfg):
        for t in range(PD_LOOKBACK + 5, eng.n):
            a = a_arr[t]
            if np.isnan(a):
                continue
            sw = _swept(eng, t, 1)
            if not sw:
                continue
            d, z = sw
            bull = d == "BUY"
            if not trend_ok(eng, t, bull, "with"):
                continue
            entry = c[t]
            extreme = l[t] if bull else h[t]
            stop = clamp_stop(entry, (extreme - cfg.buf * a) if bull else (extreme + cfg.buf * a),
                              a, bull)
            if stop is None:
                continue
            tp = target(eng, t, entry, stop, bull, cfg.tp_mode, rr_fixed=cfg.rr_fixed,
                        min_rr=cfg.min_rr)
            if tp is None:
                continue
            risk = abs(entry - stop)
            lo, mid, hi = dealing_range(eng, t)
            out.append({
                "t": t, "dir": d, "entry": entry, "stop": stop, "tp": tp, "risk": risk,
                # características (todas conhecidas no fechamento do candle de entrada)
                "touches": z.touches,
                "disp": bool(is_displacement(eng, t, bull, 0.8)),
                "pd_ok": bool((bull and entry < mid) or (not bull and entry > mid)),
                "sess": int(ends[t]) in (5, 9, 13),
                "rr": abs(tp - entry) / risk,
            })
    return out


# Filtros PRÉ-REGISTRADOS da etapa 4 (definidos antes de olhar qualquer resultado)
FILTERS = {
    "T2": lambda c: c["touches"] >= 2,  # zona varrida com 2+ toques (topos/fundos iguais)
    "DISP": lambda c: c["disp"],  # candle de varrida forte: corpo >= 0,8 ATR, fecha na ponta
    "PD": lambda c: c["pd_ok"],  # Premium/Discount a favor (60 candles)
    "SESS": lambda c: c["sess"],  # candle que fecha 05h/09h/13h de Nova York (Londres+NY)
    "RR3": lambda c: c["rr"] >= 3.0,  # alvo >= 3R
}
# "sem notícia de alto impacto" NÃO é testável: o feed gratuito só traz a semana atual,
# não há histórico de 2 anos. Fica declarado como limitação.
COMBOS = [("T2",), ("DISP",), ("PD",), ("SESS",), ("RR3",),
          ("T2", "PD"), ("DISP", "PD"), ("PD", "SESS"), ("T2", "DISP"), ("T2", "DISP", "PD")]


def apply_filters(cands: list[dict], names: tuple[str, ...]) -> list[dict]:
    return [c for c in cands if all(FILTERS[n](c) for n in names)]


# ------------------------------------------------------------------ execução
def vbt_exec(eng: Engine, cands: list[dict], max_hold: int) -> list[dict]:
    """Executa os candidatos no vectorbt: 1 posição por vez, stop/alvo por candle (máx/mín),
    saída forçada no fechamento do candle entrada+max_hold. Devolve trades (R bruto)."""
    import vectorbt as vbt

    if not cands:
        return []
    n, idx = eng.n, eng.df.index
    le, se = np.zeros(n, bool), np.zeros(n, bool)
    sl, tp = np.full(n, np.nan), np.full(n, np.nan)
    by_t = {}
    for c in cands:
        (le if c["dir"] == "BUY" else se)[c["t"]] = True
        sl[c["t"]] = c["risk"] / c["entry"]
        tp[c["t"]] = abs(c["tp"] - c["entry"]) / c["entry"]
        by_t[c["t"]] = c
    S = lambda x: pd.Series(x, idx)  # noqa: E731
    marks: set[tuple[int, int]] = set()  # (candle da saída por prazo, 0=compra 1=venda)
    for _ in range(30):
        lx, sx = np.zeros(n, bool), np.zeros(n, bool)
        for m, d in marks:
            (lx if d == 0 else sx)[m] = True
        pf = vbt.Portfolio.from_signals(
            close=S(eng.c), open=S(eng.o), high=S(eng.h), low=S(eng.l),
            entries=S(le), exits=S(lx), short_entries=S(se), short_exits=S(sx),
            sl_stop=S(sl), tp_stop=S(tp), upon_opposite_entry="ignore", accumulate=False,
            init_cash=1e9, size=1.0, freq="4h")
        v = pf.trades.values
        new = {(int(r["entry_idx"]) + max_hold, int(r["direction"])) for r in v
               if int(r["exit_idx"]) - int(r["entry_idx"]) > max_hold
               and int(r["entry_idx"]) + max_hold < n}
        if new <= marks:
            break
        marks |= new
    out = []
    for r in v:
        ei, xi = int(r["entry_idx"]), int(r["exit_idx"])
        if int(r["status"]) == 0:  # ainda aberto no fim dos dados: ignora (como o projeto)
            continue
        c = by_t[ei]
        sign = 1 if int(r["direction"]) == 0 else -1
        r_gross = sign * (float(r["exit_price"]) - float(r["entry_price"])) / c["risk"]
        out.append({"t": ei, "x": xi, "dir": c["dir"], "risk": c["risk"], "r_gross": r_gross})
    return out


def ref_exec(eng: Engine, cands: list[dict], cost: float, max_hold: int) -> list[dict]:
    """Referência: o simulador do projeto (research.simulate), um trade por vez."""
    old = research.MAX_HOLD
    research.MAX_HOLD = max_hold
    out, busy = [], -1
    try:
        for c in cands:
            if c["t"] <= busy:
                continue
            tr = Trade("x", "forex", c["t"], eng.df.index[c["t"]], c["dir"], c["entry"],
                       c["stop"], c["tp"])
            res = simulate(eng, tr, cost)
            if res is None:
                break
            out.append({"t": c["t"], "x": res[1], "dir": c["dir"], "risk": c["risk"],
                        "r_net": res[0]})
            busy = res[1]
    finally:
        research.MAX_HOLD = old
    return out


def run_asset(pair: str, a: Asset, eng: Engine, cfg: Cfg, cost_mult: float = 1.0,
              cands: list[dict] | None = None) -> list[dict]:
    cands = candidates(eng, cfg) if cands is None else cands
    cands = apply_filters(cands, cfg.filt)
    cost = cost_of(pair, a, cost_mult)
    rows = []
    for tr in vbt_exec(eng, cands, cfg.max_hold):
        rows.append({"asset": pair, "t": tr["t"], "time": eng.df.index[tr["t"]],
                     "dir": tr["dir"], "r": tr["r_gross"] - cost / tr["risk"]})
    return rows


# ------------------------------------------------------------------ estatística
def summarize(rows: list[dict], split: pd.Timestamp) -> dict:
    s = st(rows)
    if s["n"] == 0:
        return {"n": 0}
    s1 = st([x for x in rows if x["time"] < split])
    s2 = st([x for x in rows if x["time"] >= split])
    return {"n": s["n"], "win": round(float(s["win"]), 1), "avg": round(float(s["avg"]), 3),
            "tot": round(float(s["tot"]), 2),
            "pf": None if s["pf"] == float("inf") else round(float(s["pf"]), 2),
            "worst": s["worst"],
            "n1": s1["n"], "avg_1": round(float(s1.get("avg", 0.0)), 3),
            "n2": s2["n"], "avg_2": round(float(s2.get("avg", 0.0)), 3)}


def boot_mean(r: np.ndarray, rng: np.random.Generator, B: int = 20000) -> dict:
    m = rng.choice(r, size=(B, len(r)), replace=True).mean(axis=1)
    return {"lo": round(float(np.percentile(m, 2.5)), 3), "hi": round(float(np.percentile(m, 97.5)), 3),
            "p_le0": round(float((m <= 0).mean()), 4)}


def boot_months(rows: list[dict], rng: np.random.Generator, B: int = 10000) -> dict:
    """Bootstrap em BLOCOS de mês (trades do mesmo mês são parecidos: mercado/dólar em bloco)."""
    by: dict[str, list[float]] = {}
    for x in rows:
        by.setdefault(x["time"].strftime("%Y-%m"), []).append(x["r"])
    blocks = [np.array(v) for v in by.values()]
    ms = []
    for _ in range(B):
        pick = rng.integers(0, len(blocks), len(blocks))
        ms.append(np.concatenate([blocks[i] for i in pick]).mean())
    ms = np.array(ms)
    return {"lo": round(float(np.percentile(ms, 2.5)), 3), "hi": round(float(np.percentile(ms, 97.5)), 3),
            "p_le0": round(float((ms <= 0).mean()), 4), "months": len(blocks)}


def streaks(r: np.ndarray, n_trades: int, rng: np.random.Generator, sims: int = 20000) -> dict:
    """Sorteia sequências de n_trades trades (reamostrando os R reais) e mede a maior
    sequência seguida de perdas e a maior queda acumulada (em R)."""
    draw = rng.choice(r, size=(sims, n_trades), replace=True)
    loss = draw < 0
    run = np.zeros(sims, int)
    worst = np.zeros(sims, int)
    for j in range(n_trades):
        run = np.where(loss[:, j], run + 1, 0)
        worst = np.maximum(worst, run)
    eq = np.cumsum(draw, axis=1)
    dd = (np.maximum.accumulate(np.concatenate([np.zeros((sims, 1)), eq], 1), axis=1)[:, 1:] - eq).max(axis=1)
    q = lambda x, p: float(np.percentile(x, p))  # noqa: E731
    return {"trades": n_trades,
            "streak_p50": q(worst, 50), "streak_p90": q(worst, 90), "streak_p99": q(worst, 99),
            "p_streak_ge8": round(float((worst >= 8).mean()), 4),
            "dd_p50": round(q(dd, 50), 1), "dd_p90": round(q(dd, 90), 1), "dd_p99": round(q(dd, 99), 1),
            "p_dd_ge5R": round(float((dd >= 5).mean()), 4)}


def perm_p(base_r: np.ndarray, k: int, obs: float, rng: np.random.Generator, B: int = 20000) -> float:
    """P(média de k trades sorteados da Varrida base >= obs): quanto o filtro pode ser sorte."""
    if k == 0 or len(base_r) == 0:
        return 1.0
    m = rng.choice(base_r, size=(B, k), replace=True).mean(axis=1)
    return float((m >= obs).mean())


# ------------------------------------------------------------------ etapas
def step1(U: dict, split: pd.Timestamp, frozen: dict | None) -> dict:
    """Sanidade: (a) vectorbt x simulador do projeto, trade a trade; (b) sweep_idea x candidatos;
    (c) comparação com src/model_stats.json."""
    out = {"pairs": {}, "idea_mismatch": 0, "ideas_total": 0, "trade_mismatch": 0}
    vb_rows, ref_rows = [], []
    for p in CURRENT:
        a, eng, _ = U[p]
        cands = candidates(eng, BASE)
        # (b) cada candidato tem de ser igual ao sweep_idea de produção
        prod = {t: sweep_idea(eng, t) for t in range(PD_LOOKBACK + 5, eng.n)}
        prod = {t: i for t, i in prod.items() if i}
        mine = {c["t"]: c for c in cands}
        out["ideas_total"] += len(prod)
        bad = set(prod) ^ set(mine)
        for t in set(prod) & set(mine):
            i, c = prod[t], mine[t]
            if (i.direction, round(i.entry, 9), round(i.stop, 9), round(i.tp1, 9)) != \
               (c["dir"], round(c["entry"], 9), round(c["stop"], 9), round(c["tp"], 9)):
                bad.add(t)
        out["idea_mismatch"] += len(bad)
        # (a) execução
        cost = cost_of(p, a)
        ref = ref_exec(eng, cands, cost, 90)
        vb = vbt_exec(eng, cands, 90)
        key_r = [(x["t"], x["x"], round(x["r_net"], 6)) for x in ref]
        key_v = [(x["t"], x["x"], round(x["r_gross"] - cost / x["risk"], 6)) for x in vb]
        diff = len(set(key_r) ^ set(key_v))
        out["trade_mismatch"] += diff
        out["pairs"][p] = {"ref_n": len(ref), "vbt_n": len(vb), "diff_trades": diff}
        ref_rows += [{"time": eng.df.index[x["t"]], "r": x["r_net"]} for x in ref]
        vb_rows += [{"time": eng.df.index[x["t"]], "r": x["r_gross"] - cost / x["risk"]} for x in vb]
    out["ref"], out["vbt"] = summarize(ref_rows, split), summarize(vb_rows, split)
    try:
        js = json.load(open(os.path.join(os.path.dirname(__file__), "model_stats.json")))
        out["json"] = js["VARRIDA"]["forex"]
    except Exception:  # noqa: BLE001
        out["json"] = None
    out["frozen"] = frozen
    return out


def frozen_repro(cache: str | None, cutoff: pd.Timestamp) -> dict:
    """Mesma conta, mas só com dados até a data em que o model_stats.json foi gerado."""
    rows = []
    for p in CURRENT:
        a, eng, _ = build(p, cache, cutoff)
        rows.append((p, a, eng))
    first = min(e.df.index[0] for _, _, e in rows)
    last = max(e.df.index[-1] for _, _, e in rows)
    split = first + (last - first) / 2
    allr = []
    for p, a, eng in rows:
        allr += run_asset(p, a, eng, BASE)
    return {"cutoff": str(cutoff.date()), **summarize(allr, split)}


def step2(U: dict, split: pd.Timestamp) -> dict:
    res = {}
    for p in CURRENT + EXTRAS:
        if p not in U:
            continue
        a, eng, _ = U[p]
        rows = run_asset(p, a, eng, BASE)
        s = summarize(rows, split)
        s["cost_pips"] = round(cost_of(p, a) / (0.01 if a.currency == "JPY" else 0.0001), 2)
        for m in (1.5, 2.0):
            r2 = run_asset(p, a, eng, BASE, cost_mult=m)
            s[f"avg_cost_x{m}"] = round(float(np.mean([x["r"] for x in r2])), 3) if r2 else None
        s["ok"] = bool(s["n"] >= 15 and s["n1"] >= 5 and s["n2"] >= 5 and s["avg"] > 0
                       and s["avg_1"] > 0 and s["avg_2"] > 0)
        res[p] = s
    return res


def pool(U: dict, pairs: list[str], cfg: Cfg, cost_mult: float = 1.0) -> list[dict]:
    rows = []
    for p in pairs:
        a, eng, _ = U[p]
        rows += run_asset(p, a, eng, cfg, cost_mult)
    return rows


def step3(U: dict, split: pd.Timestamp, universe: list[str], rng) -> dict:
    out: dict = {"universe": universe}
    # --- sensibilidade (um parâmetro de cada vez)
    grid = {
        "buf": [0.1, 0.2, 0.3, 0.4, 0.5],
        "min_stop": [0.3, 0.5, 0.75, 1.0],
        "max_stop": [2.0, 2.5, 3.0, 4.0],
        "min_rr": [1.5, 2.0, 2.5, 3.0],
        "max_hold": [30, 60, 90, 150],
    }
    one = []
    for k, vals in grid.items():
        for v in vals:
            s = summarize(pool(U, universe, replace(BASE, **{k: v})), split)
            one.append({"param": k, "value": v, "base": v == getattr(BASE, k), **s})
    for rr in (1.5, 2.0, 2.5, 3.0):
        s = summarize(pool(U, universe, replace(BASE, tp_mode="fixed", rr_fixed=rr)), split)
        one.append({"param": "alvo_fixo_R", "value": rr, "base": False, **s})
    out["one_at_a_time"] = one
    # --- grade conjunta (buf × max_stop × min_rr)
    joint = []
    for buf, ms, rr in itertools.product([0.1, 0.2, 0.3], [2.0, 3.0, 4.0], [1.5, 2.0, 3.0]):
        s = summarize(pool(U, universe, replace(BASE, buf=buf, max_stop=ms, min_rr=rr)), split)
        joint.append({"buf": buf, "max_stop": ms, "min_rr": rr, **s})
    out["joint"] = joint
    ok = [j for j in joint if j["n"] and j["avg"] > 0]
    out["joint_pos"] = f"{len(ok)}/{len(joint)}"
    out["joint_pos_both_years"] = f"{sum(1 for j in joint if j['n'] and j['avg_1'] > 0 and j['avg_2'] > 0)}/{len(joint)}"
    out["joint_avg_range"] = [min(j["avg"] for j in joint), max(j["avg"] for j in joint)]
    # --- Monte Carlo / bootstrap (trades da Varrida base)
    rows = pool(U, universe, BASE)
    r = np.array([x["r"] for x in rows])
    out["base"] = summarize(rows, split)
    out["boot_iid"] = boot_mean(r, rng)
    out["boot_months"] = boot_months(rows, rng)
    out["streaks_1y"] = streaks(r, max(1, len(r) // 2), rng)
    out["streaks_2y"] = streaks(r, len(r), rng)
    out["loss_rate"] = round(float((r < 0).mean() * 100), 1)
    # média se cada trade custasse 0,1R a mais (pior execução/deslizamento)
    out["avg_minus_0_1R"] = round(float(r.mean() - 0.1), 3)
    out["cost_stress"] = {f"x{m}": round(float(np.mean([x["r"] for x in pool(U, universe, BASE, m)])), 3)
                          for m in (1.5, 2.0, 3.0)}
    # só 1º ano / só 2º ano (bootstrap separado)
    for nm, sel in (("y1", [x for x in rows if x["time"] < split]), ("y2", [x for x in rows if x["time"] >= split])):
        out[f"boot_{nm}"] = boot_mean(np.array([x["r"] for x in sel]), rng) if sel else None
    # por trade: quanto da média vem dos 5 melhores trades?
    rs = np.sort(r)[::-1]
    out["top5_share"] = round(float(rs[:5].sum() / r.sum()), 2) if r.sum() > 0 else None
    out["avg_without_top5"] = round(float(rs[5:].mean()), 3) if len(rs) > 5 else None
    return out


def step4(U: dict, split: pd.Timestamp, universe: list[str], rng) -> dict:
    cache = {p: candidates(U[p][1], BASE) for p in universe}

    def go(names):
        rows = []
        for p in universe:
            a, eng, _ = U[p]
            rows += run_asset(p, a, eng, replace(BASE, filt=names), cands=cache[p])
        return rows

    base = go(())
    base_r1 = np.array([x["r"] for x in base if x["time"] < split])
    base_r2 = np.array([x["r"] for x in base if x["time"] >= split])
    sb = summarize(base, split)
    res = {"universe": universe, "base": sb, "combos": [], "n_tested": len(COMBOS)}
    for names in COMBOS:
        rows = go(names)
        s = summarize(rows, split)
        if not s["n"]:
            res["combos"].append({"combo": "+".join(names), **s, "passa": False})
            continue
        s["p_treino"] = round(perm_p(base_r1, s["n1"], s["avg_1"], rng), 3)
        s["p_prova"] = round(perm_p(base_r2, s["n2"], s["avg_2"], rng), 3)
        s["p_prova_ajust"] = round(min(1.0, s["p_prova"] * len(COMBOS)), 3)
        s["passa"] = bool(s["n"] >= 30 and s["avg_1"] > sb["avg_1"] and s["avg_2"] > sb["avg_2"])
        res["combos"].append({"combo": "+".join(names), **s})
    res["any_pass"] = any(c.get("passa") for c in res["combos"])
    res["any_pass_robust"] = any(c.get("passa") and c.get("p_prova_ajust", 1) <= 0.2 for c in res["combos"])
    return res


# ------------------------------------------------------------------ relatório
def f(x, nd=2, sign=True):
    if x is None:
        return "–"
    return f"{x:+.{nd}f}" if sign else f"{x:.{nd}f}"


def report(R: dict) -> str:
    s1, s2, s3, s4 = R["step1"], R["step2"], R["step3"], R["step4"]
    L = ["# Pesquisa com vectorbt — Varrida de liquidez (forex)", "",
         f"Período dos dados: {R['period'][0]} → {R['period'][1]} (4h). 1º ano = treino, "
         f"2º ano = prova (divisão em {R['split']}). Dados gratuitos do Yahoo (1h → 4h).", "",
         "> **Só pesquisa em histórico. Não é garantia de lucro.** Nada daqui foi para o scanner, "
         "o WATCHLIST ou o risco.", ""]

    # ------- 1
    L += ["## 1. Sanidade: o vectorbt reproduz os números atuais?", ""]
    j, rf, vb = s1["json"], s1["ref"], s1["vbt"]
    L += ["| Fonte | Trades | Acerto | Média | 1º ano | 2º ano |", "|---|---|---|---|---|---|"]
    if j:
        L.append(f"| `model_stats.json` (gerado em 18/11/2026) | {j['n']} | {j['win']:.0f}% | "
                 f"{f(j['avg'])}R | {f(j['avg_1'])}R | {f(j['avg_2'])}R |")
    fz = s1.get("frozen")
    if fz:
        L.append(f"| Simulador do projeto, dados cortados em {fz['cutoff']} | {fz['n']} | {fz['win']:.0f}% | "
                 f"{f(fz['avg'])}R | {f(fz['avg_1'])}R | {f(fz['avg_2'])}R |")
    L.append(f"| Simulador do projeto, dados de hoje | {rf['n']} | {rf['win']:.0f}% | {f(rf['avg'])}R | "
             f"{f(rf['avg_1'])}R | {f(rf['avg_2'])}R |")
    L.append(f"| **vectorbt, dados de hoje** | {vb['n']} | {vb['win']:.0f}% | {f(vb['avg'])}R | "
             f"{f(vb['avg_1'])}R | {f(vb['avg_2'])}R |")
    L += ["", f"- Sinais: {s1['ideas_total']} sinais de `sweep_idea` conferidos um a um contra os meus candidatos: "
          f"**{s1['idea_mismatch']} diferenças**.",
          f"- Trades vectorbt x simulador do projeto (mesmo candle de entrada, mesmo de saída, mesmo R): "
          f"**{s1['trade_mismatch']} diferenças** em {sum(p['ref_n'] for p in s1['pairs'].values())} trades.",
          "- Por que o JSON não bate 100% com os dados de hoje: o Yahoo só dá ~2 anos de 1h, então a janela "
          "anda junto com a data (o JSON foi feito em 18/11; hoje é 29/11 — entraram ~9 dias novos e saíram "
          "~9 dias do começo, e o ponto de corte treino/prova também mudou). O corte em 18/11 acima mostra "
          "quanto é só efeito de janela.", ""]

    # ------- 2
    L += ["## 2. Pares extras de forex", "",
          "Custos de ida e volta usados (pips): atuais = os da produção (1,2; EUR/CHF 1,5). Extras: "
          + ", ".join(f"{k} {v}" for k, v in EXTRA_PIPS.items()) +
          ". Regra de aprovação: média > 0 no total **e** no 1º **e** no 2º ano, com n ≥ 15 e ≥ 5 trades em cada ano.", "",
          "| Par | Custo (pips) | Trades | Acerto | Média | 1º ano (n) | 2º ano (n) | Média c/ custo ×1,5 | ×2 | Aprovado? |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for p, s in s2.items():
        tag = "atual" if p in CURRENT else "extra"
        if not s["n"]:
            L.append(f"| {p} ({tag}) | {s['cost_pips']} | 0 | – | – | – | – | – | – | não |")
            continue
        L.append(f"| {p} ({tag}) | {s['cost_pips']} | {s['n']} | {s['win']:.0f}% | {f(s['avg'])}R | "
                 f"{f(s['avg_1'])}R ({s['n1']}) | {f(s['avg_2'])}R ({s['n2']}) | {f(s['avg_cost_x1.5'])}R | "
                 f"{f(s['avg_cost_x2.0'])}R | {'**SIM**' if s['ok'] else 'não'} |")
    ex = R["extras_pool"]
    L += ["", f"- Extras aprovados: **{', '.join(R['approved']) or 'nenhum'}**.",
          f"- Contagem de controle: dos 7 pares atuais, {R['current_ok']} passam na mesma regra; dos {len(EXTRAS)} extras, "
          f"{len(R['approved'])} passam. Com 22 pares testados, alguns passam só por sorte.",
          f"- Todos os extras juntos (sem escolher): {ex['all']['n']} trades, média {f(ex['all']['avg'])}R "
          f"(1º ano {f(ex['all']['avg_1'])}R, 2º ano {f(ex['all']['avg_2'])}R); IC 95% da média "
          f"[{f(ex['all_ci']['lo'])}; {f(ex['all_ci']['hi'])}].",
          f"- Só os aprovados: {ex['appr']['n']} trades, média {f(ex['appr'].get('avg'))}R — este número é "
          "**otimista** porque os pares foram escolhidos olhando o resultado.", ""]
    L += ["### Qualidade dos dados (1h do Yahoo → 4h)", "",
          "| Par | Candles 1h | Candles 4h | Início | Fim | Buracos 12–60h | Buracos ≥60h | Candles planos % | Candles > 8 ATR | Duplicados |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for q in R["quality"]:
        L.append(f"| {q['pair']} | {q['bars_1h']} | {q['bars_4h']} | {q['first']} | {q['last']} | {q['gaps_12_60h']} | "
                 f"{q['gaps_60h+']} | {q['flat_pct']} | {q['range_gt8atr']} | {q['dup_1h']} |")
    L += ["", "Leitura: buracos de 12–60h fora de fim de semana indicariam dados faltando; candles planos e "
          "candles gigantes indicariam ticks ruins. (Dado gratuito não tem bid/ask: o spread é suposição.)", ""]

    # ------- 3
    L += ["## 3. Robustez da Varrida", "",
          f"Universo: {', '.join(s3['universe'])}. Base: {s3['base']['n']} trades, acerto {s3['base']['win']:.0f}%, "
          f"média {f(s3['base']['avg'])}R (1º ano {f(s3['base']['avg_1'])}R, 2º ano {f(s3['base']['avg_2'])}R).", "",
          "### 3a. Sensibilidade (um parâmetro por vez; linha em negrito = valor de produção)", "",
          "| Parâmetro | Valor | Trades | Acerto | Média | 1º ano | 2º ano |", "|---|---|---|---|---|---|---|"]
    for r in s3["one_at_a_time"]:
        b = "**" if r["base"] else ""
        L.append(f"| {b}{r['param']}{b} | {b}{r['value']}{b} | {r['n']} | {r.get('win', 0):.0f}% | "
                 f"{f(r.get('avg'))}R | {f(r.get('avg_1'))}R | {f(r.get('avg_2'))}R |")
    jr = s3["joint_avg_range"]
    L += ["", f"### 3b. Grade conjunta (buffer × stop máx × R:R mín = 27 combinações)", "",
          f"- Média positiva no total: **{s3['joint_pos']}**; positiva nos DOIS anos: **{s3['joint_pos_both_years']}**; "
          f"média varia de {f(jr[0])}R a {f(jr[1])}R.", "",
          "### 3c. Monte Carlo / bootstrap", "",
          f"- IC 95% da média (sorteando trades): **[{f(s3['boot_iid']['lo'])}R ; {f(s3['boot_iid']['hi'])}R]**, "
          f"chance da média ser ≤ 0: {s3['boot_iid']['p_le0']*100:.1f}%.",
          f"- IC 95% em blocos de mês ({s3['boot_months']['months']} meses): "
          f"[{f(s3['boot_months']['lo'])}R ; {f(s3['boot_months']['hi'])}R], chance ≤ 0: {s3['boot_months']['p_le0']*100:.1f}%.",
          f"- Só 1º ano: IC [{f(s3['boot_y1']['lo'])} ; {f(s3['boot_y1']['hi'])}]R; só 2º ano: "
          f"[{f(s3['boot_y2']['lo'])} ; {f(s3['boot_y2']['hi'])}]R.",
          f"- Custo pior: média com spread ×1,5 = {f(s3['cost_stress']['x1.5'])}R, ×2 = {f(s3['cost_stress']['x2.0'])}R, "
          f"×3 = {f(s3['cost_stress']['x3.0'])}R; se cada trade perdesse mais 0,1R: {f(s3['avg_minus_0_1R'])}R.",
          f"- Concentração: os 5 melhores trades respondem por {s3['top5_share']*100:.0f}% do lucro total; sem eles a média cai para "
          f"{f(s3['avg_without_top5'])}R." if s3["top5_share"] is not None else "- Concentração: n/d.",
          f"- Perdas seguidas (acerto de só {100-s3['loss_rate']:.0f}%): em ~{s3['streaks_1y']['trades']} trades (≈1 ano) a pior sequência de "
          f"perdas é tipicamente {s3['streaks_1y']['streak_p50']:.0f} (mediana), {s3['streaks_1y']['streak_p90']:.0f} (percentil 90) e {s3['streaks_1y']['streak_p99']:.0f} (percentil 99). "
          f"Chance de ≥ 8 perdas seguidas em 1 ano: {s3['streaks_1y']['p_streak_ge8']*100:.0f}%.",
          f"- Maior queda acumulada em 1 ano (em R): mediana {s3['streaks_1y']['dd_p50']}R, percentil 90 {s3['streaks_1y']['dd_p90']}R, "
          f"percentil 99 {s3['streaks_1y']['dd_p99']}R; chance de uma queda ≥ 5R (≈ a pausa do mês, −10%): "
          f"{s3['streaks_1y']['p_dd_ge5R']*100:.0f}%.", ""]

    # ------- 4
    L += ["## 4. Nível \"MUITO ALTA\"", "",
          f"Filtros definidos **antes** de olhar resultados (commit de pré-registro): T2 = zona com 2+ toques; "
          f"DISP = candle de varrida forte (corpo ≥ 0,8 ATR, fecha na ponta); PD = Premium/Discount a favor; "
          f"SESS = candle que fecha 05h/09h/13h NY (Londres+NY); RR3 = alvo ≥ 3R. "
          f"\"Sem notícia de alto impacto\" **não foi testado**: o feed gratuito só tem a semana atual, sem histórico. "
          f"**{s4['n_tested']} combinações testadas** (5 simples, 4 duplas, 1 tripla). "
          f"Universo: {', '.join(s4['universe'])}. Regra: ≥ 30 trades e média melhor que a Varrida base "
          f"({f(s4['base']['avg_1'])}R no 1º ano / {f(s4['base']['avg_2'])}R no 2º) nos DOIS anos. "
          "`p` = chance de uma amostra sorteada da base ter média igual ou melhor só por sorte (corrigido ×10 pelos testes).", "",
          "| Filtro | Trades | Acerto | Média | 1º ano (n) | 2º ano (n) | p 1º | p 2º ajustado | Passa? |",
          "|---|---|---|---|---|---|---|---|---|"]
    for c in s4["combos"]:
        if not c.get("n"):
            L.append(f"| {c['combo']} | 0 | – | – | – | – | – | – | não |")
            continue
        L.append(f"| {c['combo']} | {c['n']} | {c['win']:.0f}% | {f(c['avg'])}R | {f(c['avg_1'])}R ({c['n1']}) | "
                 f"{f(c['avg_2'])}R ({c['n2']}) | {c['p_treino']:.2f} | {c['p_prova_ajust']:.2f} | "
                 f"{'**SIM**' if c['passa'] else 'não'} |")
    L += ["", f"Base (sem filtro): {s4['base']['n']} trades, {f(s4['base']['avg'])}R (1º ano {f(s4['base']['avg_1'])}R, "
          f"2º ano {f(s4['base']['avg_2'])}R).", ""]

    # ------- conclusão
    L += ["## Conclusão", ""] + R["verdict"]
    L += ["", "## Como reproduzir", "",
          "```", "python -m venv .venv && .venv/bin/pip install vectorbt requests pandas numpy",
          ".venv/bin/python src/vectorbt_research.py", "```",
          "O vectorbt é usado só aqui; ele não está no `requirements.txt` de produção.", ""]
    return "\n".join(L)


def verdict(R: dict) -> list[str]:
    s1, s3, s4 = R["step1"], R["step3"], R["step4"]
    v = []
    ok1 = s1["idea_mismatch"] == 0 and s1["trade_mismatch"] == 0
    v.append(f"- **Sanidade:** {'o vectorbt reproduz o simulador do projeto exatamente (0 diferenças)' if ok1 else 'HÁ diferenças entre vectorbt e simulador do projeto — ver seção 1'}. "
             "Isso só prova que a ferramenta executa as mesmas regras; **não** é uma segunda confirmação independente da estratégia (os sinais são os mesmos).")
    b = s3["boot_iid"]
    robust = b["lo"] > 0 and s3["boot_months"]["lo"] > 0
    v.append(f"- **Varrida em forex:** média {f(s3['base']['avg'])}R, IC 95% [{f(b['lo'])}; {f(b['hi'])}]R "
             f"({'exclui' if b['lo'] > 0 else 'NÃO exclui'} zero; em blocos de mês: [{f(s3['boot_months']['lo'])}; {f(s3['boot_months']['hi'])}]R "
             f"— {'exclui' if s3['boot_months']['lo'] > 0 else 'NÃO exclui'} zero). "
             f"Positiva em {s3['joint_pos']} das combinações de parâmetros e em {s3['joint_pos_both_years']} nos dois anos.")
    v.append(f"- **Vantagem robusta ou sorte?** " + R["robust_text"])
    v.append(f"- **Pares extras:** " + R["extras_text"])
    v.append(f"- **MUITO ALTA:** " + R["muito_text"])
    v.append(f"- **vectorbt:** " + R["vbt_text"])
    return v


# ------------------------------------------------------------------ principal
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default=None, help="pasta para guardar/reusar os downloads")
    ap.add_argument("--out", default="results")
    ap.add_argument("--frozen", default="2026-11-18T21:00:00+00:00",
                    help="data de corte para a reprodução do model_stats.json")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    rng = np.random.default_rng(12345)

    U, qual = {}, []
    for p in CURRENT + EXTRAS:
        try:
            U[p] = build(p, args.cache)
            qual.append(quality(p, U[p][2], U[p][1]))
            print("ok", p, U[p][1].n, flush=True)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
    first = min(e.df.index[0] for _, e, _ in U.values())
    last = max(e.df.index[-1] for _, e, _ in U.values())
    split = first + (last - first) / 2
    R: dict = {"period": [str(first.date()), str(last.date())], "split": str(split.date()), "quality": qual}

    frozen = None
    try:
        frozen = frozen_repro(args.cache, pd.Timestamp(args.frozen))
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    R["step1"] = step1(U, split, frozen)
    print("etapa 1:", R["step1"]["ref"], R["step1"]["vbt"], R["step1"]["trade_mismatch"], flush=True)

    R["step2"] = step2(U, split)
    cur_ok = sum(1 for p in CURRENT if R["step2"].get(p, {}).get("ok"))
    approved = [p for p in EXTRAS if R["step2"].get(p, {}).get("ok")]
    R["current_ok"], R["approved"] = cur_ok, approved
    ex_rows = pool(U, [p for p in EXTRAS if p in U], BASE)
    ap_rows = pool(U, approved, BASE) if approved else []
    R["extras_pool"] = {"all": summarize(ex_rows, split),
                        "all_ci": boot_mean(np.array([x["r"] for x in ex_rows]), rng) if ex_rows else {"lo": 0, "hi": 0},
                        "appr": summarize(ap_rows, split) if ap_rows else {"n": 0}}
    print("aprovados:", approved, flush=True)

    uni = CURRENT + approved
    R["step3"] = step3(U, split, uni, rng)
    R["step3_current_only"] = step3(U, split, CURRENT, rng) if approved else None
    R["step4"] = step4(U, split, uni, rng)
    R["step4_current_only"] = step4(U, split, CURRENT, rng) if approved else None
    R["robust_text"] = R["extras_text"] = R["muito_text"] = R["vbt_text"] = "(a preencher)"
    return finish(R, args.out)


def finish(R: dict, out: str) -> int:
    """Textos de conclusão são montados por regras a partir dos números (nada escrito à mão)."""
    s3, s4 = R["step3"], R["step4"]
    b, bm = s3["boot_iid"], s3["boot_months"]
    pos_both = int(s3["joint_pos_both_years"].split("/")[0])
    if b["lo"] > 0 and bm["lo"] > 0 and pos_both >= 20:
        R["robust_text"] = ("Parece **razoavelmente robusta**: positiva em quase todas as variações de parâmetros e o intervalo "
                            "de confiança não inclui zero. Mesmo assim são ~2 anos de um único regime de mercado.")
    elif b["lo"] > 0 or pos_both >= 14:
        R["robust_text"] = ("**Evidência moderada, não conclusiva.** Positiva na maioria das variações, mas o intervalo de confiança "
                            "é largo e/ou encosta em zero quando se respeita que os trades do mesmo mês são parecidos. "
                            "Pode ser vantagem real pequena OU sorte do histórico; só mais tempo em paper trading separa as duas.")
    else:
        R["robust_text"] = ("**Fraca.** O intervalo de confiança inclui zero ou a vantagem some com pequenas mudanças — tratar como sorte do histórico.")
    ap = R["approved"]
    ex = R["extras_pool"]
    if ap:
        R["extras_text"] = (f"passaram na regra: {', '.join(ap)}. Mas os extras sem escolha, juntos, deram {f(ex['all']['avg'])}R "
                            f"({ex['all']['n']} trades) e {R['current_ok']} de 7 pares atuais passam na mesma regra: "
                            "com tantos pares testados, parte dos aprovados é sorte. Ver seção 2 e a proposta no commit separado.")
    else:
        R["extras_text"] = "nenhum par extra passou na regra (positivo nos dois anos, n ≥ 15). Não incluir."
    if s4["any_pass_robust"]:
        R["muito_text"] = "há combinação(ões) que passam na regra e sobrevivem à correção de testes múltiplos (ver tabela); ainda assim exige confirmação em paper trading."
    elif s4["any_pass"]:
        R["muito_text"] = ("algumas combinações passam na regra pedida, mas **não sobrevivem à correção por testes múltiplos** "
                           f"(10 combinações testadas; p ajustado > 0,2). Isso é compatível com sorte. **Não existe um nível acima de ALTA provado pelos dados.**")
    else:
        R["muito_text"] = "**nenhuma combinação passou.** Não existe um nível acima de ALTA provado pelos dados — manter ALTA como teto."
    R["vbt_text"] = ("(ver recomendação no resumo final)")
    R["verdict"] = verdict(R)
    with open(os.path.join(out, "research_vectorbt.json"), "w", encoding="utf-8") as fh:
        json.dump(R, fh, indent=1, ensure_ascii=False, default=str)
    md = report(R)
    with open(os.path.join(out, "research_vectorbt.md"), "w", encoding="utf-8") as fh:
        fh.write(md + "\n")
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
