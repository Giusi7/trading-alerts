"""Investigação (17/12/2026): por que a cripto ALTA está dando stop? Só pesquisa.

Ao vivo: XDC -1R, NEAR +2R, IMX -1R, RENDER -1R. Perguntas:
1) A vantagem do Donchian ALTA (venda não esticada) mudou com o tempo? (mês a mês, últimos 30/60/90 dias)
2) Depende da fase do mercado? (BTC em queda, % de moedas abaixo da média de 50 dias, BTC 30 dias,
   moeda já despencada)
3) O mercado de agora está na fase boa ou na ruim?
Filtros fixados ANTES de ver o resultado (só 4, para não achar coisa por sorte). Um filtro passa se:
n ≥ 25 em cada ano, média ≥ +0.15R no treino E na prova, e melhor que o grupo todo nos dois anos.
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


def naive(ix) -> pd.DatetimeIndex:
    ix = pd.DatetimeIndex(ix)
    return ix.tz_convert(None) if ix.tz is not None else ix


def main() -> int:
    os.makedirs("results", exist_ok=True)
    cryptos = sorted([a for a in WATCHLIST if a.market == "crypto"], key=lambda a: a.name != "BTC/USD")
    dailies: dict[str, pd.DataFrame] = {}
    for a in cryptos:
        try:
            d = data.daily(a, 1100)
            d.index = naive(d.index).normalize()
            dailies[a.name] = d[~d.index.duplicated(keep="last")]
        except Exception:  # noqa: BLE001
            traceback.print_exc()
    closes = pd.DataFrame({k: v["close"] for k, v in dailies.items()}).sort_index()
    below = (closes < closes.ewm(span=50, adjust=False, min_periods=50).mean()).where(closes.notna())
    breadth = below.mean(axis=1).shift(1)  # só dias já fechados
    btc = closes["BTC/USD"]
    btc_ret30 = (btc / btc.shift(30) - 1).shift(1)
    btc_ema50 = btc.ewm(span=50, adjust=False).mean()
    btc_down = ((btc < btc_ema50) & (btc_ema50.diff(5) < 0)).shift(1)
    dd90 = (closes / closes.rolling(90, min_periods=30).max() - 1).shift(1)

    rows: list[dict] = []
    for a in cryptos:
        try:
            eng = Engine(data.resample_4h(data.hourly(a, 728), a), data.daily(a, 1100), a.tz)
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
                day = naive([tr.time])[0].normalize()
                g = lambda s: s.asof(day) if len(s.dropna()) else np.nan  # noqa: E731
                rows.append({"coin": a.name, "time": naive([tr.time])[0], "r": res[0],
                             "breadth": g(breadth), "btc_ret30": g(btc_ret30),
                             "btc_down": bool(g(btc_down.astype(float)) == 1.0),
                             "dd90": g(dd90[a.name]) if a.name in dd90 else np.nan})
                busy = res[1]
            print("ok", a.name, flush=True)
        except Exception:  # noqa: BLE001
            traceback.print_exc()

    df = pd.DataFrame(rows).sort_values("time")
    split = df["time"].min() + (df["time"].max() - df["time"].min()) / 2
    last = df["time"].max()
    f = lambda s: f"{s.get('avg', 0):+.2f}R" if s["n"] else "–"  # noqa: E731

    def line(name, sub):
        recs = sub.to_dict("records")
        s, s1 = st(recs), st([x for x in recs if x["time"] < split])
        s2 = st([x for x in recs if x["time"] >= split])
        s90 = st([x for x in recs if x["time"] >= last - pd.Timedelta(days=90)])
        return s, s1, s2, s90, (f"| {name} | {s['n']} | {s.get('win', 0):.0f}% | {f(s)} | {f(s1)} ({s1['n']}) | "
                                f"{f(s2)} ({s2['n']}) | {f(s90)} ({s90['n']}) |")

    head = ["| Grupo | Trades | Acerto | Média | 1º ano | 2º ano | Últimos 90 dias |", "|---|---|---|---|---|---|---|"]
    md = ["# Investigação — cripto ALTA (Donchian venda não esticada), 2 anos", "",
          f"Corte treino/prova: {split:%Y-%m-%d}. Último sinal no teste: {last:%Y-%m-%d}.", "",
          "> Resultado passado não garante resultado futuro.", "", "## 1. Todos e mês a mês", "", *head]
    base = line("todos os ALTA de cripto", df)
    md.append(base[4])
    md += ["", "| Mês | Trades | Acerto | Média | Total | Moedas abaixo da média 50d (média) | BTC 30 dias (média) |",
           "|---|---|---|---|---|---|---|"]
    for m, sub in df.groupby(df["time"].dt.to_period("M")):
        s = st(sub.to_dict("records"))
        md.append(f"| {m} | {s['n']} | {s['win']:.0f}% | {s['avg']:+.2f}R | {s['tot']:+.1f}R | "
                  f"{sub['breadth'].mean():.0%} | {sub['btc_ret30'].mean():+.0%} |")
    for days in (30, 60):
        s = st(df[df["time"] >= last - pd.Timedelta(days=days)].to_dict("records"))
        md.append(f"\nÚltimos {days} dias: {s['n']} trades, média {f(s)}, acerto {s.get('win', 0):.0f}%")

    md += ["", "## 2. Depende da fase do mercado? (filtros fixados antes)", "", *head]
    filters = {
        "BTC em queda (abaixo da média 50d e caindo)": df["btc_down"],
        "≥ 60% das moedas abaixo da média 50d": df["breadth"] >= 0.60,
        "BTC caiu nos últimos 30 dias": df["btc_ret30"] < 0,
        "moeda NÃO despencou (> -60% do topo de 90d)": df["dd90"] > -0.60,
    }
    verdict = []
    for name, mask in filters.items():
        s, s1, s2, s90, ln = line(name, df[mask.fillna(False)])
        _, o1, o2, o90, ln_out = line("  ↳ fora do filtro", df[~mask.fillna(False)])
        ok = (s1["n"] >= 25 and s2["n"] >= 25 and s1.get("avg", -9) >= 0.15 and s2.get("avg", -9) >= 0.15
              and s1["avg"] > base[1]["avg"] and s2["avg"] > base[2]["avg"])
        md += [ln + (" ✅" if ok else ""), ln_out]
        if ok:
            verdict.append(name)
    md += ["", "Aprovados: " + (", ".join(verdict) or "nenhum")]

    md += ["", "## 3. Como está o mercado AGORA", ""]
    now = closes.index.max()
    md += [f"- Data: {now:%Y-%m-%d}",
           f"- Moedas abaixo da média de 50 dias: {below.mean(axis=1).iloc[-1]:.0%} "
           f"(média dos 2 anos: {below.mean(axis=1).mean():.0%})",
           f"- BTC nos últimos 30 dias: {btc.iloc[-1] / btc.iloc[-31] - 1:+.0%}",
           f"- BTC em queda (abaixo da média 50d e caindo): {'sim' if (btc.iloc[-1] < btc_ema50.iloc[-1] and btc_ema50.diff(5).iloc[-1] < 0) else 'não'}",
           f"- BTC desde o topo de 90 dias: {btc.iloc[-1] / btc.iloc[-90:].max() - 1:+.0%}"]
    out = "\n".join(md) + "\n"
    with open("results/crypto_review.md", "w", encoding="utf-8") as fh:
        fh.write(out)
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
