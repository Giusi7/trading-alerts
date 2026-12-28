"""Pesquisa (28/12/2026): dá para melhorar a SAÍDA dos sinais de forex ALTA (Varrida)?

Só pesquisa: nada no sistema muda. Mesmos sinais (entrada e stop do sistema), só muda a saída:
  - SISTEMA: TP original do sistema
  - TP fixo em 1,0R / 1,3R / 1,5R / 2,0R
  - BE 1R: stop vai para a entrada quando o preço chega a +1R (TP original)
  - BE METADE: stop vai para a entrada quando o preço chega na metade do caminho até o TP
O stop para a entrada só vale a partir do candle seguinte (não sabemos a ordem dentro do candle).
Custos: os mesmos do sistema (research.cost_price). Dados: Dukascopy 1h, 2016-2026, 7 pares.
Regra fixada ANTES: uma variante ganha do SISTEMA se a média for >= SISTEMA + 0,05R no treino
(2016-2020) E no teste (2021+). Resultado passado não garante resultado futuro.
"""

from __future__ import annotations

import sys
import traceback

import numpy as np
import pandas as pd

import data
import longdata
from config import WATCHLIST
from models import sweep_idea
from research import MAX_HOLD, cost_price
from strategy import Engine

SPLIT = pd.Timestamp("2021-01-01", tz="UTC")


def sim(eng, t, bull, entry, stop, tp, be_at, cost):
    """Retorna (r, índice de saída) ou None se ainda aberto."""
    h, l, c = eng.h, eng.l, eng.c
    risk = abs(entry - stop)
    cur_stop, be_on = stop, False
    end = min(eng.n, t + 1 + MAX_HOLD)
    for j in range(t + 1, end):
        if (l[j] <= cur_stop) if bull else (h[j] >= cur_stop):
            r = 0.0 if be_on else -1.0
            return r - cost / risk, j
        if (h[j] >= tp) if bull else (l[j] <= tp):
            return abs(tp - entry) / risk - cost / risk, j
        if be_at is not None and not be_on:
            if (h[j] >= be_at) if bull else (l[j] <= be_at):
                be_on, cur_stop = True, entry
    if end - t - 1 < MAX_HOLD:
        return None
    last = end - 1
    r = ((c[last] - entry) if bull else (entry - c[last])) / risk
    return r - cost / risk, last


def variants(entry, stop, tp, bull):
    risk = abs(entry - stop)
    sgn = 1 if bull else -1
    v = {"SISTEMA": (tp, None)}
    for k in (1.0, 1.3, 1.5, 2.0):
        v[f"TP {k:.1f}R"] = (entry + sgn * k * risk, None)
    v["BE em +1R"] = (tp, entry + sgn * risk)
    v["BE na metade"] = (tp, entry + (tp - entry) / 2)
    return v


def streak(rs):
    best = cur = 0
    for r in rs:
        cur = cur + 1 if r < 0 else 0
        best = max(best, cur)
    return best


def main() -> int:
    rows: dict[str, list[tuple[pd.Timestamp, float]]] = {}
    rr_sys = []
    for a in [x for x in WATCHLIST if x.market == "forex"]:
        try:
            h1 = longdata.forex_hourly(a, 2016)
            eng = Engine(data.resample_4h(h1, a), data.daily(a, 4200), a.tz)
            busy = -1
            for t in range(60, eng.n):
                if t <= busy:
                    continue
                idea = sweep_idea(eng, t)
                if not idea:
                    continue
                bull = idea.direction == "BUY"
                cost = cost_price(a, idea.entry)
                when = pd.Timestamp(eng.df.index[t])
                when = when.tz_localize("UTC") if when.tzinfo is None else when.tz_convert("UTC")
                base = sim(eng, t, bull, idea.entry, idea.stop, idea.tp1, None, cost)
                if base is None:
                    break
                busy = base[1]  # mesmos sinais em todas as variantes (um trade por vez, como o sistema)
                rr_sys.append(abs(idea.tp1 - idea.entry) / abs(idea.entry - idea.stop))
                for name, (tp, be) in variants(idea.entry, idea.stop, idea.tp1, bull).items():
                    res = sim(eng, t, bull, idea.entry, idea.stop, tp, be, cost)
                    if res is not None:
                        rows.setdefault(name, []).append((when, res[0]))
            print(f"ok {a.name}", flush=True)
        except Exception:  # noqa: BLE001
            traceback.print_exc()

    def s(lst):
        if not lst:
            return "0 | – | –"
        r = np.array([x for _, x in lst])
        return f"{len(r)} | {(r > 0).mean():.0%} | {r.mean():+.2f}R"

    print("\n# Saída dos sinais de forex ALTA — dá para melhorar?\n")
    print(f"7 pares, 2016–2026 (Dukascopy). TP médio do sistema: {np.mean(rr_sys):.1f}R "
          f"(mediana {np.median(rr_sys):.1f}R).\n")
    print("Variante | Treino 2016-20 (trades, ganhos, média) | Teste 2021+ (trades, ganhos, média) | "
          "Total | Pior sequência de stops")
    base_tr = np.mean([x for w, x in rows["SISTEMA"] if w < SPLIT])
    base_te = np.mean([x for w, x in rows["SISTEMA"] if w >= SPLIT])
    winners = []
    for name, lst in rows.items():
        tr = [(w, x) for w, x in lst if w < SPLIT]
        te = [(w, x) for w, x in lst if w >= SPLIT]
        tot = sum(x for _, x in lst)
        print(f"{name} | {s(tr)} | {s(te)} | {tot:+.0f}R | {streak([x for _, x in lst])}")
        if name != "SISTEMA" and np.mean([x for _, x in tr]) >= base_tr + 0.05 \
                and np.mean([x for _, x in te]) >= base_te + 0.05:
            winners.append(name)
    print(f"\n**Ganham do sistema (regra fixada antes):** {', '.join(winners) or 'nenhuma'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
