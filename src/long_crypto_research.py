"""Pesquisa (21/12/2026): cripto ALTA (Donchian venda não esticada) no histórico mais longo possível (Coinbase, desde 2016).

Pergunta do usuário: dá para pôr mais criptos além das 25 principais?
Regras fixadas ANTES de ver o resultado. O período de cada moeda é dividido no meio do período total
(1ª metade = treino, 2ª metade = prova):
1) "As 39 extras": passam se, na prova, tiverem ≥ 30 trades, média ≥ +0.15R e não forem piores que as 25.
2) "Extras boas no treino" (≥ 5 trades e ≥ +0.30R na 1ª metade): mesma regra na prova.
Também confere se os dados Coinbase dão os mesmos trades que os do Yahoo (o sistema) nos últimos 2 anos.
Resultado passado não garante resultado futuro. Nada no sistema muda.
"""

from __future__ import annotations

import os
import sys
import traceback

import pandas as pd

import data
import longcrypto
from config import WATCHLIST
from models import donchian_alta, donchian_idea
from research import Trade, cost_price, simulate, st
from strategy import Engine


def trades(a, h1, dl) -> list[dict]:
    eng = Engine(data.resample_4h(h1, a), dl, a.tz)
    out, busy = [], -1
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
        out.append({"coin": a.name, "main25": not a.weekend_only,
                    "time": pd.Timestamp(tr.time).tz_convert(None), "r": res[0]})
        busy = res[1]
    return out


def main() -> int:
    os.makedirs("results", exist_ok=True)
    rows, cover, missing = [], [], []
    same = both = 0
    for a in [x for x in WATCHLIST if x.market == "crypto"]:
        try:
            h1 = longcrypto.hourly(a)
            if len(h1) < 2000:
                missing.append(a.name)
                continue
            dl = data.daily(a, 4200)
            got = trades(a, h1, dl)
            rows += got
            cover.append((a.name, h1.index.min(), len(got)))
            try:  # checagem da fonte: últimos 2 anos Yahoo x Coinbase
                y = data.hourly(a, 728)
                ty = {str(x["time"]) for x in trades(a, y, dl)}
                tc = {str(x["time"]) for x in got if x["time"] >= y.index.min().tz_convert(None)}
                same += len(ty & tc)
                both += len(ty | tc)
            except Exception:  # noqa: BLE001
                pass
            print("ok", a.name, flush=True)
        except Exception:  # noqa: BLE001
            traceback.print_exc()

    df = pd.DataFrame(rows)
    split = df["time"].min() + (df["time"].max() - df["time"].min()) / 2
    tr_, te = df[df.time < split], df[df.time >= split]
    f = lambda s: f"{s.get('avg', 0):+.2f}R ({s['n']})" if s["n"] else "–"  # noqa: E731
    S = lambda d: st(d.to_dict("records"))  # noqa: E731

    md = ["# Cripto ALTA no histórico longo (Coinbase, desde 2016) — dá para pôr mais que as 25?", "",
          "> Só pesquisa — nada no sistema mudou. Resultado passado não garante resultado futuro.", "",
          f"Moedas com histórico: {len(cover)} de 64. Sem dados na Coinbase: {', '.join(missing) or 'nenhuma'}.",
          f"Corte treino/prova: {split:%Y-%m-%d}.",
          f"Checagem da fonte (últimos 2 anos): {same} de {both} trades iguais entre Yahoo e Coinbase.", "",
          "## Por ano", "", "| Ano | As 25 | As extras |", "|---|---|---|"]
    for y, sub in df.groupby(df.time.dt.year):
        md.append(f"| {y} | {f(S(sub[sub.main25]))} | {f(S(sub[~sub.main25]))} |")
    s25_te = S(te[te.main25])
    md += ["", "## Regras (treino → prova)", "",
           "| Grupo | Treino | Prova | As 25 na prova | Passou? |", "|---|---|---|---|---|"]
    ext = df[~df.main25]
    per = ext[ext.time < split].groupby("coin")["r"].agg(["count", "mean"])
    good = per[(per["count"] >= 5) & (per["mean"] >= 0.30)].index.tolist()
    for name, coins in (("1) todas as extras", ext.coin.unique().tolist()), ("2) extras boas no treino", good)):
        g_tr, g_te = S(tr_[tr_.coin.isin(coins)]), S(te[te.coin.isin(coins)])
        ok = g_te["n"] >= 30 and g_te.get("avg", -9) >= 0.15 and g_te.get("avg", -9) >= s25_te.get("avg", 0)
        md.append(f"| {name} ({len(coins)}) | {f(g_tr)} | {f(g_te)} | {f(s25_te)} | {'✅' if ok else '❌'} |")
    md += ["", f"Extras boas no treino: {', '.join(sorted(good)) or 'nenhuma'}", "",
           "## Moeda por moeda", "", "| Moeda | Desde | Trades | Média | Total | Treino | Prova |", "|---|---|---|---|---|---|---|"]
    since = {c: s for c, s, _ in cover}
    for coin, sub in sorted(df.groupby("coin"), key=lambda x: -x[1]["r"].sum()):
        s = S(sub)
        md.append(f"| {coin}{'' if sub.main25.iloc[0] else ' (extra)'} | {since[coin]:%Y-%m} | {s['n']} | "
                  f"{s['avg']:+.2f}R | {s['tot']:+.1f}R | {f(S(sub[sub.time < split]))} | {f(S(sub[sub.time >= split]))} |")
    out = "\n".join(md) + "\n"
    open("results/long_crypto.md", "w", encoding="utf-8").write(out)
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
