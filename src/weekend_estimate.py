"""Quantos sinais/e-mails chegam por fim de semana? Simulação dos últimos ~2 anos
com as regras ATUAIS do scanner (64 criptos sáb/dom, bloqueio noturno, Varrida
cripto BAIXA, Varrida ampla desligada em cripto, Donchian 1 por vez por moeda,
no máximo 3 e-mails de Donchian por rodada)."""

from __future__ import annotations

import json
import os
import sys
import traceback
from collections import defaultdict

import numpy as np
import pandas as pd

import data
from config import TZ_LOCAL, WATCHLIST
from models import donchian_idea, sweep_idea
from scanner import MAX_DONCHIAN_EMAILS, MAX_EMAILS_PER_RUN, confidence
from strategy import Engine

STATS = json.load(open(os.path.join(os.path.dirname(__file__), "model_stats.json"), encoding="utf-8"))


def main() -> int:
    os.makedirs("results", exist_ok=True)
    runs: dict[pd.Timestamp, dict] = defaultdict(lambda: {"varrida": [], "donchian": []})
    v_ok = confidence(STATS["VARRIDA"]["crypto"]) is not None
    for a in WATCHLIST:
        if a.market != "crypto":
            continue
        try:
            df = data.resample_4h(data.hourly(a, 728), a)
            eng = Engine(df, data.daily(a, 1100), a.tz)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            continue
        ends = df["end"].dt.tz_convert(TZ_LOCAL)
        open_tr = None  # Donchian aberto (1 por vez)
        for t in range(130, eng.n):
            loc = ends.iloc[t]
            # resolve o Donchian aberto (vale todos os dias, igual ao live que guarda na memória)
            if open_tr is not None:
                d, stop, tp1, t0 = open_tr
                hit = (eng.l[t] <= stop or eng.h[t] >= tp1) if d == "BUY" else (eng.h[t] >= stop or eng.l[t] <= tp1)
                if hit or t - t0 >= 90:
                    open_tr = None
            weekend = loc.weekday() >= 5
            if not weekend and a.weekend_only:
                continue
            if not weekend:
                # dias úteis: só acompanha o Donchian das 25 moedas para a memória ficar igual ao live
                if not a.weekend_only and open_tr is None:
                    i = donchian_idea(eng, t)
                    if i and loc.hour != 1:
                        open_tr = (i.direction, i.stop, i.tp1, t)
                continue
            if loc.hour == 1:  # candle das 01:00 cai no bloqueio noturno
                continue
            key = df["end"].iloc[t]  # UTC (evita erro na troca de horário de verão)
            if v_ok and sweep_idea(eng, t):
                runs[key]["varrida"].append(a.name)
            if open_tr is None:
                i = donchian_idea(eng, t)
                if i:
                    runs[key]["donchian"].append(a.name)
                    open_tr = (i.direction, i.stop, i.tp1, t)
        print("ok", a.name, flush=True)

    per_weekend = defaultdict(lambda: {"sinais": 0, "emails": 0, "varrida": 0, "donchian": 0})
    for key, r in runs.items():
        kl = key.tz_convert(TZ_LOCAL)
        sat = pd.Timestamp((kl - pd.Timedelta(days=kl.weekday() - 5)).date())
        w = per_weekend[sat]
        w["varrida"] += len(r["varrida"])
        w["donchian"] += len(r["donchian"])
        w["sinais"] += len(r["varrida"]) + len(r["donchian"])
        w["emails"] += min(len(r["varrida"]), MAX_EMAILS_PER_RUN) + min(len(r["donchian"]), MAX_DONCHIAN_EMAILS)
    # inclui fins de semana sem nenhum sinal
    first = min(per_weekend) if per_weekend else None
    last = max(per_weekend) if per_weekend else None
    allw = pd.date_range(first, last, freq="7D") if first is not None else []
    tab = pd.DataFrame([{**per_weekend.get(d, {"sinais": 0, "emails": 0, "varrida": 0, "donchian": 0}),
                         "fds": d} for d in allw])
    md = ["# Estimativa: sinais por fim de semana (últimos ~2 anos, regras atuais)", "",
          f"{len(tab)} fins de semana simulados.", "",
          "| | E-mails de sinal | Sinais no total (inclui os listados) | Varrida | Donchian |",
          "|---|---|---|---|---|"]
    for lbl, fn in (("Média", "mean"), ("Mediana", "median"), ("Mínimo", "min"), ("Máximo", "max")):
        md.append(f"| {lbl} | {getattr(tab['emails'], fn)():.1f} | {getattr(tab['sinais'], fn)():.1f} | "
                  f"{getattr(tab['varrida'], fn)():.1f} | {getattr(tab['donchian'], fn)():.1f} |")
    q = tab["emails"].quantile([0.25, 0.75])
    md += ["", f"Metade dos fins de semana ficou entre **{q.iloc[0]:.0f} e {q.iloc[1]:.0f} e-mails**.",
           f"Fins de semana com 0 e-mails: {(tab['emails'] == 0).sum()} de {len(tab)}.", "",
           "## Últimos 10 fins de semana", "", "| Sábado | E-mails | Sinais | Varrida | Donchian |",
           "|---|---|---|---|---|"]
    for _, r in tab.tail(10).iterrows():
        md.append(f"| {r['fds']:%d/%m/%Y} | {r['emails']} | {r['sinais']} | {r['varrida']} | {r['donchian']} |")
    with open("results/weekend_estimate.md", "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
