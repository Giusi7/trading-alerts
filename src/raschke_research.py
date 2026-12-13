"""Pesquisa: ideias da Linda Raschke (Street Smarts) — SÓ TESTE, nada entra no sistema.

2) Holy Grail (diário): ADX(14) > 30 e subindo, +DI/-DI a favor, preço recua e TOCA a EMA20.
   Entrada: stop acima da máxima (compra) / abaixo da mínima (venda) do candle que tocou, só no dia
   seguinte. Stop: outro extremo do candle que tocou. Saídas testadas: alvo 2R (o nosso) e
   alvo na máxima/mínima de 20 dias (o dela).
3) 80-20 (diário): ontem abriu nos 20% de cima do range e fechou nos 20% de baixo (compra; espelho
   na venda). Hoje o preço passa da mínima de ontem e FECHA de volta acima dela -> entra no
   fechamento (versão que dá para seguir só com o candle diário). Stop: mínima de hoje. Alvo 2R.
4) Regra da curva de capital: reduzir o risco à metade quando a conta está em queda.
   Aplicada aos NOSSOS trades ALTA (Varrida forex/Europa + Donchian cripto ALTA) de 2 anos.

Regras fixadas ANTES de ver o resultado:
- 2) e 3): passa se, em forex, tiver ≥ 20 trades e média ≥ +0.10R (com custos) no 1º ano (treino)
  E no 2º ano (prova). Os anos mais antigos aparecem só como informação extra.
- 4): passa se melhorar o "ganho ÷ pior queda" nos DOIS anos sem perder mais de 20% do ganho total.
Simulação conservadora: se stop e alvo cabem no mesmo candle, conta o stop.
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
from models import donchian_alta, donchian_idea, sweep_idea
from research import Trade, cost_price, simulate, st
from strategy import Engine

HOLD = 20  # dias máximos no trade diário
MIN_N, MIN_AVG = 20, 0.10


# ------------------------------------------------------------------ indicadores diários
def indicators(d: pd.DataFrame) -> pd.DataFrame:
    h, l, c = d["high"], d["low"], d["close"]
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    up, dn = h.diff(), -l.diff()
    pdm = np.where((up > dn) & (up > 0), up, 0.0)
    mdm = np.where((dn > up) & (dn > 0), dn, 0.0)
    w = lambda s: pd.Series(s, index=d.index).ewm(alpha=1 / 14, adjust=False).mean()  # noqa: E731
    atr = w(tr)
    pdi, mdi = 100 * w(pdm) / atr, 100 * w(mdm) / atr
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    out = d.copy()
    out["atr"], out["pdi"], out["mdi"], out["adx"] = atr, pdi, mdi, w(dx.fillna(0))
    out["ema20"] = c.ewm(span=20, adjust=False).mean()
    out["hh20"], out["ll20"] = h.rolling(20).max(), l.rolling(20).min()
    return out


def run_daily(d: pd.DataFrame, i0: int, bull: bool, entry: float, stop: float, tp: float,
              cost: float, same_day: bool) -> float | None:
    """Simula a partir do candle i0 (o de entrada). same_day=True: no candle de entrada só o stop conta."""
    o, h, l, c = d["open"].to_numpy(), d["high"].to_numpy(), d["low"].to_numpy(), d["close"].to_numpy()
    risk = abs(entry - stop)
    start = i0 if same_day else i0 + 1
    end = min(len(d), i0 + 1 + HOLD)
    for j in range(start, end):
        if (l[j] <= stop) if bull else (h[j] >= stop):
            return -1 - cost / risk
        if j == i0:
            continue
        if (h[j] >= tp) if bull else (l[j] <= tp):
            px = tp if not ((o[j] > tp) if bull else (o[j] < tp)) else o[j]  # gap a favor no alvo
            return ((px - entry) if bull else (entry - px)) / risk - cost / risk
    if end - i0 - 1 < HOLD:
        return None
    return ((c[end - 1] - entry) if bull else (entry - c[end - 1])) / risk - cost / risk


def fix_risk(entry: float, stop: float, atr: float, bull: bool) -> float | None:
    risk = abs(entry - stop)
    if risk > 3 * atr:
        return None
    risk = max(risk, 0.3 * atr)
    return entry - risk if bull else entry + risk


def holy_grail(d: pd.DataFrame, asset) -> list[dict]:
    rows = []
    o, h, l, c = d["open"].to_numpy(), d["high"].to_numpy(), d["low"].to_numpy(), d["close"].to_numpy()
    adx, pdi, mdi, ema, atr = (d[k].to_numpy() for k in ("adx", "pdi", "mdi", "ema20", "atr"))
    hh, ll = d["hh20"].to_numpy(), d["ll20"].to_numpy()
    busy = -1
    for t in range(60, len(d) - 1):
        if t <= busy or not (adx[t] > 30 and adx[t] >= adx[t - 1]):
            continue
        for bull in (True, False):
            if bull and not (pdi[t] > mdi[t] and l[t] <= ema[t] < h[t] and c[t - 1] > ema[t - 1]):
                continue
            if not bull and not (mdi[t] > pdi[t] and h[t] >= ema[t] > l[t] and c[t - 1] < ema[t - 1]):
                continue
            n = t + 1
            trig = h[t] if bull else l[t]
            if not ((h[n] > trig) if bull else (l[n] < trig)):
                break  # não disparou no dia seguinte: ordem cancelada
            entry = max(o[n], trig) if bull else min(o[n], trig)
            stop = fix_risk(entry, l[t] if bull else h[t], atr[t], bull)
            if stop is None:
                break
            risk = abs(entry - stop)
            cost = cost_price(asset, entry)
            res = {}
            for name, tp in (("2R", entry + (2 if bull else -2) * risk),
                             ("máx/mín 20d", hh[t] if bull else ll[t])):
                if (tp - entry) * (1 if bull else -1) < 0.5 * risk:
                    tp = entry + (1 if bull else -1) * 0.5 * risk  # alvo dela já alcançado: mínimo 0.5R
                res[name] = run_daily(d, n, bull, entry, stop, tp, cost, same_day=True)
            if any(v is None for v in res.values()):
                break
            rows += [{"time": d.index[n], "r": r, "saida": k, "bull": bull} for k, r in res.items()]
            busy = n + 3
            break
    return rows


def eighty_twenty(d: pd.DataFrame, asset) -> list[dict]:
    rows = []
    o, h, l, c = d["open"].to_numpy(), d["high"].to_numpy(), d["low"].to_numpy(), d["close"].to_numpy()
    atr = d["atr"].to_numpy()
    busy = -1
    for t in range(30, len(d) - 1):
        if t <= busy:
            continue
        y = t - 1
        rng = h[y] - l[y]
        if rng <= 0:
            continue
        for bull in (True, False):
            if bull:
                setup = o[y] >= h[y] - 0.2 * rng and c[y] <= l[y] + 0.2 * rng
                trig = l[t] < l[y] and c[t] > l[y]
            else:
                setup = o[y] <= l[y] + 0.2 * rng and c[y] >= h[y] - 0.2 * rng
                trig = h[t] > h[y] and c[t] < h[y]
            if not (setup and trig):
                continue
            entry = c[t]
            stop = fix_risk(entry, l[t] if bull else h[t], atr[t], bull)
            if stop is None:
                break
            risk = abs(entry - stop)
            r = run_daily(d, t, bull, entry, stop, entry + (2 if bull else -2) * risk,
                          cost_price(asset, entry), same_day=False)
            if r is None:
                break
            rows.append({"time": d.index[t], "r": r, "saida": "2R", "bull": bull})
            busy = t + 2
            break
    return rows


# ------------------------------------------------------------------ 4) curva de capital
def equity_rules(trades: list[dict]) -> dict:
    """trades: dicts com entrada (time), saída (exit) e r. Devolve multiplicador por regra."""
    trades = sorted(trades, key=lambda x: x["time"])

    def apply(rule):
        out = []
        for i, x in enumerate(trades):
            closed = [y for y in trades[:i] if y["exit"] <= x["time"]]
            closed.sort(key=lambda y: y["exit"])
            eq = np.cumsum([y["r"] * y["m"] for y in closed]) if closed else np.array([0.0])
            m = rule(closed, eq)
            x = {**x, "m": m}
            trades[i]["m"] = m
            out.append(x)
        return out

    def base(closed, eq):
        return 1.0

    def dd3(closed, eq):  # queda de 3R ou mais desde o topo -> metade até fazer topo novo
        return 0.5 if (np.max(np.r_[0, eq]) - eq[-1]) >= 3 else 1.0

    def ma10(closed, eq):  # curva abaixo da própria média dos últimos 10 trades -> metade
        return 0.5 if len(eq) >= 10 and eq[-1] < eq[-10:].mean() else 1.0

    def loss3(closed, eq):  # 3 perdas seguidas -> metade até a próxima vitória
        k = 0
        for y in reversed(closed):
            if y["r"] < 0:
                k += 1
            else:
                break
        return 0.5 if k >= 3 else 1.0

    res = {}
    for name, rule in (("como é hoje (risco fixo)", base), ("metade após queda ≥ 3R do topo", dd3),
                       ("metade abaixo da média de 10 trades", ma10), ("metade após 3 perdas seguidas", loss3)):
        for x in trades:
            x["m"] = 1.0
        res[name] = apply(rule)
    return res


def curve_stats(rows: list[dict]) -> dict:
    rows = sorted(rows, key=lambda x: x["exit"])
    eq = np.cumsum([x["r"] * x["m"] for x in rows]) if rows else np.array([0.0])
    dd = float(np.max(np.maximum.accumulate(np.r_[0, eq]) - np.r_[0, eq]))
    tot = float(eq[-1]) if len(rows) else 0.0
    return {"n": len(rows), "tot": tot, "dd": dd, "ratio": tot / dd if dd else float("inf")}


# ------------------------------------------------------------------ main
def main() -> int:
    os.makedirs("results", exist_ok=True)
    md = ["# Linda Raschke — teste de 3 ideias (só pesquisa, nada no sistema)", "",
          "> Resultado passado não garante resultado futuro.", ""]

    # ---------- 2) e 3): diário, até 10 anos
    daily_rows: dict[str, dict[str, list[dict]]] = {"Holy Grail": {}, "80-20": {}}
    for a in WATCHLIST:
        if a.market not in ("forex", "crypto"):
            continue
        try:
            d = data.daily(a, 3700).dropna(subset=["open", "high", "low", "close"])
            d = indicators(d)
            mk = "Forex" if a.market == "forex" else "Cripto"
            daily_rows["Holy Grail"].setdefault(mk, []).extend(holy_grail(d, a))
            daily_rows["80-20"].setdefault(mk, []).extend(eighty_twenty(d, a))
            print("ok diário", a.name, len(d), flush=True)
        except Exception:  # noqa: BLE001
            traceback.print_exc()

    last = max(x["time"] for g in daily_rows.values() for rs in g.values() for x in rs)
    y2, y1 = last - pd.Timedelta(days=365), last - pd.Timedelta(days=730)
    md += [f"## 2) Holy Grail e 3) 80-20 — gráfico diário",
           f"1º ano (treino): {y1:%Y-%m-%d} a {y2:%Y-%m-%d}; 2º ano (prova): até {last:%Y-%m-%d}. "
           f"Passa = forex com ≥ {MIN_N} trades e média ≥ +{MIN_AVG}R nos DOIS anos.", "",
           "| Estratégia | Mercado | Saída | Trades 2 anos | Acerto | 1º ano | 2º ano | Anos antigos (extra) | Passou? |",
           "|---|---|---|---|---|---|---|---|---|"]
    verdict = []
    for strat, g in daily_rows.items():
        for mk, rows in g.items():
            for saida in sorted({x["saida"] for x in rows}):
                for lado, sel in (("todos", None), ("só compra", True), ("só venda", False)):
                    rs = [x for x in rows if x["saida"] == saida and (sel is None or x["bull"] == sel)]
                    s1 = st([x for x in rs if y1 <= x["time"] < y2])
                    s2 = st([x for x in rs if x["time"] >= y2])
                    s0 = st([x for x in rs if x["time"] < y1])
                    s12 = st([x for x in rs if x["time"] >= y1])
                    ok = (mk == "Forex" and s1["n"] >= MIN_N and s2["n"] >= MIN_N
                          and s1.get("avg", -9) >= MIN_AVG and s2.get("avg", -9) >= MIN_AVG)
                    f = lambda s: f"{s.get('avg', 0):+.2f}R ({s['n']})" if s["n"] else "–"  # noqa: E731
                    md.append(f"| {strat} | {mk} | {saida} ({lado}) | {s12['n']} | "
                              f"{s12.get('win', 0):.0f}% | {f(s1)} | {f(s2)} | {f(s0)} | "
                              f"{'✅' if ok else ('–' if mk != 'Forex' else '❌')} |")
                    if ok:
                        verdict.append((min(s1["avg"], s2["avg"]), f"{strat} {saida} ({lado})"))
    md += ["", "Aprovados (forex): " + (", ".join(f"{n} [pior ano {v:+.2f}R]" for v, n in
                                                  sorted(verdict, reverse=True)) or "nenhum"), ""]

    # ---------- 4) curva de capital nos nossos trades ALTA
    trades = []
    for a in WATCHLIST:
        if a.market not in ("forex", "eu_stock", "crypto"):
            continue
        try:
            eng = Engine(data.resample_4h(data.hourly(a, 728), a), data.daily(a, 1100), a.tz)
            busy = -1
            for t in range(60, eng.n):
                if t <= busy:
                    continue
                if a.market == "crypto":
                    idea = donchian_idea(eng, t)
                    if not idea or not donchian_alta(eng, t, idea):
                        continue
                else:
                    idea = sweep_idea(eng, t)
                    if not idea:
                        continue
                tr = Trade(a.name, a.market, t, eng.df.index[t], idea.direction, idea.entry, idea.stop, idea.tp1)
                res = simulate(eng, tr, cost_price(a, idea.entry))
                if res is None:
                    break
                trades.append({"time": tr.time.tz_convert("UTC"), "exit": eng.df.index[res[1]].tz_convert("UTC"),
                               "r": res[0], "m": 1.0, "fx": a.market == "forex"})
                busy = res[1]
            print("ok 4h", a.name, flush=True)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
    times = sorted(x["time"] for x in trades)
    split = times[0] + (times[-1] - times[0]) / 2
    md += ["## 4) Regra da curva de capital (reduzir o risco à metade na queda)",
           f"Nossos trades ALTA de 2 anos (sem limite de vagas). Corte treino/prova: {split:%Y-%m-%d}. "
           "Passa = melhora 'ganho ÷ pior queda' nos DOIS anos e não perde mais de 20% do ganho.", ""]
    for grp, sel in (("Todos os ALTA", lambda x: True), ("Só forex", lambda x: x["fx"])):
        base_rows = [dict(x) for x in trades if sel(x)]
        rules = equity_rules(base_rows)
        md += [f"### {grp}", "", "| Regra | Ganho 2 anos | Pior queda | Ganho÷queda | 1º ano (ganho/queda) | "
               "2º ano (ganho/queda) | Passou? |", "|---|---|---|---|---|---|---|"]
        b = {k: curve_stats([x for x in rules["como é hoje (risco fixo)"] if f(x)])
             for k, f in (("all", lambda x: True), ("y1", lambda x: x["time"] < split), ("y2", lambda x: x["time"] >= split))}
        for name, rows in rules.items():
            s = {k: curve_stats([x for x in rows if f(x)])
                 for k, f in (("all", lambda x: True), ("y1", lambda x: x["time"] < split), ("y2", lambda x: x["time"] >= split))}
            ok = (name != "como é hoje (risco fixo)" and s["y1"]["ratio"] > b["y1"]["ratio"]
                  and s["y2"]["ratio"] > b["y2"]["ratio"] and s["all"]["tot"] >= 0.8 * b["all"]["tot"])
            g = lambda z: f"{z['tot']:+.1f}R / {z['dd']:.1f}R"  # noqa: E731
            md.append(f"| {name} | {s['all']['tot']:+.1f}R ({s['all']['n']}) | {s['all']['dd']:.1f}R | "
                      f"{s['all']['ratio']:.2f} | {g(s['y1'])} | {g(s['y2'])} | "
                      f"{'–' if name.startswith('como') else ('✅' if ok else '❌')} |")
        md.append("")

    with open("results/raschke_research.md", "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
