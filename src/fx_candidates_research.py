"""Pesquisa (21/12/2026): dá para incluir mais pares de forex (ex.: GBP/AUD do Alex G)?

Só pesquisa: nada no sistema muda. Mesmo modelo do sistema (Varrida = ALTA; Varrida + PD+SESS = MUITO ALTA),
com custo maior para os pares cruzados (spread típico de corretora, em pips, ida e volta).
Regra fixada ANTES de ver o resultado — um par passa se:
 (a) dados do sistema (Yahoo, ~2 anos): ALTA com média ≥ +0.15R no 1º ano (treino) E no 2º ano (prova),
     com pelo menos 8 trades em cada; e
 (b) ~10 anos (Dukascopy): ALTA com média ≥ +0.05R e pelo menos 60 trades.
Referência dos 7 pares atuais: Yahoo 2 anos +0.35R; Dukascopy 10 anos −0.07R.
Resultado passado não garante resultado futuro.
"""

from __future__ import annotations

import os
import sys
import traceback

import pandas as pd

import data
import longdata
import model_stats
from config import _fx
from research import st
from strategy import Engine

# spread ida e volta em pips (estimativa conservadora para conta de varejo)
CANDIDATES = {"GBPAUD": 2.8, "GBPJPY": 2.5, "EURJPY": 1.8, "EURGBP": 1.5, "AUDJPY": 1.8,
              "NZDUSD": 1.5, "EURAUD": 2.2, "GBPCHF": 2.5, "CADJPY": 2.2, "AUDNZD": 2.5}


def run(a, h1, dl) -> dict:
    return model_stats.trades_for(Engine(data.resample_4h(h1, a), dl, a.tz), a)


def main() -> int:
    os.makedirs("results", exist_ok=True)
    md = ["# Novos pares de forex — passam no teste? (ALTA = Varrida)", "",
          "> Só pesquisa — nada no sistema mudou. Resultado passado não garante resultado futuro.", "",
          "Regra: Yahoo 2 anos ≥ +0.15R no treino e na prova (≥ 8 trades cada) E Dukascopy 10 anos ≥ +0.05R (≥ 60 trades).",
          "Referência dos 7 pares atuais: Yahoo +0.35R · 10 anos −0.07R.", "",
          "| Par | Spread | Yahoo treino | Yahoo prova | 10 anos ALTA | Anos positivos | 10 anos MUITO ALTA | Passou? |",
          "|---|---|---|---|---|---|---|---|"]
    f = lambda s: f"{s.get('avg', 0):+.2f}R ({s['n']})" if s["n"] else "–"  # noqa: E731
    passed = []
    for pair, spread in CANDIDATES.items():
        a = _fx(pair)
        pip = 0.01 if pair.endswith("JPY") else 0.0001
        model_stats.cost_price = lambda asset, price, c=spread * pip: c  # custo do par cruzado
        try:
            dl = data.daily(a, 4200)
            y = data.hourly(a, 728)
            ry = run(a, y, dl)["VARRIDA"]
            mid = y.index.min() + (y.index.max() - y.index.min()) / 2
            s1 = st([x for x in ry if pd.Timestamp(x["time"]) < mid])
            s2 = st([x for x in ry if pd.Timestamp(x["time"]) >= mid])
            d = longdata.forex_hourly(a, 2016)
            rd = run(a, d, dl)
            sl, sm = st(rd["VARRIDA"]), st(rd["VARRIDA_PDSESS"])
            df = pd.DataFrame(rd["VARRIDA"])
            years = df.groupby(pd.to_datetime(df["time"], utc=True).dt.year)["r"].mean() if len(df) else pd.Series()
            pos = f"{int((years > 0).sum())} de {len(years)}"
            ok = (s1["n"] >= 8 and s2["n"] >= 8 and s1.get("avg", -9) >= 0.15 and s2.get("avg", -9) >= 0.15
                  and sl["n"] >= 60 and sl.get("avg", -9) >= 0.05)
            if ok:
                passed.append(a.name)
            md.append(f"| {a.name} | {spread} pips | {f(s1)} | {f(s2)} | {f(sl)} | {pos} | {f(sm)} | {'✅' if ok else '❌'} |")
            print("ok", pair, flush=True)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            md.append(f"| {a.name} | {spread} pips | erro | | | | | |")
    md += ["", "**Passaram:** " + (", ".join(passed) or "nenhum")]
    out = "\n".join(md) + "\n"
    open("results/fx_candidates.md", "w", encoding="utf-8").write(out)
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
