"""Radar: criptos mais perto de dar sinal Donchian (romper máxima/mínima de 20 dias
a favor do diário). Não é sinal — é lista para observar."""
import os, sys, traceback
import data
from config import TZ_LOCAL, WATCHLIST
from models import DONCHIAN_BARS
from strategy import Engine, fmt

rows = []
for a in WATCHLIST:
    if a.market != "crypto":
        continue
    try:
        df = data.resample_4h(data.hourly(a, 120), a)
        eng = Engine(df, data.daily(a, 400), a.tz)
        t = eng.n - 1
        n = DONCHIAN_BARS
        hh, ll, c, at = eng.h[t - n + 1:t + 1].max(), eng.l[t - n + 1:t + 1].min(), eng.c[t], eng.atr[t]
        d = eng.daily_at(t)
        if d == "down":
            dist, lvl, side = (c - ll) / at, ll, "🔴 VENDA se fechar abaixo de"
        elif d == "up":
            dist, lvl, side = (hh - c) / at, hh, "🟢 COMPRA se fechar acima de"
        else:
            continue
        rows.append((dist, a.name, side, lvl, c, d, a.weekend_only))
    except Exception:
        traceback.print_exc()
rows.sort()
os.makedirs("results", exist_ok=True)
md = [f"# Radar Donchian — {df['end'].iloc[-1].tz_convert(TZ_LOCAL):%d/%m %H:%M}", "",
      "| Cripto | Gatilho | Nível | Preço agora | Distância |", "|---|---|---|---|---|"]
for dist, name, side, lvl, c, d, wo in rows[:12]:
    md.append(f"| {name}{' (só fds)' if wo else ''} | {side} | {fmt(lvl)} | {fmt(c)} | {dist:.1f} ATR |")
open("results/watch.md", "w").write("\n".join(md) + "\n")
print("\n".join(md))
