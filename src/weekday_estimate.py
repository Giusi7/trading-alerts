"""Quantos sinais/e-mails chegam de segunda a sexta? Simulação dos últimos ~2 anos com
as regras ATUAIS do scanner (forex, 25 criptos, ações EUA/NYSE e Europa; Varrida,
Varrida ampla onde liberada, Donchian em cripto 1 por vez por moeda; candles da
madrugada entram na análise da manhã)."""

from __future__ import annotations

import json
import os
import sys
import traceback
from collections import defaultdict

import pandas as pd

import data
from config import TZ_LOCAL, WATCHLIST
from models import donchian_idea, sweep_idea, wide_sweep_idea
from scanner import MAX_DONCHIAN_EMAILS, MAX_EMAILS_PER_RUN, confidence
from strategy import Engine

STATS = json.load(open(os.path.join(os.path.dirname(__file__), "model_stats.json"), encoding="utf-8"))
LBL = {"forex": "Forex", "crypto": "Cripto", "us_stock": "Ações EUA", "eu_stock": "Ações Europa"}


def allowed(model: str, market: str) -> bool:
    conf = confidence(STATS.get(model, {}).get(market))
    return model == "VARRIDA" or conf != "BAIXA"


def main() -> int:
    os.makedirs("results", exist_ok=True)
    runs: dict = defaultdict(lambda: {"other": 0, "donch": 0})
    per_week_mk: dict = defaultdict(lambda: defaultdict(int))
    for a in WATCHLIST:
        if a.weekend_only:
            continue
        try:
            df = data.resample_4h(data.hourly(a, 728), a)
            eng = Engine(df, data.daily(a, 1100), a.tz)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            continue
        ends = df["end"].dt.tz_convert(TZ_LOCAL)
        open_tr = None
        use_wide = allowed("VARRIDA_AMPLA", a.market)
        use_don = a.market == "crypto" and allowed("DONCHIAN", "crypto")
        for t in range(130, eng.n):
            loc = ends.iloc[t]
            if open_tr is not None:
                d, stop, tp1, t0 = open_tr
                hit = (eng.l[t] <= stop or eng.h[t] >= tp1) if d == "BUY" else (eng.h[t] >= stop or eng.l[t] <= tp1)
                if hit or t - t0 >= 90:
                    open_tr = None
            weekend = loc.weekday() >= 5
            if a.market == "crypto" and weekend:
                if open_tr is None and use_don and loc.hour != 1:  # memória do Donchian no fds
                    i = donchian_idea(eng, t)
                    if i:
                        open_tr = (i.direction, i.stop, i.tp1, t)
                continue
            if weekend:
                continue
            key = df["end"].iloc[t]
            wk = pd.Timestamp((loc - pd.Timedelta(days=loc.weekday())).date())
            n_other = 0
            if sweep_idea(eng, t):
                n_other += 1
            elif use_wide and wide_sweep_idea(eng, t):
                n_other += 1
            runs[key]["other"] += n_other
            per_week_mk[wk][a.market] += n_other
            if use_don and open_tr is None:
                i = donchian_idea(eng, t)
                if i:
                    runs[key]["donch"] += 1
                    per_week_mk[wk]["crypto_don"] += 1
                    open_tr = (i.direction, i.stop, i.tp1, t)
        print("ok", a.name, flush=True)

    per_week = defaultdict(lambda: {"emails": 0, "sinais": 0})
    for key, r in runs.items():
        kl = key.tz_convert(TZ_LOCAL)
        wk = pd.Timestamp((kl - pd.Timedelta(days=kl.weekday())).date())
        per_week[wk]["emails"] += min(r["other"], MAX_EMAILS_PER_RUN) + min(r["donch"], MAX_DONCHIAN_EMAILS)
        per_week[wk]["sinais"] += r["other"] + r["donch"]
    weeks = sorted(per_week)[1:-1]  # tira semanas incompletas
    tab = pd.DataFrame([{"semana": w, **per_week[w],
                         **{m: per_week_mk[w].get(m, 0) for m in (*LBL, "crypto_don")}} for w in weeks])
    md = ["# Estimativa: sinais de segunda a sexta (últimos ~2 anos, regras atuais)", "",
          f"{len(tab)} semanas simuladas.", "",
          "| | E-mails (seg–sex) | Por dia útil | Sinais no total |", "|---|---|---|---|"]
    for lbl, fn in (("Média", "mean"), ("Mediana", "median"), ("Mínimo", "min"), ("Máximo", "max")):
        v = getattr(tab["emails"], fn)()
        md.append(f"| {lbl} | {v:.1f} | {v / 5:.1f} | {getattr(tab['sinais'], fn)():.1f} |")
    q = tab["emails"].quantile([0.25, 0.75])
    md += ["", f"Metade das semanas ficou entre **{q.iloc[0]:.0f} e {q.iloc[1]:.0f} e-mails**.", "",
           "## Média por semana, por origem", "", "| Origem | Sinais/semana |", "|---|---|"]
    for m, l in (*LBL.items(), ("crypto_don", "Cripto — Donchian")):
        lab = "Cripto — Varrida" if m == "crypto" else (f"{l} — Varrida (+ ampla)" if m == "forex" else
                                                         (l if m == "crypto_don" else f"{l} — Varrida"))
        md.append(f"| {lab} | {tab[m].mean():.1f} |")
    md += ["", "## Últimas 8 semanas", "", "| Segunda | E-mails | Sinais |", "|---|---|---|"]
    for _, r in tab.tail(8).iterrows():
        md.append(f"| {r['semana']:%d/%m/%Y} | {r['emails']} | {r['sinais']} |")
    with open("results/weekday_estimate.md", "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
