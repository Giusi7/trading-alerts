"""Pesquisa: regras do estilo "Set and Forget" (FXAlexG) aplicadas à NOSSA Varrida (2 anos).

Regras públicas do estilo dele (guias de terceiros, não material oficial):
1) viés em vários tempos gráficos: semanal + diário + 4h a favor;
2) áreas de interesse (AOI) marcadas no DIÁRIO/semanal, pelos FECHAMENTOS (corpo), não pavios;
3) operar Londres/NY (já existe no MUITO ALTA);
4) "set and forget": stop e alvo fixos (já é o nosso jeito).
Aqui testamos 1) e 2) como filtros da Varrida (forex, ações Europa) e do Donchian cripto ALTA.
Mesma régua de sempre: treino (1º ano) e prova (2º ano), custos, saída do sistema.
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
from models import donchian_alta, donchian_idea, pd_sess_confluence, sweep_idea
from research import Trade, cost_price, simulate, st
from strategy import Engine


def weekly_trend(daily: pd.DataFrame) -> pd.Series:
    """Tendência semanal da ÚLTIMA semana fechada: fechamento semanal acima/abaixo da EMA10 semanal
    e EMA10 subindo/caindo. Indexada pela data em que passa a valer (segunda seguinte)."""
    w = daily["close"].resample("W-FRI").last().dropna()
    ema = w.ewm(span=10, adjust=False).mean()
    tr = pd.Series("flat", index=w.index)
    tr[(w > ema) & (ema.diff() > 0)] = "up"
    tr[(w < ema) & (ema.diff() < 0)] = "down"
    tr.index = tr.index + pd.Timedelta(days=3)  # só vale depois que a semana fechou
    return tr


def daily_aoi(daily: pd.DataFrame, when: pd.Timestamp, price: float, atr_d: float, n: int = 120) -> bool:
    """O preço está numa área de interesse do DIÁRIO? Topos/fundos por FECHAMENTO (k=3) dos
    últimos n dias, até o dia anterior. AOI = a no máximo 0.5 ATR diário de um desses níveis."""
    d = daily[daily.index < when.normalize()].tail(n)
    c = d["close"].to_numpy()
    if len(c) < 10:
        return False
    lv = []
    for i in range(3, len(c) - 3):
        w = c[i - 3:i + 4]
        if c[i] == w.max() or c[i] == w.min():
            lv.append(c[i])
    return any(abs(price - x) <= 0.5 * atr_d for x in lv)


def main() -> int:
    os.makedirs("results", exist_ok=True)
    groups: dict[str, list[dict]] = {"Forex (Varrida)": [], "Ações Europa (Varrida)": [], "Cripto ALTA": []}
    for a in WATCHLIST:
        if a.market not in ("forex", "eu_stock", "crypto"):
            continue
        try:
            daily = data.daily(a, 1100)
            daily.index = pd.DatetimeIndex(daily.index).tz_localize(None) if daily.index.tz is None else \
                pd.DatetimeIndex(daily.index).tz_convert(None)
            eng = Engine(data.resample_4h(data.hourly(a, 728), a), data.daily(a, 1100), a.tz)
            wk = weekly_trend(daily)
            dh, dl, dc = daily["high"], daily["low"], daily["close"]
            tr_ = pd.concat([dh - dl, (dh - dc.shift()).abs(), (dl - dc.shift()).abs()], axis=1).max(axis=1)
            atr_d = tr_.rolling(14).mean()
            busy = -1
            for t in range(60, eng.n):
                if t <= busy:
                    continue
                if a.market == "crypto":
                    idea = donchian_idea(eng, t)
                    if not idea or not donchian_alta(eng, t, idea):
                        continue
                    g = "Cripto ALTA"
                else:
                    idea = sweep_idea(eng, t)
                    if not idea:
                        continue
                    g = "Forex (Varrida)" if a.market == "forex" else "Ações Europa (Varrida)"
                bull = idea.direction == "BUY"
                when = eng.df.index[t].tz_convert(None)
                wpast = wk[wk.index <= when]
                wtr = wpast.iloc[-1] if len(wpast) else "flat"
                apast = atr_d[atr_d.index < when.normalize()]
                ad = float(apast.iloc[-1]) if len(apast) and not np.isnan(apast.iloc[-1]) else np.nan
                lvl = idea.entry
                tr = Trade(a.name, a.market, t, eng.df.index[t], idea.direction, idea.entry, idea.stop, idea.tp1)
                res = simulate(eng, tr, cost_price(a, idea.entry))
                if res is None:
                    break
                pd_ok, sess = pd_sess_confluence(eng, t, bull) if a.market == "forex" else (False, False)
                groups[g].append({
                    "time": tr.time, "r": res[0],
                    "semanal_a_favor": wtr == ("up" if bull else "down"),
                    "semanal_contra": wtr == ("down" if bull else "up"),
                    "aoi_diario": (not np.isnan(ad)) and daily_aoi(daily, when, lvl, ad),
                    "pd_sess": bool(pd_ok and sess),
                })
                busy = res[1]
            print("ok", a.name, flush=True)
        except Exception:  # noqa: BLE001
            traceback.print_exc()

    times = sorted(x["time"] for rs in groups.values() for x in rs)
    split = times[0] + (times[-1] - times[0]) / 2
    md = ["# Estilo Alex G (Set and Forget) aplicado aos nossos sinais — 2 anos", "",
          f"Corte treino/prova: {split:%Y-%m-%d}. Um filtro só ajuda se melhorar a média nos DOIS anos "
          "sem cortar sinais demais.", "", "> Resultado passado não garante resultado futuro.", ""]
    for g, rows in groups.items():
        if not rows:
            continue
        def ev(name, sel):
            s, s1, s2 = st(sel), st([x for x in sel if x["time"] < split]), st([x for x in sel if x["time"] >= split])
            if not s["n"]:
                return f"| {name} | 0 | – | – | – | – |"
            return (f"| {name} | {s['n']} | {s['win']:.0f}% | {s['avg']:+.2f}R | "
                    f"{s1.get('avg', 0):+.2f}R ({s1['n']}) | {s2.get('avg', 0):+.2f}R ({s2['n']}) |")
        md += [f"## {g}", "", "| Filtro | Trades | Acerto | Média | 1º ano | 2º ano |", "|---|---|---|---|---|---|",
               ev("como é hoje (todos)", rows),
               ev("+ semanal a favor (3 tempos alinhados)", [x for x in rows if x["semanal_a_favor"]]),
               ev("semanal CONTRA", [x for x in rows if x["semanal_contra"]]),
               ev("+ AOI do diário (zona por fechamento)", [x for x in rows if x["aoi_diario"]]),
               ev("sem AOI do diário", [x for x in rows if not x["aoi_diario"]]),
               ev("+ semanal a favor + AOI diário", [x for x in rows if x["semanal_a_favor"] and x["aoi_diario"]])]
        if g.startswith("Forex"):
            md += [ev("MUITO ALTA hoje (PD+SESS)", [x for x in rows if x["pd_sess"]]),
                   ev("PD+SESS + semanal a favor", [x for x in rows if x["pd_sess"] and x["semanal_a_favor"]]),
                   ev("PD+SESS + AOI diário", [x for x in rows if x["pd_sess"] and x["aoi_diario"]])]
        md.append("")
    with open("results/alexg_research.md", "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
