"""Pesquisa: existe um FILTRO que transforma o Donchian de cripto (MÉDIA) em ALTA?

Mesmo Donchian que o scanner já usa (rompimento de 20 dias a favor do diário,
stop 2 ATR, alvo 2R). Aqui só se testa QUAIS desses sinais deixar passar.

Método anti-ilusão:
- Filtros definidos ANTES de ver o resultado (lista fixa abaixo), sozinhos e em pares.
- Escolha só com o 1º ano (treino). Aprovado só se o 2º ano (prova) também passar.
- Regra ALTA (mesma do sistema): n ≥ 50, média ≥ +0.15R, os dois anos > 0;
  aqui ainda mais rígido: média ≥ +0.15R no treino E na prova, n ≥ 25 em cada.
- Custos incluídos, 1 trade por moeda, stop e alvo no mesmo candle = perda.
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
from models import donchian_idea
from research import Trade, cost_price, simulate, st
from strategy import Engine

MAJORS = {"BTC/USD", "ETH/USD"}
MIN_N_HALF = 25
MIN_AVG = 0.15


def features(eng: Engine, t: int, bull: bool, asset, btc_trend: dict) -> dict:
    c, o, a = eng.c, eng.o, eng.atr
    sign = 1 if bull else -1
    cs = pd.Series(c[: t + 1])
    ema20 = cs.ewm(span=20, adjust=False).mean().iloc[-1]
    ema50 = cs.ewm(span=50, adjust=False).mean().iloc[-1]
    ema50_old = cs.iloc[:-30].ewm(span=50, adjust=False).mean().iloc[-1] if t > 80 else np.nan
    atr_pct = a[max(0, t - 180): t + 1] / c[max(0, t - 180): t + 1]
    end = eng.df["end"].iloc[t]
    btc = btc_trend.get(eng.df.index[t])
    # já houve rompimento na mesma direção nos últimos 30 candles (5 dias)?
    n = 120
    prev_break = False
    for u in range(max(n + 1, t - 30), t):
        if bull and c[u] > eng.h[u - n:u].max():
            prev_break = True
            break
        if not bull and c[u] < eng.l[u - n:u].min():
            prev_break = True
            break
    return {
        "major": asset.name in MAJORS,
        "lista_25": not asset.weekend_only,
        "btc_a_favor": btc == ("up" if bull else "down"),
        "venda": not bull,
        "compra": bull,
        "fim_de_semana": end.weekday() >= 5,
        "corpo_forte": abs(c[t] - o[t]) >= 1.0 * a[t],
        "nao_esticado": (c[t] - ema20) * sign / a[t] < 2.5,
        "tendencia_forte": not np.isnan(ema50_old) and (ema50 - ema50_old) * sign / a[t] > 2,
        "vol_baixa": atr_pct[-1] <= np.nanmedian(atr_pct),
        "primeiro_rompimento": not prev_break,
    }


def main() -> int:
    os.makedirs("results", exist_ok=True)
    cryptos = [a for a in WATCHLIST if a.market == "crypto"]
    cryptos.sort(key=lambda a: a.name != "BTC/USD")  # BTC primeiro (referência)
    btc_trend: dict = {}
    rows: list[dict] = []
    for a in cryptos:
        try:
            eng = Engine(data.resample_4h(data.hourly(a, 728), a), data.daily(a, 1100), a.tz)
            if a.name == "BTC/USD":
                btc_trend = {ix: eng.daily_at(i) for i, ix in enumerate(eng.df.index)}
            busy = -1
            for t in range(60, eng.n):
                if t <= busy:
                    continue
                idea = donchian_idea(eng, t)
                if not idea:
                    continue
                tr = Trade(a.name, a.market, t, eng.df.index[t], idea.direction,
                           idea.entry, idea.stop, idea.tp1)
                res = simulate(eng, tr, cost_price(a, idea.entry))
                if res is None:
                    break
                rows.append({"asset": a.name, "time": tr.time, "r": res[0],
                             **features(eng, t, idea.direction == "BUY", a, btc_trend)})
                busy = res[1]
            print("ok", a.name, flush=True)
        except Exception:  # noqa: BLE001
            traceback.print_exc()

    times = sorted(x["time"] for x in rows)
    split = times[0] + (times[-1] - times[0]) / 2
    keys = [k for k in rows[0] if k not in ("asset", "time", "r")]

    def evaluate(name: str, sel: list[dict]) -> dict:
        s1 = st([x for x in sel if x["time"] < split])
        s2 = st([x for x in sel if x["time"] >= split])
        s = st(sel)
        return {"filtro": name, "n": s["n"], "win": s.get("win", 0), "avg": s.get("avg", 0),
                "n1": s1["n"], "avg1": s1.get("avg", 0), "n2": s2["n"], "avg2": s2.get("avg", 0),
                "per_month": s["n"] / 24}

    res = [evaluate("(todos — Donchian atual)", rows)]
    for k in keys:
        res.append(evaluate(k, [x for x in rows if x[k]]))
    for k1, k2 in itertools.combinations(keys, 2):
        if {k1, k2} == {"venda", "compra"}:
            continue
        res.append(evaluate(f"{k1} + {k2}", [x for x in rows if x[k1] and x[k2]]))

    # escolhidos SÓ pelo treino; depois conferidos na prova
    picked = [r for r in res[1:] if r["n1"] >= MIN_N_HALF and r["avg1"] >= MIN_AVG]
    approved = [r for r in picked if r["n2"] >= MIN_N_HALF and r["avg2"] >= MIN_AVG
                and r["n"] >= 50]
    approved.sort(key=lambda r: (-min(r["avg1"], r["avg2"]), -r["n"]))

    line = lambda r: (f"| {r['filtro']} | {r['n']} | {r['per_month']:.1f} | {r['win']:.0f}% | "  # noqa: E731
                      f"{r['avg']:+.2f}R | {r['n1']} / {r['avg1']:+.2f}R | {r['n2']} / {r['avg2']:+.2f}R |")
    head = ["| Filtro | Trades | /mês | Acerto | Média | Treino (n/média) | Prova (n/média) |",
            "|---|---|---|---|---|---|---|"]
    md = ["# Cripto ALTA — filtros no Donchian", "",
          f"{len(rows)} trades, 64 criptos, 2 anos. Corte treino/prova: {split:%Y-%m-%d}.",
          f"Aprovado = treino E prova com média ≥ +{MIN_AVG}R e ≥ {MIN_N_HALF} trades cada.", "",
          "> Resultado passado não garante resultado futuro.", "",
          f"## Aprovados ({len(approved)} de {len(picked)} escolhidos no treino, {len(res) - 1} testados)",
          "", *head, line(res[0]), *map(line, approved), "",
          "## Filtros sozinhos", "", *head, *map(line, res[: len(keys) + 1]), ""]
    with open("results/crypto_alta.md", "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    with open("results/crypto_alta.json", "w", encoding="utf-8") as f:
        json.dump({"split": str(split), "approved": approved, "all": res}, f, indent=1,
                  ensure_ascii=False, default=float)
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
