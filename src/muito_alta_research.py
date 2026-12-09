"""Pesquisa: existe um subconjunto dos sinais ALTA que merece MUITO ALTA? (2 anos, treino/prova)

Mesmos sinais ALTA que o scanner manda hoje, com as mesmas saídas do sistema:
- Forex e ações Europa: Varrida de liquidez (saída no TP1 da zona, como no model_stats);
- Cripto: Donchian VENDA não esticada (alvo 2R).
Aqui só se pergunta: QUAIS desses ALTA são bem melhores que os outros?

Regra MUITO ALTA (fixada ANTES de ver o resultado, mais dura que a de ALTA):
- ≥ 40 trades no total e ≥ 15 em CADA ano;
- média ≥ +0.45R em CADA ano (treino E prova) e ≥ +0.15R acima da média do grupo ALTA em cada ano.
Muitos filtros testados = risco de achar um por sorte; por isso a exigência nos DOIS anos.
Resultado passado não garante resultado futuro.
"""

from __future__ import annotations

import itertools
import json
import os
import sys
import traceback

import numpy as np
import pandas as pd

import data
from config import WATCHLIST
from crypto_alta_research import features as crypto_features
from models import donchian_alta, donchian_idea, is_displacement, pd_sess_confluence, sweep_idea
from research import Trade, cost_price, simulate, st
from strategy import Engine

MIN_N, MIN_N_HALF, MIN_AVG, MIN_GAIN = 40, 15, 0.45, 0.15


def fx_features(eng: Engine, t: int, idea) -> dict:
    bull = idea.direction == "BUY"
    pd_ok, sess = pd_sess_confluence(eng, t, bull)
    c, a = eng.c, eng.atr
    cs = pd.Series(c[: t + 1])
    ema20 = cs.ewm(span=20, adjust=False).mean().iloc[-1]
    ema50 = cs.ewm(span=50, adjust=False).mean().iloc[-1]
    ema50_old = cs.iloc[:-30].ewm(span=50, adjust=False).mean().iloc[-1] if t > 80 else np.nan
    sign = 1 if bull else -1
    return {
        "pd_sess": pd_ok and sess,
        "premium_discount": pd_ok,
        "sessao_londres_ny": sess,
        "candle_forte": is_displacement(eng, t, bull, 0.8),
        "alvo_longe_rr3": idea.rr1 >= 3,
        "tendencia_forte": not np.isnan(ema50_old) and (ema50 - ema50_old) * sign / a[t] > 2,
        "perto_da_media": abs(c[t] - ema20) / a[t] < 1.0,
        "compra": bull,
        "venda": not bull,
    }


def main() -> int:
    os.makedirs("results", exist_ok=True)
    groups: dict[str, list[dict]] = {"Forex": [], "Ações Europa": [], "Cripto ALTA": []}
    cryptos = sorted([a for a in WATCHLIST if a.market == "crypto"], key=lambda a: a.name != "BTC/USD")
    others = [a for a in WATCHLIST if a.market in ("forex", "eu_stock")]
    btc_trend: dict = {}
    for a in [*others, *cryptos]:
        try:
            eng = Engine(data.resample_4h(data.hourly(a, 728), a), data.daily(a, 1100), a.tz)
            if a.name == "BTC/USD":
                btc_trend = {ix: eng.daily_at(i) for i, ix in enumerate(eng.df.index)}
            busy = -1
            for t in range(60, eng.n):
                if t <= busy:
                    continue
                if a.market == "crypto":
                    idea = donchian_idea(eng, t)
                    if not idea or not donchian_alta(eng, t, idea):
                        continue
                    f = crypto_features(eng, t, False, a, btc_trend)
                    f.pop("venda", None)
                    f.pop("compra", None)
                    f["muito_perto_da_media"] = (
                        (pd.Series(eng.c[: t + 1]).ewm(span=20, adjust=False).mean().iloc[-1] - eng.c[t])
                        / eng.atr[t] < 1.0)
                    g = "Cripto ALTA"
                else:
                    idea = sweep_idea(eng, t)
                    if not idea:
                        continue
                    f = fx_features(eng, t, idea)
                    g = "Forex" if a.market == "forex" else "Ações Europa"
                tr = Trade(a.name, a.market, t, eng.df.index[t], idea.direction, idea.entry, idea.stop, idea.tp1)
                res = simulate(eng, tr, cost_price(a, idea.entry))
                if res is None:
                    break
                groups[g].append({"time": tr.time, "r": res[0], **f})
                busy = res[1]
            print("ok", a.name, flush=True)
        except Exception:  # noqa: BLE001
            traceback.print_exc()

    times = sorted(x["time"] for rs in groups.values() for x in rs)
    split = times[0] + (times[-1] - times[0]) / 2
    md = ["# MUITO ALTA — os melhores entre os ALTA (2 anos)", "",
          f"Corte treino/prova: {split:%Y-%m-%d}. MUITO ALTA = ≥{MIN_N} trades, ≥{MIN_N_HALF} em cada ano, "
          f"média ≥ +{MIN_AVG}R em CADA ano e ≥ +{MIN_GAIN}R acima do grupo ALTA em cada ano.", "",
          "> Resultado passado não garante resultado futuro.", ""]
    out = {}
    for g, rows in groups.items():
        if not rows:
            continue
        def ev(name, sel):
            s, s1, s2 = st(sel), st([x for x in sel if x["time"] < split]), st([x for x in sel if x["time"] >= split])
            return {"filtro": name, "n": s["n"], "win": s.get("win", 0), "avg": s.get("avg", 0),
                    "n1": s1["n"], "avg1": s1.get("avg", 0), "n2": s2["n"], "avg2": s2.get("avg", 0)}
        base = ev("(todos os ALTA)", rows)
        keys = [k for k in rows[0] if k not in ("time", "r")]
        res = [ev(k, [x for x in rows if x[k]]) for k in keys]
        res += [ev(f"{k1} + {k2}", [x for x in rows if x[k1] and x[k2]])
                for k1, k2 in itertools.combinations(keys, 2) if {k1, k2} != {"compra", "venda"}]
        ok = [r for r in res if r["n"] >= MIN_N and r["n1"] >= MIN_N_HALF and r["n2"] >= MIN_N_HALF
              and min(r["avg1"], r["avg2"]) >= MIN_AVG
              and r["avg1"] >= base["avg1"] + MIN_GAIN and r["avg2"] >= base["avg2"] + MIN_GAIN]
        ok.sort(key=lambda r: (-min(r["avg1"], r["avg2"]), -r["n"]))
        line = lambda r: (f"| {r['filtro']} | {r['n']} | {r['win']:.0f}% | {r['avg']:+.2f}R | "  # noqa: E731
                          f"{r['avg1']:+.2f}R ({r['n1']}) | {r['avg2']:+.2f}R ({r['n2']}) |")
        head = ["| Filtro | Trades | Acerto | Média | 1º ano | 2º ano |", "|---|---|---|---|---|---|"]
        best = sorted([r for r in res if r["n"] >= 20], key=lambda r: -min(r["avg1"], r["avg2"]))[:8]
        md += [f"## {g} — aprovados MUITO ALTA: {len(ok)} de {len(res)} testados", "", *head, line(base),
               *map(line, ok), "", "Melhores pelo pior ano (≥ 20 trades), aprovados ou não:", "", *head,
               *map(line, best), ""]
        out[g] = {"base": base, "approved": ok, "best": best}
    with open("results/muito_alta.md", "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    with open("results/muito_alta.json", "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1, ensure_ascii=False, default=float)
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
