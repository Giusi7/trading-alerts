"""Pesquisa: substitutos para Nestlé e UBS (pausadas: SIX com atraso no TradingView grátis).

Só ações da Xetra e Euronext (mesmas bolsas de ASML, SAP, Siemens e LVMH, que já usamos).
Mesma Varrida do scanner (sweep_idea), saída no TP1, custo 0.08% ida e volta, 2 anos.

Regra fixada ANTES do resultado:
- cada ação: ≥ 8 trades, média total > 0 e nenhum dos dois anos abaixo de -0.10R;
- escolhemos as 2 melhores aprovadas (pela média do pior ano) e o PAR precisa ter
  média ≥ +0.15R e os dois anos > 0.
Resultado passado não garante resultado futuro.
"""

from __future__ import annotations

import os
import sys
import traceback

import data
from config import WATCHLIST, _eu
from models import sweep_idea
from research import Trade, cost_price, simulate, st
from strategy import Engine

CANDIDATES = [
    ("ALV.DE", "Allianz", "XETR:ALV"), ("DTE.DE", "Deutsche Telekom", "XETR:DTE"),
    ("MBG.DE", "Mercedes-Benz", "XETR:MBG"), ("BMW.DE", "BMW", "XETR:BMW"),
    ("IFX.DE", "Infineon", "XETR:IFX"), ("BAS.DE", "BASF", "XETR:BAS"),
    ("DBK.DE", "Deutsche Bank", "XETR:DBK"), ("AIR.PA", "Airbus", "EURONEXT:AIR"),
    ("TTE.PA", "TotalEnergies", "EURONEXT:TTE"), ("SU.PA", "Schneider Electric", "EURONEXT:SU"),
    ("OR.PA", "L'Oréal", "EURONEXT:OR"), ("SAN.PA", "Sanofi", "EURONEXT:SAN"),
    ("BNP.PA", "BNP Paribas", "EURONEXT:BNP"), ("INGA.AS", "ING", "EURONEXT:INGA"),
    ("ADYEN.AS", "Adyen", "EURONEXT:ADYEN"), ("SHELL.AS", "Shell", "EURONEXT:SHELL"),
]
CURRENT = [a for a in WATCHLIST if a.market == "eu_stock"]


def varrida(asset) -> list[dict]:
    eng = Engine(data.resample_4h(data.hourly(asset, 728), asset), data.daily(asset, 1100), asset.tz)
    rows, busy = [], -1
    for t in range(60, eng.n):
        if t <= busy:
            continue
        idea = sweep_idea(eng, t)
        if not idea:
            continue
        tr = Trade(asset.name, asset.market, t, eng.df.index[t], idea.direction, idea.entry, idea.stop, idea.tp1)
        res = simulate(eng, tr, cost_price(asset, idea.entry))
        if res is None:
            break
        rows.append({"asset": asset.name, "time": tr.time, "r": res[0]})
        busy = res[1]
    return rows


def main() -> int:
    os.makedirs("results", exist_ok=True)
    per: dict[str, list[dict]] = {}
    tv: dict[str, str] = {}
    for a in CURRENT + [_eu(s, n, "EUR", t) for s, n, t in CANDIDATES]:
        try:
            per[a.name] = varrida(a)
            tv[a.name] = a.tradingview
            print("ok", a.name, len(per[a.name]), flush=True)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
    times = sorted(x["time"] for rs in per.values() for x in rs)
    split = times[0] + (times[-1] - times[0]) / 2

    def summ(rs):
        s, s1, s2 = st(rs), st([x for x in rs if x["time"] < split]), st([x for x in rs if x["time"] >= split])
        return {"n": s["n"], "win": s.get("win", 0), "avg": s.get("avg", 0), "tot": s.get("tot", 0),
                "a1": s1.get("avg", 0), "n1": s1["n"], "a2": s2.get("avg", 0), "n2": s2["n"]}

    line = lambda n, s, ok="": (f"| {n} | {tv.get(n, '')} | {s['n']} | {s['win']:.0f}% | {s['avg']:+.2f}R | "  # noqa: E731
                                f"{s['tot']:+.1f}R | {s['a1']:+.2f}R ({s['n1']}) | {s['a2']:+.2f}R ({s['n2']}) | {ok} |")
    head = ["| Ação | TradingView | Trades | Acerto | Média | Total | 1º ano | 2º ano | Aprovada? |",
            "|---|---|---|---|---|---|---|---|---|"]
    md = ["# Substitutos para Nestlé e UBS — Varrida, 2 anos", "",
          f"Corte treino/prova: {split:%Y-%m-%d}. Ação aprovada = ≥ 8 trades, média > 0 e nenhum ano < -0.10R. "
          "As 2 melhores aprovadas precisam, juntas, de média ≥ +0.15R e os dois anos > 0.", "",
          "> Resultado passado não garante resultado futuro.", "", "## Ações atuais (referência)", "", *head]
    md += [line(a.name, summ(per[a.name])) for a in CURRENT if a.name in per]
    cand = []
    for _, n, _ in CANDIDATES:
        if n not in per:
            continue
        s = summ(per[n])
        ok = s["n"] >= 8 and s["avg"] > 0 and min(s["a1"], s["a2"]) >= -0.10
        cand.append((n, s, bool(ok)))
    cand.sort(key=lambda x: (-x[2], -min(x[1]["a1"], x[1]["a2"])))
    md += ["", "## Candidatas", "", *head, *[line(n, s, "✅" if ok else "❌") for n, s, ok in cand]]
    top = [n for n, s, ok in cand if ok][:2]
    if top:
        s = summ([x for n in top for x in per[n]])
        passed = s["avg"] >= 0.15 and s["a1"] > 0 and s["a2"] > 0
        md += ["", f"## Escolhidas: {' + '.join(top)}", "", *head[:2], line(" + ".join(top), s),
               "", f"**Resultado: {'PASSOU ✅' if passed else 'NÃO PASSOU ❌'}**"]
    else:
        md += ["", "**Nenhuma candidata aprovada.**"]
    with open("results/eu_stocks_research.md", "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
