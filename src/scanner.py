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
from models import FVG_VALID_BARS, donchian_idea, fvg_idea, sweep_idea, wide_sweep_idea
from strategy import Engine, fmt

MAX_EMAILS_PER_RUN = 8
MAX_DONCHIAN_EMAILS = 3  # cripto rompe em bloco: no máximo 3 e-mails, o resto vai listado
DONCHIAN_MAX_HOLD = 90  # mesmo limite do backtest (90 candles 4h)
STALE_AFTER = timedelta(hours=2)  # candle fechado há mais que isso = não alerta
ZRH = ZoneInfo(TZ_LOCAL)


def in_night_block(local: datetime) -> bool:
    start, end = (int(x[:2]) * 60 + int(x[3:]) for x in NIGHT_BLOCK)
    m = local.hour * 60 + local.minute
    return start <= m < end


def market_open_today(asset, local: datetime) -> bool:
    if asset.weekend_only:  # criptos extras: só sábado e domingo
        return local.weekday() >= 5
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


MORNING_MAX_AGE = timedelta(hours=8)  # na análise da manhã, olha candles da madrugada


def night_check(idea, h1: pd.DataFrame, bar_end: pd.Timestamp) -> tuple[str, str]:
    """Sinal de um candle da madrugada: ainda vale? Usa os candles de 1h depois dele."""
    after = h1[h1.index >= bar_end]
    bull = idea.direction == "BUY"
    if len(after):
        if (bull and after["low"].min() <= idea.stop) or (not bull and after["high"].max() >= idea.stop):
            return "done", "já bateu no stop durante a madrugada"
        if (bull and after["high"].max() >= idea.tp1) or (not bull and after["low"].min() <= idea.tp1):
            return "done", "já chegou no alvo (TP1) durante a madrugada"
        price = float(after["close"].iloc[-1])
    else:
        price = idea.entry
    moved = ((price - idea.entry) if bull else (idea.entry - price)) / idea.risk
    when = bar_end.tz_convert(TZ_LOCAL)
    note = (f"🌙 SINAL DA MADRUGADA — o candle 4h fechou às {when:%H:%M}.\n"
            f"   Preço agora: {fmt(price)} ({moved:+.1f}R desde a entrada sugerida).")
    if moved > 0.5:
        note += "\n   O preço já andou a favor: entrar agora tem R:R pior. Considere esperar um recuo ou pular."
    elif moved < -0.5:
        note += "\n   O preço já andou contra, perto do stop: cuidado, confira o gráfico antes."
    return "ok", note


def morning_summary(local: datetime, analyzed: int, found: list, expired: list) -> tuple[str, str]:
    n = len(found)
    subject = (f"☀️ Análise da manhã {local:%d/%m} — "
               + (f"{n} oportunidade{'s' if n != 1 else ''}" if n else "nenhuma oportunidade"))
    lines = [f"☀️ ANÁLISE DA MANHÃ — {local:%d/%m %H:%M} (Suíça)",
             f"Ativos analisados: {analyzed} (forex, cripto, ações EUA/NYSE, ações Europa)", ""]
    if found:
        lines.append("Oportunidades (cada uma chegou num e-mail separado com todos os detalhes):")
        for asset, idea, _, _, _ in found:
            side = "🟢 COMPRA" if idea.direction == "BUY" else "🔴 VENDA"
            lines.append(f"• {side} {asset.name} — confiança {idea.confidence}")
    else:
        lines.append("Nenhum setup nos candles de 4h que fecharam desde ontem à noite.")
        lines.append("Dia sem pressa: não force trades.")
    if expired:
        lines += ["", "Sinais da madrugada que já NÃO valem mais:"]
        for asset, idea, why in expired:
            side = "compra" if idea.direction == "BUY" else "venda"
            lines.append(f"• {asset.name} ({side}): {why}")
    lines += ["", "Próximas análises de hoje (fechamento dos candles de 4h):",
              "• Forex: 07:05, 11:05, 15:05, 19:05, 23:05",
              "• Cripto: 09:05, 13:05, 17:05, 21:05",
              "• Ações Europa: ~13:20, ~17:20, ~17:50",
              "• Ações EUA (NYSE): 20:05, 22:05",
              "", "Briefing de notícias: por volta das 08:11."]
    return subject, "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--state", default="state.json")
    ap.add_argument("--stats", default=os.path.join(os.path.dirname(__file__), "model_stats.json"))
    ap.add_argument("--dry-run", action="store_true", help="só mostra, não envia e-mail")
    ap.add_argument("--force", action="store_true", help="ignora o bloqueio noturno")
    ap.add_argument("--demo-bars", type=int, default=0,
                    help="teste: analisa os últimos N candles, ignorando memória e idade")
    ap.add_argument("--morning", action="store_true", help="teste: força a análise da manhã")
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
    # Análise da manhã: dias úteis, na rodada das 06:xx, uma vez por dia.
    # Inclui os candles que fecharam durante o bloqueio noturno.
    today = f"{local:%Y-%m-%d}"
    # (até as 07:59, caso o GitHub atrase a rodada das 06:05)
    morning = a.morning or (local.weekday() < 5 and local.hour in (6, 7)
                            and state.get("_morning") != today)
    if morning:
        print("☀️ Análise da manhã")
    events = news.load()
    if events is not None:  # salvo junto da memória, para o briefing das 08:30
        with open(os.path.join(os.path.dirname(os.path.abspath(a.state)), "calendar.json"), "w",
                  encoding="utf-8") as f:
            json.dump([{**e, "time": e["time"].tz_convert(TZ_LOCAL).isoformat()} for e in events],
                      f, ensure_ascii=False, indent=0)

    found = []
    expired: list = []
    analyzed = 0
    latest_close: dict[str, float] = {}
    for asset in WATCHLIST:
        if not market_open_today(asset, local):
            continue
        last = state.get(asset.name)
        if last and not morning and not a.demo_bars:
            if pd.Timestamp(last) >= data.expected_last_end(asset, now):
                continue  # nenhum candle novo fechou: não baixa nada (economiza GitHub)
        try:
            h1 = data.hourly(asset, 120)
            df = data.resample_4h(h1, asset, now)
            if len(df) < 100:
                print(f"{asset.name}: poucos dados ({len(df)})")
                continue
            eng = Engine(df, data.daily(asset, 400), asset.tz)
        except Exception as e:  # noqa: BLE001
            print(f"{asset.name}: erro nos dados — {e}")
            continue
        latest_close[asset.name] = float(eng.c[-1])
        analyzed += 1
        ends = df["end"]
        last = state.get(asset.name)
        new = [t for t in range(eng.n) if last is None or ends.iloc[t] > pd.Timestamp(last)]
        if last is None:
            new = new[-1:]
        if a.demo_bars:
            new = list(range(max(0, eng.n - a.demo_bars), eng.n))
        for t in (new if a.demo_bars else new[-3:]):
            max_age = MORNING_MAX_AGE if morning else STALE_AFTER
            if ends.iloc[t] < now - max_age and not a.demo_bars:
                continue
            for fn in (sweep_idea, wide_sweep_idea, fvg_idea, donchian_idea):
                try:
                    idea = fn(eng, t)
                except Exception:  # noqa: BLE001
                    traceback.print_exc()
                    continue
                if not idea:
                    continue
                if idea.model == "DONCHIAN" and asset.market != "crypto":
                    continue  # Donchian foi pesquisado e aprovado só para cripto
                hist = stats.get(idea.model, {}).get(asset.market)
                conf = confidence(hist)
                if conf == "BAIXA" and idea.model != "VARRIDA":
                    # modelos extras (FVG, Varrida ampla) só alertam onde o histórico é positivo
                    print(f"{asset.name}: {idea.model} ignorado (sem vantagem histórica em {asset.market})")
                    continue
                if idea.model == "DONCHIAN":
                    # igual ao backtest: 1 trade por vez por moeda — só manda outro sinal
                    # depois que o anterior bateu no stop ou no alvo
                    opened = state.setdefault("_donchian_open", {})
                    op = opened.get(asset.name)
                    if op:
                        since = pd.Timestamp(op["since"])
                        after = df[(df["end"] > since) & (df["end"] <= ends.iloc[t])]
                        if op["dir"] == "BUY":
                            done = (after["low"] <= op["stop"]).any() or (after["high"] >= op["tp1"]).any()
                        else:
                            done = (after["high"] >= op["stop"]).any() or (after["low"] <= op["tp1"]).any()
                        if done or len(after) >= DONCHIAN_MAX_HOLD:
                            opened.pop(asset.name)
                        else:
                            continue
                    opened[asset.name] = {"dir": idea.direction, "stop": float(idea.stop),
                                          "tp1": float(idea.tp1), "since": ends.iloc[t].isoformat()}
                idea.confidence = conf
                note = None
                if morning and ends.iloc[t] < now - STALE_AFTER:
                    status, note = night_check(idea, h1, ends.iloc[t])
                    if status == "done":
                        expired.append((asset, idea, note))
                        continue
                found.append((asset, idea, ends.iloc[t], hist, note))
        state[asset.name] = ends.iloc[-1].isoformat()
        print(f"{asset.name}: ok (último candle {ends.iloc[-1].tz_convert(TZ_LOCAL):%d/%m %H:%M})")

    rates = data.fx_rates(latest_close)
    sent = 0
    donch = [x for x in found if x[1].model == "DONCHIAN"]
    others = [x for x in found if x[1].model != "DONCHIAN"]
    send_list = others[:MAX_EMAILS_PER_RUN] + donch[:MAX_DONCHIAN_EMAILS]
    extra_donch = donch[MAX_DONCHIAN_EMAILS:]
    last_donch = donch[:MAX_DONCHIAN_EMAILS][-1] if donch else None
    for asset, idea, bar_end, hist, note in send_list:
        valid = None
        if idea.order == "LIMITE":
            valid = (bar_end + timedelta(hours=4 * FVG_VALID_BARS)).tz_convert(TZ_LOCAL)
            valid = f"{valid:%d/%m %H:%M}"
        subject, body = format_idea(asset, idea, "4H", rates, news.news_line(events, asset, now),
                                    hist, valid, bar_end=bar_end)
        if note:
            body = note + "\n\n" + body
        if extra_donch and last_donch is not None and idea is last_donch[1]:
            names = ", ".join(f"{'🟢' if x[1].direction == 'BUY' else '🔴'} {x[0].name}" for x in extra_donch)
            body += (f"\n\n📋 Outras {len(extra_donch)} criptos também romperam agora (mesma estratégia, "
                     f"mesma direção do mercado): {names}.\nNão mandei e-mail de cada uma — "
                     "é quase a mesma aposta. Se quiser, me peça a análise de alguma.")
        print("\n" + "=" * 60 + f"\n[candle 4h fechado em {bar_end.tz_convert(TZ_LOCAL):%a %d/%m %H:%M}]"
              f"\n{subject}\n{body}")
        if not a.dry_run:
            from mailer import send_email
            send_email(subject, body)
            sent += 1
    print(f"\nSetups: {len(found)} | e-mails enviados: {sent}")

    if morning:
        subject, body = morning_summary(local, analyzed, found, expired)
        print("\n" + "=" * 60 + f"\n{subject}\n{body}")
        if not a.dry_run:
            from mailer import send_email
            send_email(subject, body)
            state["_morning"] = today

    with open(a.state, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
