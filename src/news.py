"""Calendário econômico (ForexFactory, arquivo público semanal) para os avisos ⚠️."""

from __future__ import annotations

from datetime import datetime, timedelta

import pandas as pd

from config import TZ_LOCAL, Asset
from data import _get

URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"


def load() -> list[dict] | None:
    try:
        raw = _get(URL)
    except Exception:  # noqa: BLE001
        return None
    out = []
    for ev in raw:
        try:
            t = pd.Timestamp(ev["date"]).tz_convert("UTC")
        except Exception:  # noqa: BLE001
            continue
        out.append({"title": ev.get("title", ""), "ccy": ev.get("country", ""),
                    "impact": ev.get("impact", ""), "time": t,
                    "forecast": ev.get("forecast", ""), "previous": ev.get("previous", "")})
    return out


def news_line(events: list[dict] | None, asset: Asset, now: datetime) -> str:
    if events is None:
        return "⚠️ Notícia: calendário indisponível agora — confira antes de entrar"
    now = pd.Timestamp(now)
    lo, hi = now - timedelta(hours=1), now + timedelta(hours=4)
    hits = [e for e in events
            if e["impact"] == "High" and e["ccy"] in asset.news_ccy and lo <= e["time"] <= hi]
    if not hits:
        return "Notícia: nenhuma de alto impacto nas próximas 4h"
    parts = [f"{e['title']} ({e['ccy']}) às {e['time'].tz_convert(TZ_LOCAL):%H:%M}" for e in hits[:3]]
    return ("⚠️ Notícia de ALTO impacto: " + "; ".join(parts)
            + "\n   Sugestão: espere a notícia passar antes de entrar (volatilidade imprevisível).")
