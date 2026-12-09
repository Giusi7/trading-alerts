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
        out = "Notícia: nenhuma de alto impacto nas próximas 4h"
    else:
        parts = [f"{e['title']} ({e['ccy']}) às {e['time'].tz_convert(TZ_LOCAL):%H:%M}" for e in hits[:3]]
        out = ("⚠️ Notícia de ALTO impacto: " + "; ".join(parts)
               + "\n   Sugestão: espere a notícia passar antes de entrar (volatilidade imprevisível).")
    return out + during_trade(events, asset, now)


DIAS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
DURING_HOURS = 72  # um trade de 4h costuma durar até ~3 dias (75% dos acertos do forex)


def during_trade(events: list[dict], asset: Asset, now) -> str:
    """Notícias de alto impacto DEPOIS das próximas 4h e até 3 dias: o trade provavelmente ainda
    estará aberto. Só informativo — não bloqueia o sinal."""
    now = pd.Timestamp(now)
    lo, hi = now + timedelta(hours=4), now + timedelta(hours=DURING_HOURS)
    hits = [e for e in events
            if e["impact"] == "High" and e["ccy"] in asset.news_ccy and lo < e["time"] <= hi]
    seen, parts = set(), []
    for e in sorted(hits, key=lambda e: e["time"]):
        loc = e["time"].tz_convert(TZ_LOCAL)
        key = (e["ccy"], loc.floor("h"))  # várias notícias no mesmo horário viram uma só linha
        if key in seen:
            continue
        seen.add(key)
        parts.append(f"{e['title']} ({e['ccy']}) {DIAS[loc.weekday()]} {loc:%H:%M}")
    last = max((e["time"] for e in events), default=None)
    gap = last is not None and last < hi
    if not parts:
        return ("\nDurante o trade (próx. 3 dias): nenhuma notícia de alto impacto"
                + (" até o fim da semana — o calendário da próxima ainda não saiu." if gap else "."))
    return ("\n⚠️ Durante o trade (próx. 3 dias): " + " · ".join(parts[:4])
            + "\n   O trade pode ainda estar aberto nessa hora: considere fechar antes ou usar posição menor."
            + ("\n   (O calendário da próxima semana ainda não saiu.)" if gap else ""))
