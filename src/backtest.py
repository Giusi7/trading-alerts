"""Backtest: como as regras TERIAM se comportado nos últimos ~2 anos (4h).

Regras da simulação (conservadoras):
  • Entrada no fechamento do candle do sinal
  • Saída inteira no TP1 (+R:R) ou no stop (-1R)
  • Se stop e TP1 forem tocados no mesmo candle, conta como PERDA
  • Sem trade novo no mesmo ativo enquanto houver um aberto
  • Trade sem desfecho em 90 candles (15 dias) fecha no preço do momento

Resultado passado NÃO garante resultado futuro.
"""

from __future__ import annotations

import json
import os
import sys
import traceback
from collections import Counter, defaultdict
from datetime import timezone

import pandas as pd

import data
from alerts import format_alert
from config import TZ_LOCAL, WATCHLIST
from strategy import Engine

MAX_HOLD = 90


def simulate(eng: Engine, sig) -> tuple[str, float, int]:
    h, l, c = eng.h, eng.l, eng.c
    bull = sig.direction == "BUY"
    end = min(eng.n, sig.bar_index + 1 + MAX_HOLD)
    for j in range(sig.bar_index + 1, end):
        hit_stop = l[j] <= sig.stop if bull else h[j] >= sig.stop
        hit_tp = h[j] >= sig.tp1 if bull else l[j] <= sig.tp1
        if hit_stop:
            return "loss", -1.0, j
        if hit_tp:
            return "win", sig.rr1, j
    if end - sig.bar_index - 1 < MAX_HOLD:
        return "open", 0.0, eng.n - 1
    last = end - 1
    r = ((c[last] - sig.entry) if bull else (sig.entry - c[last])) / sig.risk
    return "timeout", r, last


def run_asset(asset) -> tuple[list[dict], Counter, Engine]:
    h1 = data.hourly(asset, days=728)
    d1 = data.daily(asset, days=1100)
    df = data.resample_4h(h1, asset)
    eng = Engine(df, d1, asset.tz)
    trades: list[dict] = []
    rejected: Counter = Counter()
    pending = []
    busy_until = -1
    for t in range(1, eng.n):
        # setups MÉDIOS esperando reteste
        still = []
        for s in pending:
            st = eng.retest(s, t)
            if st == "confirmed" and t > busy_until:
                sig, why = eng.levels(s, t, "MÉDIA", retest=True)
                if sig:
                    trades.append(_record(asset, eng, sig))
                    busy_until = trades[-1]["exit_idx"]
                else:
                    rejected[why] += 1
            elif st == "wait":
                still.append(s)
        pending = still
        if t <= busy_until:
            continue
        s = eng.detect(t)
        if not s:
            continue
        conf = s.confidence
        if conf is None:
            rejected["confiança baixa"] += 1
            continue
        if conf == "MÉDIA":
            pending.append(s)
            continue
        sig, why = eng.levels(s, t, conf)
        if not sig:
            rejected[why] += 1
            continue
        trades.append(_record(asset, eng, sig))
        busy_until = trades[-1]["exit_idx"]
    return trades, rejected, eng


def _record(asset, eng: Engine, sig) -> dict:
    outcome, r, j = simulate(eng, sig)
    t_end = eng.df["end"].iloc[sig.bar_index].tz_convert(TZ_LOCAL)
    return {
        "asset": asset.name,
        "market": asset.market,
        "tv": asset.tradingview,
        "time": t_end.strftime("%Y-%m-%d %H:%M"),
        "dir": sig.direction,
        "conf": sig.confidence,
        "retest": sig.retest,
        "entry": sig.entry,
        "stop": sig.stop,
        "tp1": sig.tp1,
        "rr1": round(sig.rr1, 2),
        "outcome": outcome,
        "r": round(r, 2),
        "bars": j - sig.bar_index,
        "exit_idx": j,
        "_sig": sig,
    }


def stats(rows: list[dict]) -> dict:
    closed = [x for x in rows if x["outcome"] != "open"]
    n = len(closed)
    if n == 0:
        return {"n": 0}
    wins = sum(1 for x in closed if x["r"] > 0)
    total = sum(x["r"] for x in closed)
    gross_w = sum(x["r"] for x in closed if x["r"] > 0)
    gross_l = -sum(x["r"] for x in closed if x["r"] < 0)
    streak = worst = 0
    for x in sorted(closed, key=lambda x: x["time"]):
        streak = streak + 1 if x["r"] < 0 else 0
        worst = max(worst, streak)
    return {
        "n": n,
        "win_rate": wins / n * 100,
        "total_r": total,
        "avg_r": total / n,
        "pf": gross_w / gross_l if gross_l else float("inf"),
        "worst_streak": worst,
    }


def fmt_stats(name: str, s: dict) -> str:
    if s["n"] == 0:
        return f"| {name} | 0 | – | – | – | – | – |"
    pf = "∞" if s["pf"] == float("inf") else f"{s['pf']:.2f}"
    return (f"| {name} | {s['n']} | {s['win_rate']:.0f}% | {s['avg_r']:+.2f}R | "
            f"{s['total_r']:+.1f}R | {pf} | {s['worst_streak']} |")


def main() -> int:
    os.makedirs("results", exist_ok=True)
    all_rows: list[dict] = []
    rejected: Counter = Counter()
    errors: dict[str, str] = {}
    coverage: dict[str, str] = {}
    last_close: dict[str, float] = {}
    engines = {}
    for a in WATCHLIST:
        try:
            rows, rej, eng = run_asset(a)
            all_rows += rows
            rejected += rej
            engines[a.name] = eng
            last_close[a.name] = float(eng.c[-1])
            first = eng.df.index[0].tz_convert(TZ_LOCAL).strftime("%Y-%m-%d")
            last = eng.df["end"].iloc[-1].tz_convert(TZ_LOCAL).strftime("%Y-%m-%d %H:%M")
            coverage[a.name] = f"{eng.n} candles 4h ({first} → {last})"
            print(f"{a.name}: {len(rows)} sinais, {eng.n} candles")
        except Exception as e:  # noqa: BLE001
            errors[a.name] = f"{type(e).__name__}: {e}"
            traceback.print_exc()

    rates = data.fx_rates(last_close)
    weeks = 104
    lines = ["# Backtest — estratégia 4h (Price Action / SMC)", "",
             f"Gerado em {pd.Timestamp.now(tz=TZ_LOCAL):%Y-%m-%d %H:%M} (Suíça). "
             "Período: ~2 anos de candles de 4h.", "",
             "> ⚠️ Resultado passado **não garante** resultado futuro. "
             "Simulação conservadora: saída inteira no TP1, empate stop/TP no mesmo candle = perda.",
             "", "## Resumo", "",
             "| Grupo | Trades | Acerto | Média | Total | Profit factor | Pior sequência de perdas |",
             "|---|---|---|---|---|---|---|"]
    lines.append(fmt_stats("**Todos**", stats(all_rows)))
    for conf in ("MÉDIA", "ALTA", "MUITO ALTA"):
        lines.append(fmt_stats(f"Confiança {conf}", stats([x for x in all_rows if x["conf"] == conf])))
    for mk, label in (("forex", "Forex"), ("crypto", "Cripto"),
                      ("us_stock", "Ações EUA"), ("eu_stock", "Ações Europa")):
        lines.append(fmt_stats(label, stats([x for x in all_rows if x["market"] == mk])))
    lines.append(fmt_stats("Compras", stats([x for x in all_rows if x["dir"] == "BUY"])))
    lines.append(fmt_stats("Vendas", stats([x for x in all_rows if x["dir"] == "SELL"])))
    lines += ["", f"Sinais por semana (média, todos os ativos): **{len(all_rows) / weeks:.1f}**", ""]

    lines += ["## Por ativo", "", "| Ativo | Trades | Acerto | Média | Total | PF | Pior seq. |",
              "|---|---|---|---|---|---|---|"]
    by_asset = defaultdict(list)
    for x in all_rows:
        by_asset[x["asset"]].append(x)
    for a in WATCHLIST:
        lines.append(fmt_stats(a.name, stats(by_asset.get(a.name, []))))

    lines += ["", "## Setups descartados (motivo)", ""]
    for k, v in rejected.most_common():
        lines.append(f"- {k}: {v}")

    recent = sorted(all_rows, key=lambda x: x["time"])[-25:]
    lines += ["", "## Últimos 25 sinais (confira no TradingView, gráfico 4h)", "",
              "| Data (Suíça) | Ativo | Lado | Confiança | Entrada | Stop | TP1 | R:R | Resultado |",
              "|---|---|---|---|---|---|---|---|---|"]
    for x in reversed(recent):
        side = "🟢 Compra" if x["dir"] == "BUY" else "🔴 Venda"
        conf = x["conf"] + (" (reteste)" if x["retest"] else "")
        res = {"win": "✅", "loss": "❌", "timeout": "⏱", "open": "⏳ aberto"}[x["outcome"]]
        lines.append(f"| {x['time']} | {x['asset']} | {side} | {conf} | {x['entry']:.5g} | "
                     f"{x['stop']:.5g} | {x['tp1']:.5g} | 1:{x['rr1']} | {res} {x['r']:+.2f}R |")

    if recent:
        x = recent[-1]
        asset = next(a for a in WATCHLIST if a.name == x["asset"])
        subj, body = format_alert(asset, x["_sig"], "4H", rates,
                                  "⚠️ Notícia: (no backtest não há checagem de notícias)")
        lines += ["", "## Exemplo de e-mail (sinal mais recente)", "", f"**Assunto:** {subj}", "",
                  "```", body, "```"]

    lines += ["", "## Dados", ""]
    for k, v in coverage.items():
        lines.append(f"- {k}: {v}")
    if errors:
        lines += ["", "## ⚠️ Erros ao baixar dados", ""]
        for k, v in errors.items():
            lines.append(f"- {k}: {v}")

    with open("results/backtest.md", "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    with open("results/backtest.json", "w", encoding="utf-8") as f:
        json.dump([{k: v for k, v in x.items() if k != "_sig"} for x in all_rows], f,
                  ensure_ascii=False, indent=1)
    print("\n".join(lines[:30]))
    return 0 if len(errors) < len(WATCHLIST) else 1


if __name__ == "__main__":
    sys.exit(main())
