"""Pesquisa (17/12/2026): quais das 64 criptos são boas para a cripto ALTA e quais são "armadilha"?

Mesmo sinal do sistema: Donchian VENDA não esticada (donchian_alta), stop 2 ATR, alvo 2R, custos.
Regras fixadas ANTES de ver o resultado (para não escolher moeda boa por sorte):
A) "Boas no treino": no 1º ano, ≥ 5 trades e média ≥ +0.30R. Passa se, no 2º ano, o grupo tiver
   ≥ 40 trades, média ≥ +0.15R e ≥ +0.10R acima das outras moedas.
B) "Sem armadilha": moedas com MENOS saltos de alta (candle de 1h que sobe ≥ 8% acima do fechamento
   anterior) no 1º ano — tira o quarto das moedas com mais saltos. Mesma regra de aprovação no 2º ano.
C) "Mais negociadas": as 25 da lista principal (não as "de fim de semana"). Mesma regra.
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
from models import donchian_alta, donchian_idea
from research import Trade, cost_price, simulate, st
from strategy import Engine

SPIKE = 0.08


def main() -> int:
    os.makedirs("results", exist_ok=True)
    cryptos = [a for a in WATCHLIST if a.market == "crypto"]
    rows, spikes = [], []
    for a in cryptos:
        try:
            h1 = data.hourly(a, 728)
            jump = h1["high"] / h1["close"].shift(1) - 1
            for ts in h1.index[(jump >= SPIKE).to_numpy()]:
                spikes.append({"coin": a.name, "time": pd.Timestamp(ts).tz_convert(None)})
            eng = Engine(data.resample_4h(h1, a), data.daily(a, 1100), a.tz)
            busy = -1
            for t in range(60, eng.n):
                if t <= busy:
                    continue
                idea = donchian_idea(eng, t)
                if not idea or idea.direction != "SELL" or not donchian_alta(eng, t, idea):
                    continue
                tr = Trade(a.name, a.market, t, eng.df.index[t], idea.direction, idea.entry, idea.stop, idea.tp1)
                res = simulate(eng, tr, cost_price(a, idea.entry))
                if res is None:
                    break
                rows.append({"coin": a.name, "main25": not a.weekend_only,
                             "time": pd.Timestamp(tr.time).tz_convert(None), "r": res[0]})
                busy = res[1]
            print("ok", a.name, flush=True)
        except Exception:  # noqa: BLE001
            traceback.print_exc()

    df = pd.DataFrame(rows)
    sp = pd.DataFrame(spikes) if spikes else pd.DataFrame(columns=["coin", "time"])
    split = df["time"].min() + (df["time"].max() - df["time"].min()) / 2
    y1, y2 = df[df["time"] < split], df[df["time"] >= split]
    f = lambda s: f"{s.get('avg', 0):+.2f}R" if s["n"] else "–"  # noqa: E731

    # tabela por moeda
    per = []
    for coin, sub in df.groupby("coin"):
        s, s1, s2 = st(sub.to_dict("records")), st(y1[y1.coin == coin].to_dict("records")), \
            st(y2[y2.coin == coin].to_dict("records"))
        n_sp1 = int(((sp.coin == coin) & (sp.time < split)).sum())
        n_sp2 = int(((sp.coin == coin) & (sp.time >= split)).sum())
        per.append({"coin": coin, "n": s["n"], "win": s.get("win", 0), "avg": s.get("avg", 0),
                    "tot": s.get("tot", 0), "n1": s1["n"], "a1": s1.get("avg", np.nan), "n2": s2["n"],
                    "a2": s2.get("avg", np.nan), "sp1": n_sp1, "sp2": n_sp2})
    per = pd.DataFrame(per).sort_values("tot", ascending=False)

    md = ["# Cripto ALTA moeda por moeda — boas, ruins e armadilhas (2 anos)", "",
          f"Corte treino/prova: {split:%Y-%m-%d}. Salto = candle de 1h com máxima ≥ {SPIKE:.0%} acima do fechamento anterior.",
          "", "> Resultado passado não garante resultado futuro.", ""]

    def rule(name, good_coins):
        g2 = y2[y2.coin.isin(good_coins)]
        r2 = y2[~y2.coin.isin(good_coins)]
        g1 = y1[y1.coin.isin(good_coins)]
        sg1, sg2, sr2 = st(g1.to_dict("records")), st(g2.to_dict("records")), st(r2.to_dict("records"))
        ok = sg2["n"] >= 40 and sg2.get("avg", -9) >= 0.15 and sg2.get("avg", -9) >= sr2.get("avg", 0) + 0.10
        return ok, (f"| {name} | {len(good_coins)} | {f(sg1)} ({sg1['n']}) | {f(sg2)} ({sg2['n']}) | "
                    f"{f(sr2)} ({sr2['n']}) | {'✅' if ok else '❌'} |")

    s_all1, s_all2 = st(y1.to_dict("records")), st(y2.to_dict("records"))
    md += ["## Regras escolhidas no 1º ano e conferidas no 2º", "",
           f"Todas as moedas: 1º ano {f(s_all1)} ({s_all1['n']}), 2º ano {f(s_all2)} ({s_all2['n']})", "",
           "| Regra | Moedas | 1º ano (grupo) | 2º ano (grupo) | 2º ano (as outras) | Passou? |",
           "|---|---|---|---|---|---|"]
    good_a = per[(per.n1 >= 5) & (per.a1 >= 0.30)].coin.tolist()
    sp_cut = per.sp1.quantile(0.75)
    good_b = per[per.sp1 < sp_cut].coin.tolist() if sp_cut > 0 else per[per.sp1 == 0].coin.tolist()
    good_c = df[df.main25].coin.unique().tolist()
    passed = []
    for name, coins in (("A) boas no treino (≥5 trades, ≥ +0.30R no 1º ano)", good_a),
                        (f"B) sem armadilha (menos de {sp_cut:.0f} saltos no 1º ano)", good_b),
                        ("C) as 25 mais negociadas", good_c),
                        ("A + B", sorted(set(good_a) & set(good_b))),
                        ("A + C", sorted(set(good_a) & set(good_c)))):
        ok, ln = rule(name, coins)
        md.append(ln)
        if ok:
            passed.append((name, coins))
    md += ["", "**Aprovadas:** " + (", ".join(n for n, _ in passed) or "nenhuma regra"), ""]
    for name, coins in passed:
        md += [f"- {name}: {', '.join(sorted(coins))}"]

    # saltos x resultado
    md += ["", "## Saltos (armadilhas) x resultado", "",
           "| Grupo de moedas (por saltos no 1º ano) | Moedas | Resultado no 2º ano |", "|---|---|---|"]
    q = per.sp1.rank(method="first", pct=True)
    for lo, hi, nm in ((0, .25, "menos saltos (1º quarto)"), (.25, .5, "2º quarto"), (.5, .75, "3º quarto"),
                       (.75, 1.01, "MAIS saltos (4º quarto)")):
        coins = per[(q > lo) & (q <= hi)].coin.tolist()
        s = st(y2[y2.coin.isin(coins)].to_dict("records"))
        md.append(f"| {nm} | {len(coins)} | {f(s)} ({s['n']}) |")

    md += ["", "## Moeda por moeda (ordenado pelo total)", "",
           "| Moeda | Trades | Acerto | Média | Total | 1º ano | 2º ano | Saltos 1º/2º ano |",
           "|---|---|---|---|---|---|---|---|"]
    for _, r in per.iterrows():
        a1 = f"{r.a1:+.2f}R ({r.n1})" if r.n1 else "–"
        a2 = f"{r.a2:+.2f}R ({r.n2})" if r.n2 else "–"
        md.append(f"| {r.coin} | {r.n} | {r.win:.0f}% | {r.avg:+.2f}R | {r.tot:+.1f}R | {a1} | {a2} | {r.sp1}/{r.sp2} |")
    out = "\n".join(md) + "\n"
    with open("results/crypto_coins.md", "w", encoding="utf-8") as fh:
        fh.write(out)
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
