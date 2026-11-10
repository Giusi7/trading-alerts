"""Scanner ao vivo: roda de hora em hora no GitHub e manda e-mail quando
um dos 2 modelos aparece num candle de 4h que ACABOU de fechar.

  • Bloqueio noturno 00:30–06:00 (Suíça): não faz nada
  • Forex e ações: só dias úteis | Cripto: todos os dias
  • Só alerta modelos com histórico positivo naquele mercado
  • Memória (state.json): lembra o último candle analisado de cada ativo
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import traceback
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pandas as pd

import data
import news
from alerts import format_idea
from config import NIGHT_BLOCK, TZ_LOCAL, WATCHLIST
from models import FVG_VALID_BARS, fvg_idea, sweep_idea
from strategy import Engine

MAX_EMAILS_PER_RUN = 8
STALE_AFTER = timedelta(hours=2)  # candle fechado há mais que isso = não alerta
ZRH = ZoneInfo(TZ_LOCAL)


def in_night_block(local: datetime) -> bool:
    start, end = (int(x[:2]) * 60 + int(x[3:]) for x in NIGHT_BLOCK)
    m = local.hour * 60 + local.minute
    return start <= m < end


def market_open_today(asset, local: datetime) -> bool:
    if asset.market == "crypto":
        return True
    wd = local.weekday()  # 0 = segunda
    if wd == 5:
        return False
    if wd == 6:  # domingo: só forex, a partir das 23:00 (abertura de Sydney/NY 17:00)
        return asset.market == "forex" and local.hour >= 23
    return True


def confidence(hist: dict | None) -> str | None:
    """Nota honesta a partir do histórico do modelo NAQUELE mercado."""
    if not hist or hist.get("n", 0) < 20:
        return "BAIXA"
    # precisa ter sido positivo no total E nos dois anos (treino e prova)
    if hist.get("avg", 0) <= 0 or hist.get("avg_1", 0) <= 0 or hist.get("avg_2", 0) <= 0:
        return "BAIXA"  # sem vantagem comprovada nesse mercado -> alerta com aviso e risco menor
    # ALTA só com amostra grande (50+ trades); amostra pequena fica em MÉDIA
    return "ALTA" if hist["avg"] >= 0.15 and hist["n"] >= 50 else "MÉDIA"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--state", default="state.json")
    ap.add_argument("--stats", default=os.path.join(os.path.dirname(__file__), "model_stats.json"))
    ap.add_argument("--dry-run", action="store_true", help="só mostra, não envia e-mail")
    ap.add_argument("--force", action="store_true", help="ignora o bloqueio noturno")
    ap.add_argument("--demo-bars", type=int, default=0,
                    help="teste: analisa os últimos N candles, ignorando memória e idade")
    a = ap.parse_args(argv)

    now = datetime.now(timezone.utc)
    local = now.astimezone(ZRH)
    print(f"Agora: {local:%Y-%m-%d %H:%M} (Suíça)")
    if in_night_block(local) and not a.force:
        print("Bloqueio noturno — nada a fazer.")
        return 0

    state = {}
    if os.path.exists(a.state):
        with open(a.state, encoding="utf-8") as f:
            state = json.load(f)
    with open(a.stats, encoding="utf-8") as f:
        stats = json.load(f)
    events = news.load()
    if events is not None:  # salvo junto da memória, para o briefing das 08:30
        with open(os.path.join(os.path.dirname(os.path.abspath(a.state)), "calendar.json"), "w",
                  encoding="utf-8") as f:
            json.dump([{**e, "time": e["time"].tz_convert(TZ_LOCAL).isoformat()} for e in events],
                      f, ensure_ascii=False, indent=0)

    found = []
    latest_close: dict[str, float] = {}
    for asset in WATCHLIST:
        if not market_open_today(asset, local):
            continue
        try:
            df = data.resample_4h(data.hourly(asset, 120), asset, now)
            if len(df) < 100:
                print(f"{asset.name}: poucos dados ({len(df)})")
                continue
            eng = Engine(df, data.daily(asset, 400), asset.tz)
        except Exception as e:  # noqa: BLE001
            print(f"{asset.name}: erro nos dados — {e}")
            continue
        latest_close[asset.name] = float(eng.c[-1])
        ends = df["end"]
        last = state.get(asset.name)
        new = [t for t in range(eng.n) if last is None or ends.iloc[t] > pd.Timestamp(last)]
        if last is None:
            new = new[-1:]
        if a.demo_bars:
            new = list(range(max(0, eng.n - a.demo_bars), eng.n))
        for t in (new if a.demo_bars else new[-3:]):
            if ends.iloc[t] < now - STALE_AFTER and not a.demo_bars:
                continue
            for fn in (sweep_idea, fvg_idea):
                try:
                    idea = fn(eng, t)
                except Exception:  # noqa: BLE001
                    traceback.print_exc()
                    continue
                if not idea:
                    continue
                hist = stats.get(idea.model, {}).get(asset.market)
                conf = confidence(hist)
                if conf == "BAIXA" and idea.model != "VARRIDA":
                    # FVG foi negativo em todos os mercados: fica desligado
                    print(f"{asset.name}: {idea.model} ignorado (sem vantagem histórica em {asset.market})")
                    continue
                idea.confidence = conf
                found.append((asset, idea, ends.iloc[t], hist))
        state[asset.name] = ends.iloc[-1].isoformat()
        print(f"{asset.name}: ok (último candle {ends.iloc[-1].tz_convert(TZ_LOCAL):%d/%m %H:%M})")

    rates = data.fx_rates(latest_close)
    sent = 0
    for asset, idea, bar_end, hist in found[:MAX_EMAILS_PER_RUN]:
        valid = None
        if idea.order == "LIMITE":
            valid = (bar_end + timedelta(hours=4 * FVG_VALID_BARS)).tz_convert(TZ_LOCAL)
            valid = f"{valid:%d/%m %H:%M}"
        subject, body = format_idea(asset, idea, "4H", rates, news.news_line(events, asset, now),
                                    hist, valid)
        print("\n" + "=" * 60 + f"\n{subject}\n{body}")
        if not a.dry_run:
            from mailer import send_email
            send_email(subject, body)
            sent += 1
    print(f"\nSetups: {len(found)} | e-mails enviados: {sent}")

    with open(a.state, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
