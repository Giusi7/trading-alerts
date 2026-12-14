"""TEMPORÁRIO (pedido do usuário, 14/12/2026, "só dessa vez"): avisar por e-mail quando o NEAR
tocar o TP ou o stop DELE. Remover este arquivo e a chamada no scanner depois do aviso."""

from __future__ import annotations

import json
import urllib.request
from datetime import datetime, timezone

WATCH = {"id": "near-2026-12-14", "pair": "nearusd", "name": "NEAR/USD", "dir": "SELL",
         "entry": 2.45480, "tp": 2.38758, "sl": 2.58503,
         "since": datetime(2026, 12, 14, 16, 0, tzinfo=timezone.utc),
         "until": datetime(2026, 12, 28, tzinfo=timezone.utc)}


def check(state: dict, now: datetime) -> tuple[str, str] | None:
    w = WATCH
    if state.get("_oneoff_done") == w["id"] or now > w["until"]:
        return None
    url = f"https://www.bitstamp.net/api/v2/ohlc/{w['pair']}/?step=3600&limit=200"
    req = urllib.request.Request(url, headers={"User-Agent": "trading-alerts"})
    with urllib.request.urlopen(req, timeout=20) as r:
        rows = json.load(r)["data"]["ohlc"]
    for c in sorted(rows, key=lambda c: int(c["timestamp"])):
        t = datetime.fromtimestamp(int(c["timestamp"]), timezone.utc)
        if t < w["since"]:
            continue
        hi, lo = float(c["high"]), float(c["low"])
        hit_sl = hi >= w["sl"]
        hit_tp = lo <= w["tp"]
        if not (hit_sl or hit_tp):
            continue
        when = f"{t:%d/%m} entre {t:%H:%M} e {t.hour + 1 if t.hour < 23 else 0:02d}:00 UTC"
        if hit_tp and not hit_sl:
            subj = f"✅ NEAR/USD tocou o TEU TP {w['tp']}"
            txt = "O preço tocou o teu take profit. Confere no TradingView se a ordem fechou."
        elif hit_sl and not hit_tp:
            subj = f"🛑 NEAR/USD tocou o TEU STOP {w['sl']}"
            txt = "O preço tocou o teu stop loss. Confere no TradingView se a ordem fechou."
        else:
            subj = "⚠️ NEAR/USD tocou o TP e o STOP na mesma hora"
            txt = "Na mesma hora o preço passou pelos dois. Confere no TradingView qual fechou primeiro."
        body = (f"{txt}\n\nNEAR/USD (Bitstamp) — VENDA\nEntrada {w['entry']} · TP {w['tp']} · Stop {w['sl']}\n"
                f"Candle de 1h: {when} · máxima {hi} · mínima {lo}\n\n"
                "Aviso único (só dessa vez), como você pediu. Nenhuma automação garante lucro.")
        state["_oneoff_done"] = w["id"]
        return subj, body
    if rows:
        print(f"Aviso NEAR (temporário): sem toque; último preço Bitstamp {rows[-1]['close']}")
    return None
