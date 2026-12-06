"""Pesquisa: quais pares de forex NOVOS a Varrida de liquidez aguenta (2 anos, treino/prova).

Mesma Varrida que o scanner usa (sweep_idea), mesmas regras do backtest: entrada no
fechamento do candle 4h, saída no TP1, stop primeiro se o mesmo candle tocar os dois.
Custos mais altos que nos pares principais (cruzados têm spread maior) — conservador.

Aprovação de um par novo (para não colocar par ruim no meio dos bons):
- ≥ 8 trades, média total > 0 e nenhum dos dois anos abaixo de -0.10R;
- e o GRUPO dos aprovados precisa passar a regra ALTA do sistema
  (n ≥ 50, média ≥ +0.15R, os dois anos > 0).
Resultado passado não garante resultado futuro.
"""

from __future__ import annotations

import json
import os
import sys
import traceback

import data
from config import WATCHLIST, _fx
from models import sweep_idea
from research import Trade, simulate, st
from strategy import Engine

# par -> custo de ida e volta em pips (spread + comissão típicos de conta demo/varejo)
CANDIDATES = {
    "NZDUSD": 1.8, "EURGBP": 1.8, "EURJPY": 2.0, "GBPJPY": 3.0, "AUDJPY": 2.2,
    "CADJPY": 2.5, "CHFJPY": 3.0, "GBPCHF": 3.0, "EURAUD": 2.8, "GBPAUD": 3.5,
    "EURCAD": 2.8, "GBPCAD": 3.5, "AUDCAD": 2.5, "AUDNZD": 2.8,
}
CURRENT = [a for a in WATCHLIST if a.market == "forex"]


def varrida_trades(asset, pips: float | None = None) -> list[dict]:
    eng = Engine(data.resample_4h(data.hourly(asset, 728), asset), data.daily(asset, 1100), asset.tz)
    pip = 0.01 if asset.currency == "JPY" else 0.0001
    if pips is None:
        pips = 1.5 if asset.name == "EUR/CHF" else 1.2
    rows, busy = [], -1
    for t in range(60, eng.n):
        if t <= busy:
            continue
        idea = sweep_idea(eng, t)
        if not idea:
            continue
        tr = Trade(asset.name, "forex", t, eng.df.index[t], idea.direction, idea.entry, idea.stop, idea.tp1)
        res = simulate(eng, tr, pips * pip)
        if res is None:
            break
        rows.append({"asset": asset.name, "time": tr.time, "r": res[0]})
        busy = res[1]
    return rows


def main() -> int:
    os.makedirs("results", exist_ok=True)
    per: dict[str, list[dict]] = {}
    for a in CURRENT:
        try:
            per[a.name] = varrida_trades(a)
            print("ok (atual)", a.name, len(per[a.name]), flush=True)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
    new_names = []
    for pair, pips in CANDIDATES.items():
        a = _fx(pair)
        try:
            per[a.name] = varrida_trades(a, pips)
            new_names.append(a.name)
            print("ok (novo)", a.name, len(per[a.name]), flush=True)
        except Exception:  # noqa: BLE001
            traceback.print_exc()

    times = sorted(x["time"] for rs in per.values() for x in rs)
    split = times[0] + (times[-1] - times[0]) / 2

    def summ(rs: list[dict]) -> dict:
        s, s1, s2 = st(rs), st([x for x in rs if x["time"] < split]), st([x for x in rs if x["time"] >= split])
        return {"n": s["n"], "win": s.get("win", 0), "avg": s.get("avg", 0), "tot": s.get("tot", 0),
                "avg1": s1.get("avg", 0), "n1": s1["n"], "avg2": s2.get("avg", 0), "n2": s2["n"]}

    table = {k: summ(v) for k, v in per.items()}
    ok_pair = lambda s: s["n"] >= 8 and s["avg"] > 0 and min(s["avg1"], s["avg2"]) > -0.10  # noqa: E731
    approved = sorted([k for k in new_names if ok_pair(table[k])], key=lambda k: -table[k]["avg"])
    group = summ([x for k in approved for x in per[k]])
    group_ok = group["n"] >= 50 and group["avg"] >= 0.15 and group["avg1"] > 0 and group["avg2"] > 0
    current = summ([x for a in CURRENT for x in per.get(a.name, [])])

    line = lambda name, s: (f"| {name} | {s['n']} | {s['win']:.0f}% | {s['avg']:+.2f}R | {s['tot']:+.1f}R | "  # noqa: E731
                            f"{s['avg1']:+.2f}R ({s['n1']}) | {s['avg2']:+.2f}R ({s['n2']}) |")
    head = ["| Par | Trades | Acerto | Média | Total | 1º ano | 2º ano |", "|---|---|---|---|---|---|---|"]
    md = ["# Varrida em pares de forex novos (2 anos, custos de cruzados)", "",
          f"Corte treino/prova: {split:%Y-%m-%d}. Aprovação: ≥8 trades, média > 0, nenhum ano < -0.10R; "
          "grupo dos aprovados precisa passar a regra ALTA.", "", "> Resultado passado não garante resultado futuro.",
          "", f"## Resultado: grupo dos aprovados {'PASSOU ✅' if group_ok else 'NÃO passou ❌'}", "", *head,
          line("**7 pares atuais**", current), line("**Novos aprovados (grupo)**", group), "",
          f"Aprovados ({len(approved)}): {', '.join(approved) or 'nenhum'}", "",
          "## Cada par novo", "", *head, *[line(k + (" ✅" if k in approved else ""), table[k]) for k in new_names],
          "", "## Pares atuais (referência)", "", *head, *[line(a.name, table[a.name]) for a in CURRENT if a.name in table], ""]
    with open("results/forex_pairs.md", "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    with open("results/forex_pairs.json", "w", encoding="utf-8") as f:
        json.dump({"approved": approved, "group_ok": group_ok, "group": group, "table": table}, f,
                  indent=1, ensure_ascii=False, default=float)
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
