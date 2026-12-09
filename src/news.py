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


SIMPLE = [("FOMC", "Decisão de juros"), ("Federal Funds", "Decisão de juros"), ("Interest Rate", "Decisão de juros"),
          ("Official Bank Rate", "Decisão de juros"), ("Cash Rate", "Decisão de juros"),
          ("Non-Farm", "Relatório de empregos (NFP)"), ("CPI", "Inflação (CPI)"), ("GDP", "PIB"),
          ("Employment", "Dados de emprego"), ("Unemployment", "Dados de emprego"),
          ("Speaks", "Discurso do banco central"), ("Retail Sales", "Vendas no varejo")]


def simple_name(title: str) -> str:
    for key, name in SIMPLE:
        if key.lower() in title.lower():
            return name
    return title


def _hits(events, asset, lo, hi) -> list[dict]:
    """Notícias fortes das moedas do ativo no intervalo, uma por horário/moeda."""
    seen, out = set(), []
    for e in sorted(events, key=lambda e: e["time"]):
        if e["impact"] != "High" or e["ccy"] not in asset.news_ccy or not (lo <= e["time"] <= hi):
            continue
        key = (e["ccy"], e["time"].floor("h"))
        if key not in seen:
            seen.add(key)
            out.append(e)
    return out


DIAS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
DURING_HOURS = 72  # um trade de 4h costuma durar até ~3 dias


def news_line(events: list[dict] | None, asset: Asset, now: datetime) -> str:
    """Só aparece no e-mail quando há algo a FAZER (pedido do usuário: nada de notícia à toa).
    - notícia forte nas próximas 4h → esperar para entrar;
    - notícia forte nos próximos 3 dias → fechar antes, se o trade ainda estiver aberto."""
    if events is None:
        return ""
    now = pd.Timestamp(now)
    out = []
    soon = _hits(events, asset, now - timedelta(hours=1), now + timedelta(hours=4))
    if soon:
        e = soon[0]
        out.append(f"⚠️ NOTÍCIA FORTE daqui a pouco: {simple_name(e['title'])} ({e['ccy']}) às "
                   f"{e['time'].tz_convert(TZ_LOCAL):%H:%M} — espere passar antes de entrar.")
    later = _hits(events, asset, now + timedelta(hours=4, minutes=1), now + timedelta(hours=DURING_HOURS))
    if later:
        e = later[0]
        loc = e["time"].tz_convert(TZ_LOCAL)
        out.append(f"⚠️ SAIR ANTES: {simple_name(e['title'])} ({e['ccy']}) {DIAS[loc.weekday()]} às "
                   f"{loc:%H:%M} — se o trade ainda estiver aberto, feche antes disso.")
    return "\n".join(out)
