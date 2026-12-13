"""Pesquisa: ING Groep ADR (NYSE:ING, em USD, horário de Nova York) com a Varrida.

O usuário só tem dados sem atraso da ADR (a INGA de Amsterdã vem com atraso).
Mesma regra fixada para os substitutos da Nestlé/UBS: ≥ 8 trades, média > 0, nenhum ano < -0.10R;
e junto com a BNP Paribas: média ≥ +0.15R e os dois anos > 0. Custo 0.08% (conservador).
Resultado passado não garante resultado futuro.
"""

from __future__ import annotations

import dataclasses
import os
import sys

from config import _eu, _us
from eu_stocks_research import varrida
from research import st

adr = dataclasses.replace(_us("ING", "ING Groep ADR"), market="eu_stock")  # custo de ação Europa
bnp = _eu("BNP.PA", "BNP Paribas", "EUR", "EURONEXT:BNP")


def main() -> int:
    os.makedirs("results", exist_ok=True)
    rows = {"ING Groep ADR": varrida(adr), "BNP Paribas": varrida(bnp)}
    times = sorted(x["time"] for rs in rows.values() for x in rs)
    split = times[0] + (times[-1] - times[0]) / 2
    md = ["# ING Groep ADR (NYSE:ING) — Varrida, 2 anos", "", f"Corte: {split:%Y-%m-%d}", "",
          "| | Trades | Acerto | Média | Total | 1º ano | 2º ano |", "|---|---|---|---|---|---|---|"]
    res = {}
    for name, rs in [*rows.items(), ("BNP + ING ADR", [x for v in rows.values() for x in v])]:
        s, s1, s2 = st(rs), st([x for x in rs if x["time"] < split]), st([x for x in rs if x["time"] >= split])
        res[name] = (s, s1, s2)
        md.append(f"| {name} | {s['n']} | {s.get('win', 0):.0f}% | {s.get('avg', 0):+.2f}R | {s.get('tot', 0):+.1f}R | "
                  f"{s1.get('avg', 0):+.2f}R ({s1['n']}) | {s2.get('avg', 0):+.2f}R ({s2['n']}) |")
    s, s1, s2 = res["ING Groep ADR"]
    ok1 = s["n"] >= 8 and s.get("avg", 0) > 0 and min(s1.get("avg", -9), s2.get("avg", -9)) >= -0.10
    s, s1, s2 = res["BNP + ING ADR"]
    ok2 = s.get("avg", 0) >= 0.15 and s1.get("avg", -9) > 0 and s2.get("avg", -9) > 0
    md += ["", f"**ING ADR sozinha: {'aprovada ✅' if ok1 else 'reprovada ❌'} — com a BNP: "
               f"{'passou ✅' if ok2 else 'não passou ❌'}**"]
    with open("results/ing_adr_research.md", "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
