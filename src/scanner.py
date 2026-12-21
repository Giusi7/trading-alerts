"""Scanner ao vivo: roda de hora em hora no GitHub e manda e-mail quando
um modelo APROVADO aparece num candle de 4h que ACABOU de fechar.
  • Gestão (portfolio.py): até 12 sinais/mês, só ALTA/MÉDIA, sem acumular a mesma aposta,
    pausa se o mês fechar -5R, relatório mensal com o resultado real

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
import portfolio
from config import ALEX_G_ZONA_DIARIO, BALANCE_CHF, LOSS_STREAK_ALERT, MONTH_STOP_R, PAUSED_UNTIL, EXTRA_CRYPTO_EVERY_DAY, NIGHT_BLOCK, RISK_PCT, TZ_LOCAL, WATCHLIST, risk_pct
import alexg
import models
from models import FVG_VALID_BARS, donchian_idea, fvg_idea, sweep_idea, wide_sweep_idea
from strategy import Engine, fmt

MAX_EMAILS_PER_RUN = 8
STALE_AFTER = timedelta(hours=4)  # candle fechado há mais que isso = não alerta
# (4h = 1 candle: o GitHub às vezes fica 3h+ sem rodar; assim nenhum candle escapa —
#  sinais atrasados passam pelo night_check, que só envia se o setup ainda vale)
LATE_AFTER = timedelta(hours=2)  # passou disso: confere se o sinal ainda vale antes de mandar
ZRH = ZoneInfo(TZ_LOCAL)


def in_night_block(local: datetime) -> bool:
    start, end = (int(x[:2]) * 60 + int(x[3:]) for x in NIGHT_BLOCK)
    m = local.hour * 60 + local.minute
    return start <= m < end


def is_paused(asset, local: datetime) -> bool:
    until = PAUSED_UNTIL.get(asset.name)
    return bool(until) and local.date() < datetime.fromisoformat(until).date()


def market_open_today(asset, local: datetime) -> bool:
    if asset.weekend_only and not EXTRA_CRYPTO_EVERY_DAY:  # criptos extras: só sábado e domingo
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


def night_check(idea, h1: pd.DataFrame, bar_end: pd.Timestamp,
                late: bool = False) -> tuple[str, str]:
    """Sinal de um candle antigo (madrugada ou rodada atrasada do GitHub): ainda vale?
    Usa os candles de 1h depois dele."""
    quando = "desde o fechamento do candle" if late else "durante a madrugada"
    after = h1[h1.index >= bar_end]
    bull = idea.direction == "BUY"
    if len(after):
        if (bull and after["low"].min() <= idea.stop) or (not bull and after["high"].max() >= idea.stop):
            return "done", f"já bateu no stop {quando}"
        if (bull and after["high"].max() >= idea.tp1) or (not bull and after["low"].min() <= idea.tp1):
            return "done", f"já chegou no alvo (TP1) {quando}"
        price = float(after["close"].iloc[-1])
    else:
        price = idea.entry
    moved = ((price - idea.entry) if bull else (idea.entry - price)) / idea.risk
    when = bar_end.tz_convert(TZ_LOCAL)
    head = ("⏰ SINAL ATRASADO — o GitHub atrasou a análise" if late else "🌙 SINAL DA MADRUGADA")
    note = (f"{head} — o candle 4h fechou às {when:%H:%M}.\n"
            f"   Preço agora: {fmt(price)} ({moved:+.1f}R desde a entrada sugerida).")
    if moved > 0.5:
        note += "\n   O preço já andou a favor: entrar agora tem R:R pior. Considere esperar um recuo ou pular."
    elif moved < -0.5:
        note += "\n   O preço já andou contra, perto do stop: cuidado, confira o gráfico antes."
    return "ok", note


def morning_summary(local: datetime, analyzed: int, found: list, expired: list,
                    status: str = "") -> tuple[str, str]:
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
    if status:
        lines += ["", status]
    lines += ["", "Próximas análises de hoje (fechamento dos candles de 4h):",
              "• Forex: ~07:17, ~11:17, ~15:17, ~19:17, ~23:17",
              "• Cripto: ~09:17, ~13:17, ~17:17, ~21:17",
              "• Ações Europa: ~13:47, ~17:47, ~18:17",
              "• Ações EUA (NYSE): ~19:47, ~22:17",
              "", "Briefing de notícias: por volta das 08:11."]
    return subject, "\n".join(lines)


def _status_text(state: dict, month: str) -> str:
    opened = portfolio.open_trades(state)
    txt = portfolio.status_line(state, month)
    if opened:
        txt += "\nTrades abertos: " + ", ".join(
            f"{t['asset']} ({'compra' if t['dir'] == 'BUY' else 'venda'})" for t in opened)
    return txt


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
    # (até as 07:59, caso o GitHub atrase ou descarte as rodadas das 06:17/06:47)
    morning = a.morning or (local.weekday() < 5 and local.hour in (6, 7)
                            and state.get("_morning") != today)
    if morning:
        print("☀️ Análise da manhã")
    month = portfolio.month_key(local)
    portfolio.migrate_legacy(state)
    events = news.load()
    if events is not None:  # salvo junto da memória, para o briefing das 08:30
        with open(os.path.join(os.path.dirname(os.path.abspath(a.state)), "calendar.json"), "w",
                  encoding="utf-8") as f:
            json.dump([{**e, "time": e["time"].tz_convert(TZ_LOCAL).isoformat()} for e in events],
                      f, ensure_ascii=False, indent=0)

    found = []
    closed_now: list = []  # trades acompanhados que fecharam nesta rodada (aviso por e-mail)
    expired: list = []
    analyzed = 0
    latest_close: dict[str, float] = {}
    for asset in WATCHLIST:
        if not market_open_today(asset, local):
            continue
        if is_paused(asset, local):
            for t in portfolio.cancel_open(state, asset.name, now):
                print(f"{asset.name}: em pausa até {PAUSED_UNTIL[asset.name]} — trade {t['dir']} cancelado "
                      "no rastreador (não conta no mês)")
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
            daily_df = data.daily(asset, 400)
            eng = Engine(df, daily_df, asset.tz)
        except Exception as e:  # noqa: BLE001
            print(f"{asset.name}: erro nos dados — {e}")
            continue
        latest_close[asset.name] = float(eng.c[-1])
        analyzed += 1
        for t in portfolio.resolve(state, asset, df, now):  # fecha trades que bateram stop/alvo
            closed_now.append(t)
            r_txt = "R não calculado (trade da memória antiga)" if t["r"] is None else f"{t['r']:+.2f}R"
            print(f"{asset.name}: trade {t['dir']} [{t['model']}] fechou em {t['outcome']} ({r_txt})")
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
                if portfolio.tier(idea.model, conf, idea.direction) is None:
                    # só entra modelo aprovado no backtest (ALTA/MÉDIA); FVG, Varrida ampla,
                    # Donchian de COMPRA e qualquer combinação sem vantagem comprovada não alertam
                    print(f"{asset.name}: {idea.model} {idea.direction} ignorado "
                          f"(confiança {conf} em {asset.market})")
                    continue
                if idea.model == "VARRIDA" and asset.market == "forex":
                    models.annotate_pd_sess(idea, eng, t)  # etiqueta PD+SESS
                    if conf == "ALTA" and idea.tags.get("pd_sess"):
                        # MUITO ALTA (muito_alta_research, dez/2026): usa o histórico desse subconjunto
                        conf = "MUITO ALTA"
                        hist = {**(hist or {}), **stats.get("VARRIDA_PDSESS", {}).get("forex", {})}
                if (ALEX_G_ZONA_DIARIO and idea.model == "VARRIDA"
                        and asset.market in ("forex", "eu_stock")):
                    try:  # etiqueta informativa: nunca pode derrubar o sinal
                        alexg.annotate(idea, daily_df, ends.iloc[t])
                    except Exception:  # noqa: BLE001
                        traceback.print_exc()
                if (asset.market == "crypto" and conf == "MÉDIA"
                        and models.donchian_alta(eng, t, idea)):
                    # subconjunto aprovado como ALTA (crypto_alta_research): usa o histórico dele
                    conf = "ALTA"
                    hist = {**(hist or {}), **stats.get("DONCHIAN_ALTA", {}).get("crypto", {})}
                idea.confidence = conf
                note = None
                if ends.iloc[t] < now - LATE_AFTER:
                    status, note = night_check(idea, h1, ends.iloc[t], late=not morning)
                    if status == "done":
                        if morning:
                            expired.append((asset, idea, note))
                        else:
                            print(f"{asset.name}: sinal atrasado não enviado ({note})")
                        continue
                found.append((asset, idea, ends.iloc[t], hist, note))
        state[asset.name] = ends.iloc[-1].isoformat()
        print(f"{asset.name}: ok (último candle {ends.iloc[-1].tz_convert(TZ_LOCAL):%d/%m %H:%M})")

    rates = data.fx_rates(latest_close)
    fx = state.setdefault("_fx", {})  # guarda a última cotação de cada moeda (para o saldo em CHF)
    fx.update(rates)
    rates = dict(fx)

    # ---- aviso de fechamento: um e-mail curto por trade que bateu no stop/alvo
    for t in closed_now:
        subject, body = portfolio.close_alert(t, state, month, BALANCE_CHF)
        print("\n" + "=" * 60 + f"\n{subject}\n{body}")
        if not a.dry_run:
            from mailer import send_email
            send_email(subject, body)

    # ---- alarme de sequência ruim (pedido do usuário, 21/12/2026): só avisa, não para nada
    streak = portfolio.loss_streak(state)
    if streak < state.get("_streak_sent", 0):
        state["_streak_sent"] = 0  # a sequência acabou (veio um ganho)
    if closed_now and streak >= LOSS_STREAK_ALERT and streak > state.get("_streak_sent", 0):
        subject = f"⚠️ ALARME — {streak} stops seguidos: hora de reavaliar"
        body = (f"Os últimos {streak} sinais do sistema fecharam com perda, um atrás do outro.\n"
                "O sistema NÃO parou: os sinais continuam chegando normalmente.\n\n"
                "O que combinamos:\n"
                "• Antes de entrar no próximo trade, pare e converse comigo (Claude) para reavaliar.\n"
                "• Pense em baixar o risco por trade até a sequência acabar.\n"
                "• Nada de trade de vingança para recuperar.\n\n"
                "Sequências de stops fazem parte desta estratégia (ela acerta 30–40% das vezes),\n"
                "mas é a hora de proteger a conta.\n"
                "Ferramenta de apoio — não é garantia de resultado.")
        print("\n" + "=" * 60 + f"\n{subject}\n{body}")
        if not a.dry_run:
            from mailer import send_email
            send_email(subject, body)
            state["_streak_sent"] = streak

    # ---- aviso único quando a pausa do mês começa (pedido do usuário, 16/12/2026)
    realized = portfolio.month_realized_r(state, month)
    if closed_now and realized <= MONTH_STOP_R and state.get("_pause_sent") != month:
        subject = f"⏸ PAUSA DO MÊS — alertas parados até o fim de {local:%m/%Y}"
        body = (f"Os trades fechados deste mês somam {realized:+.1f}R (limite {MONTH_STOP_R:+.0f}R).\n"
                "Pela regra de segurança, o sistema NÃO manda sinais novos até o dia 1º do mês que vem.\n"
                "Trades que já estão abertos continuam sendo acompanhados (e o aviso de fechamento chega).\n\n"
                "É um freio para meses ruins: descansar, revisar e voltar no mês seguinte.\n"
                "Ferramenta de apoio — não é garantia de resultado.")
        print("\n" + "=" * 60 + f"\n{subject}\n{body}")
        if not a.dry_run:
            from mailer import send_email
            send_email(subject, body)
            state["_pause_sent"] = month

    # ---- gestão: 1 sinal por ativo (o do candle mais recente), melhores primeiro, e as regras
    # de cota/exposição do portfolio.py. Só o que passar vira e-mail (e fica registrado).
    best: dict[str, tuple] = {}
    for x in found:
        if x[0].name not in best or x[2] > best[x[0].name][2]:
            best[x[0].name] = x
    ranked = sorted(best.values(), key=lambda x: (
        portfolio.tier(x[1].model, x[1].confidence, x[1].direction) != "A", -((x[3] or {}).get("avg", 0))))
    accepted, rejected, status_of = [], [], {}
    for x in ranked:
        asset, idea, bar_end, hist, _ = x
        why = portfolio.admit(state, asset, idea, portfolio.tier(idea.model, idea.confidence, idea.direction), month)
        if why:
            print(f"{asset.name}: sinal {idea.model} ({idea.confidence}) NÃO enviado — {why}")
            rejected.append(x)
            continue
        portfolio.record(state, asset, idea, bar_end, hist, risk_pct(asset, idea.confidence), now)
        status_of[id(idea)] = portfolio.status_line(state, month)
        accepted.append(x)

    sent = 0
    extra_donch = [x for x in rejected if x[1].model == "DONCHIAN"]
    last_donch = next((x for x in reversed(accepted) if x[1].model == "DONCHIAN"), None)
    for asset, idea, bar_end, hist, note in accepted[:MAX_EMAILS_PER_RUN]:
        valid = None
        if idea.order == "LIMITE":
            valid = (bar_end + timedelta(hours=4 * FVG_VALID_BARS)).tz_convert(TZ_LOCAL)
            valid = f"{valid:%d/%m %H:%M}"
        subject, body = format_idea(asset, idea, "4H", rates, news.news_line(events, asset, now),
                                    hist, valid, bar_end=bar_end)
        head = body.split("\n")
        head.insert(2, status_of[id(idea)])  # logo abaixo do título e do "Onde operar"
        body = "\n".join(head)
        if note:
            body = note + "\n\n" + body
        if extra_donch and last_donch is not None and idea is last_donch[1]:
            names = ", ".join(f"{'🟢' if x[1].direction == 'BUY' else '🔴'} {x[0].name}" for x in extra_donch)
            body += (f"\n\n📋 Outras {len(extra_donch)} criptos também romperam agora, mas não mandei "
                     f"e-mail (já tem aposta parecida aberta ou a cota foi atingida): {names}.")
        print("\n" + "=" * 60 + f"\n[candle 4h fechado em {bar_end.tz_convert(TZ_LOCAL):%a %d/%m %H:%M}]"
              f"\n{subject}\n{body}")
        if not a.dry_run:
            from mailer import send_email
            send_email(subject, body)
            sent += 1
    found = accepted
    print(f"\nSetups: {len(best)} | aprovados: {len(accepted)} | e-mails enviados: {sent}")

    # ---- relatório do mês anterior (uma vez, no 1º dia útil de rodada do mês novo)
    prev = portfolio.month_key(local.replace(day=1) - timedelta(days=1))
    if state.get("_report_sent") != prev and portfolio.month_trades(state, prev):
        subject, body = portfolio.monthly_report(state, prev, BALANCE_CHF)
        print("\n" + "=" * 60 + f"\n{subject}\n{body}")
        if not a.dry_run:
            from mailer import send_email
            send_email(subject, body)
            state["_report_sent"] = prev

    if morning:
        subject, body = morning_summary(local, analyzed, found, expired, _status_text(state, month))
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
