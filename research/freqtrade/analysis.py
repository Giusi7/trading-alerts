"""Análise principal: 13 estratégias × 2 variantes (compra+venda), controle aleatório, bootstrap, benchmark Donchian.

Uso: python research/freqtrade/analysis.py <data/kraken> <outdir_com_csv_do_freqtrade> <results.json>
Livro COMBINADO (compra+venda) e lados separados calculados com np_sim (validado contra o Freqtrade no lado compra).
"""
from __future__ import annotations

import json
import sys
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "strategies"))
import common  # noqa: E402
import np_sim  # noqa: E402
import rf_signals as rs  # noqa: E402

FIRST = 130          # = startup_candle_count do Freqtrade
N_TESTS = 26
ALPHA = 0.05
DRAWS = 2000


# ------------------------------------------------------------------ dados por moeda
class Asset:
    def __init__(self, d: Path, base: str):
        df = common.load_pair(d, base).reset_index()
        self.base = base
        self.df = df
        self.o, self.h, self.l, self.c = [df[x].to_numpy(float) for x in ("open", "high", "low", "close")]
        self.date = df["date"]
        self.n = len(df)
        dd = common.load_pair(d, base, "1d")
        up = rs.daily_trend_up(dd)
        c = dd["close"]
        f, s = c.ewm(span=20, adjust=False).mean(), c.ewm(span=50, adjust=False).mean()
        down = (c < s) & (f < s)
        down.iloc[:50] = False
        self.d_up = rs.map_daily(df, up).to_numpy()
        self.d_dn = rs.map_daily(df, down).to_numpy()
        k = float(self.c[0]) ** 2
        self.inv = pd.DataFrame({"open": k / df["open"], "high": k / df["low"], "low": k / df["high"],
                                 "close": k / df["close"], "volume": df["volume"]})
        self._cache: dict = {}

    def sim(self, short: bool, entry_close: bool = False):
        key = (short, entry_close)
        if key not in self._cache:
            self._cache[key] = np_sim.outcome_arrays(self.o, self.h, self.l, self.c, short=short,
                                                     entry_close=entry_close)
        return self._cache[key]

    def signals(self, name: str, variant: str):
        sl = rs.SIGNALS[name](self.df).to_numpy(bool)
        ss = rs.SIGNALS[name](self.inv).to_numpy(bool)
        if variant == "daily":
            sl, ss = sl & self.d_up, ss & self.d_dn
        return sl, ss


def load_assets(d: Path) -> list[Asset]:
    return [Asset(d, b) for b in common.kraken_bases(d)]


# ------------------------------------------------------------------ livro (1 trade por vez por moeda)
def book(a: Asset, sl: np.ndarray, ss: np.ndarray, sides: str = "both", entry_close: bool = False,
         strict: bool = False) -> list[tuple]:
    """Retorna [(t, lado(+1/-1), r0, idx_saida, entrada, risco)]."""
    rl, el, atr = a.sim(False, entry_close)
    rsh, es, _ = a.sim(True, entry_close)
    out, busy = [], -1
    first = 60 if entry_close else FIRST
    for t in np.flatnonzero((sl if sides != "short" else False) | (ss if sides != "long" else False)):
        if t < first or (t <= busy if strict else t < busy):
            continue
        both = (sides == "both" and sl[t] and ss[t])
        if both:
            continue  # ambíguo: nenhum
        side = 1 if (sl[t] and sides != "short") else -1
        r0, ex = (rl, el) if side == 1 else (rsh, es)
        if np.isnan(r0[t]) or np.isnan(atr[t]):
            continue
        entry = a.c[t] if entry_close else a.o[t + 1]
        out.append((int(t), side, float(r0[t]), int(ex[t]), float(entry), float(2 * atr[t])))
        busy = ex[t]
    return out


def to_frame(assets, books) -> pd.DataFrame:
    rows = []
    for a, b in zip(assets, books):
        for (t, side, r0, ex, entry, risk) in b:
            rows.append((a.base, a.date.iloc[t], side, r0, entry / risk))
    df = pd.DataFrame(rows, columns=["asset", "time", "side", "r0", "cf"])
    return df


def r_cost(df: pd.DataFrame, cost: float) -> np.ndarray:
    return (df["r0"] - cost * df["cf"]).to_numpy()


def describe(df: pd.DataFrame, split, level: float) -> dict:
    out = {}
    for tag, cost in (("c15", common.COST_BASE), ("c30", common.COST_HARD)):
        r = r_cost(df, cost)
        y1 = (df["time"] < split).to_numpy()
        out[tag] = {"n": len(r), "win": float((r > 0).mean() * 100) if len(r) else None,
                    "avg": float(r.mean()) if len(r) else None,
                    "n1": int(y1.sum()), "avg1": float(r[y1].mean()) if y1.any() else None,
                    "n2": int((~y1).sum()), "avg2": float(r[~y1].mean()) if (~y1).any() else None}
    return out


def ci(df: pd.DataFrame, level: float, cost: float = common.COST_BASE) -> list:
    if len(df) < 10:
        return [None, None, None]
    r = r_cost(df, cost)
    lo, hi, p = common.block_bootstrap_ci(r, common.month_blocks(df["time"]), level=level)
    return [lo, hi, p]


# ------------------------------------------------------------------ placebo
def placebo_worker(args):
    seed, cands, counts, side_prob, cost = args
    rng = np.random.default_rng(seed)
    tot, n = 0.0, 0
    for (idx, rl, el, rsh, es, cf_l, cf_s, ok_l, ok_s), k in zip(cands, counts):
        if k == 0 or len(idx) == 0:
            continue
        pick = np.sort(rng.choice(idx, size=min(k, len(idx)), replace=False))
        busy = -1
        for t in pick:
            if t < busy:
                continue
            long_ = rng.random() < side_prob
            if long_ and not ok_l[t]:
                long_ = False if ok_s[t] else True
            if (not long_) and not ok_s[t]:
                long_ = True if ok_l[t] else False
            if long_:
                if not ok_l[t]:
                    continue
                r, ex, cf = rl[t] - cost * cf_l[t], el[t], 0
            else:
                if not ok_s[t]:
                    continue
                r, ex = rsh[t] - cost * cf_s[t], es[t]
            tot += r
            n += 1
            busy = ex
    return tot / n if n else np.nan


def placebo(assets, books, variant: str, long_frac: float, pool=None) -> np.ndarray:
    cands, counts = [], []
    for a, b in zip(assets, books):
        rl, el, atr = a.sim(False)
        rsh, es, _ = a.sim(True)
        ok_l = ~np.isnan(rl) & ~np.isnan(atr)
        ok_s = ~np.isnan(rsh) & ~np.isnan(atr)
        if variant == "daily":
            ok_l, ok_s = ok_l & a.d_up, ok_s & a.d_dn
        ok_l[:FIRST] = False
        ok_s[:FIRST] = False
        idx = np.flatnonzero(ok_l | ok_s)
        cf_l = a.o[1:].tolist() + [np.nan]
        cf_l = np.array(cf_l) / (2 * atr)
        cands.append((idx, rl, el, rsh, es, cf_l, cf_l, ok_l, ok_s))
        counts.append(len(b))
    jobs = [(s, cands, counts, long_frac, common.COST_BASE) for s in range(DRAWS)]
    if pool is None:
        return np.array([placebo_worker(j) for j in jobs])
    return np.array(list(pool.map(placebo_worker, jobs, chunksize=50)))


# ------------------------------------------------------------------ principal
def main() -> None:
    d, outdir, resf = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    assets = load_assets(d)
    split = common.split_time({a.base: a.df.set_index("date") for a in assets})
    level = 1 - ALPHA / N_TESTS
    res: dict = {"split": str(split), "n_assets": len(assets), "n_tests": N_TESTS, "level": level}

    # --- benchmark Donchian (compra+venda), em 3 regras
    bench = {}
    for label, ec, strict in (("modo_freqtrade_entrada_abre_seguinte", False, False),
                              ("regra_do_projeto_entrada_fechamento", True, True)):
        for sides in ("both", "long", "short"):
            bks = []
            for a in assets:
                sl, ss = a.signals("donchian", "daily")
                bks.append(book(a, sl, ss, sides, entry_close=ec, strict=strict))
            df = to_frame(assets, bks)
            bench[f"{label}|{sides}"] = describe(df, split, level) | {"ci": ci(df, 0.95)}
            if sides == "both" and not ec:
                bench_df, bench_bks = df, bks
    res["benchmark"] = bench
    bench_avg = bench["modo_freqtrade_entrada_abre_seguinte|both"]["c15"]["avg"]

    # --- grade
    pool = ProcessPoolExecutor(4)
    grid = {}
    long_frac_b = float((bench_df["side"] == 1).mean())
    for name in rs.ORDER:
        for variant in ("daily", "raw"):
            bks, bl, bs = [], [], []
            for a in assets:
                sl, ss = a.signals(name, variant)
                bks.append(book(a, sl, ss, "both"))
                bl.append(book(a, sl, ss, "long"))
                bs.append(book(a, sl, ss, "short"))
            dfc, dfl, dfs = to_frame(assets, bks), to_frame(assets, bl), to_frame(assets, bs)
            entry = {"combinado": describe(dfc, split, level), "compra": describe(dfl, split, level),
                     "venda": describe(dfs, split, level)}
            entry["combinado"]["ci_level"] = ci(dfc, level)
            entry["combinado"]["ci95"] = ci(dfc, 0.95)
            entry["compra"]["ci95"] = ci(dfl, 0.95)
            entry["venda"]["ci95"] = ci(dfs, 0.95)
            c15, c30 = entry["combinado"]["c15"], entry["combinado"]["c30"]
            lo = entry["combinado"]["ci_level"][0]
            gates = {
                "media_pos_total_e_anos": all(c15[k] is not None and c15[k] > 0 for k in ("avg", "avg1", "avg2")),
                "n_grande": c15["n"] >= 300 and c15["n1"] >= 100 and c15["n2"] >= 100,
                "melhor_que_donchian": c15["avg"] is not None and c15["avg"] > bench_avg,
                "ic_corrigido_acima_de_zero": lo is not None and lo > 0,
                "custo_duro_pos": c30["avg"] is not None and c30["avg"] > 0,
            }
            entry["gates"] = gates
            entry["long_frac"] = float((dfc["side"] == 1).mean()) if len(dfc) else None
            if all(v for k, v in gates.items() if k != "ic_corrigido_acima_de_zero"):
                # só para os que passaram em tudo, menos (talvez) no IC corrigido: controle aleatório informativo
                pb = placebo(assets, bks, variant, entry["long_frac"], pool)
                entry["placebo"] = {"mean": float(np.nanmean(pb)), "p": float((pb >= c15["avg"]).mean()),
                                    "p95": float(np.nanpercentile(pb, 95))}
                gates["controle_aleatorio"] = entry["placebo"]["p"] <= ALPHA / N_TESTS
            entry["aprovada"] = all(gates.values()) and "controle_aleatorio" in gates
            grid[f"{name}|{variant}"] = entry
            print(name, variant, c15["n"], None if c15["avg"] is None else round(c15["avg"], 3), flush=True)
    res["grid"] = grid
    # universo: o que o preço fez no período (contexto: regime de mercado)
    chg = [a.c[-1] / a.c[FIRST] - 1 for a in assets]
    res["universo"] = {"queda_mediana_pct": float(np.median(chg) * 100), "media_pct": float(np.mean(chg) * 100),
                       "moedas_que_cairam": int(sum(x < 0 for x in chg)), "total": len(chg),
                       "btc_pct": float([a for a in assets if a.base == "BTC"][0].c[-1] / [a for a in assets if a.base == "BTC"][0].c[FIRST] * 100 - 100)}
    dq = []
    for a in assets:
        gaps = int((a.date.diff().dt.total_seconds() / 3600 > 4.01).sum())
        flat = float((a.h == a.l).mean() * 100)
        rng_ = (a.h - a.l) / np.where(np.isnan(np_sim.atr14(a.h, a.l, a.c)), np.nan, np_sim.atr14(a.h, a.l, a.c))
        dq.append({"base": a.base, "candles": a.n, "buracos": gaps, "planos_pct": flat,
                   "extremos_8atr": int(np.nansum(rng_ > 8)), "duplicados": int(a.date.duplicated().sum())})
    res["qualidade"] = dq
    res["n_aprovadas"] = sum(v["aprovada"] for v in grid.values())

    # --- placebo do benchmark e de referência
    pb = placebo(assets, bench_bks, "daily", long_frac_b, pool)
    res["placebo_donchian"] = {"mean": float(np.nanmean(pb)), "p": float((pb >= bench_avg).mean()),
                               "p05": float(np.nanpercentile(pb, 5)), "p95": float(np.nanpercentile(pb, 95))}
    resf.write_text(json.dumps(res, indent=1, ensure_ascii=False))
    print("n aprovadas:", res["n_aprovadas"])


if __name__ == "__main__":
    main()
