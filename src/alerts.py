"""Tamanho da posição e texto do e-mail de alerta (formato aprovado)."""

from __future__ import annotations

import math

from config import BALANCE_CHF, FALLBACK_CHF_USD, RISK_PCT, Asset
from strategy import Signal, fmt


def chf_usd(rates: dict[str, float]) -> float:
    """Quantos USD vale 1 franco suíço (o saldo da conta é em CHF)."""
    return rates.get("CHF") or FALLBACK_CHF_USD


def pip_size(asset: Asset) -> float:
    return 0.01 if asset.currency == "JPY" else 0.0001


def position(asset: Asset, sig: Signal, rates: dict[str, float]) -> tuple[str, float, float]:
    """Retorna (texto da posição, risco real em USD, % do saldo)."""
    pct = RISK_PCT[sig.confidence]
    risk_usd = BALANCE_CHF * chf_usd(rates) * pct / 100
    to_usd = rates.get(asset.currency)
    if to_usd is None:
        return "⚠️ sem cotação da moeda para calcular — confira manualmente", 0.0, pct
    loss_per_unit = sig.risk * to_usd  # USD perdidos por 1 unidade se bater o stop

    if asset.market == "forex":
        lots = math.floor(risk_usd / (loss_per_unit * 100_000) * 100) / 100
        if lots < 0.01:
            return "menor que 0.01 lote — risco abaixo do mínimo, considere pular", 0.0, pct
        real = lots * 100_000 * loss_per_unit
        return f"{lots:.2f} lote", real, pct
    if asset.market == "crypto":
        units = risk_usd / loss_per_unit
        dec = 4 if sig.entry > 100 else 2 if sig.entry > 1 else 0
        units = math.floor(units * 10**dec) / 10**dec
        real = units * loss_per_unit
        return f"{units:.{dec}f} {asset.name.split('/')[0]}", real, pct
    shares = math.floor(risk_usd / loss_per_unit)
    if shares < 1:
        return "menos de 1 ação cabe nesse risco — considere pular", 0.0, pct
    real = shares * loss_per_unit
    return f"{shares} ações", real, pct


def _dist(asset: Asset, a: float, b: float) -> str:
    d = b - a
    if asset.market == "forex":
        return f"{d / pip_size(asset):+.0f} pips"
    return f"{d / a * 100:+.2f}%"


def format_alert(asset: Asset, sig: Signal, tf: str, rates: dict[str, float],
                 news_line: str) -> tuple[str, str]:
    buy = sig.direction == "BUY"
    icon, word = ("🟢", "COMPRA") if buy else ("🔴", "VENDA")
    subject = f"{icon} {word} {asset.name} {tf} — Confiança {sig.confidence}"

    pos_txt, real_risk, pct = position(asset, sig, rates)
    tp1_note = " (projetado — sem zona à frente)" if sig.projected else ""
    inval_side = "abaixo" if buy else "acima"

    lines = [
        f"{icon} {word} — {asset.name} — {tf}",
        f"📍 Onde operar: {asset.tradingview} (TradingView)",
        f"Confiança: {sig.confidence} ({sig.score}/5)",
        "",
        f"Entrada:   {fmt(sig.entry)}",
        f"Stop:      {fmt(sig.stop)}  ({_dist(asset, sig.entry, sig.stop)})",
        f"TP1:       {fmt(sig.tp1)}  ({_dist(asset, sig.entry, sig.tp1)}) → R:R 1:{sig.rr1:.1f}{tp1_note}",
        f"TP2:       {fmt(sig.tp2)}  ({_dist(asset, sig.entry, sig.tp2)}) → R:R 1:{sig.rr2:.1f}",
        f"Posição:   {pos_txt}  → risco {real_risk / chf_usd(rates):.0f} CHF ({pct:g}%)",
        "",
        "Por quê:",
        *[f"• {r}" for r in sig.reasons],
        "",
        news_line,
        f"Invalidação: fechamento {tf} {inval_side} de {fmt(sig.stop)}",
        "",
        "Os preços vêm de fonte gratuita e podem diferir um pouco da sua corretora —",
        "confira no gráfico antes de entrar.",
        "",
        "Ferramenta de apoio — não é garantia de resultado.",
    ]
    return subject, "\n".join(lines)


# ---------------------------------------------------------------- modelos v2
MODEL_NAME = {"VARRIDA": "Varrida de liquidez", "VARRIDA_AMPLA": "Varrida ampla (sem filtro do diário)",
              "DONCHIAN": "Rompimento de 20 dias (Donchian)",
              "FVG": "Pullback no FVG"}
MARKET_NAME = {"forex": "forex", "crypto": "cripto", "us_stock": "ações EUA",
               "eu_stock": "ações Europa"}


def _dur(h: float) -> str:
    if h < 36:
        return f"~{max(1, round(h))} horas"
    return f"~{h / 24:.1f} dias".replace(".0 dias", " dias").replace(".", ",")


def timing_lines(hist: dict | None, bar_end, rr1: float | None = None) -> list[str]:
    """Estimativa de quando o TP1 costuma ser atingido (histórico do modelo/mercado)."""
    if not hist or "tp_h50" not in hist or bar_end is None:
        return []
    import pandas as pd

    from config import TZ_LOCAL
    t0 = pd.Timestamp(bar_end).tz_convert(TZ_LOCAL)
    med = t0 + pd.Timedelta(hours=hist["tp_h50"])
    late = t0 + pd.Timedelta(hours=hist["tp_h75"])
    dias = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
    fmt_t = lambda x: f"{dias[x.weekday()]} {x:%d/%m} ~{x:%H}h"  # noqa: E731
    out = [
        "",
        "⏱ QUANDO O ALVO COSTUMA SER ATINGIDO (histórico deste modelo neste mercado):",
        f"   • Nos trades que deram certo, metade chegou ao TP1 em até {_dur(hist['tp_h50'])}",
        f"     (o normal foi entre {_dur(hist['tp_h25'])} e {_dur(hist['tp_h75'])}).",
        f"   • Estimativa: por volta de {fmt_t(med)}; a maioria dos acertos até {fmt_t(late)}.",
    ]
    if rr1 is not None and rr1 >= 3.5:
        out.append(f"   • ⚠️ Este alvo está mais longe que o normal (R:R 1:{rr1:.1f}): tende a demorar "
                   "MAIS que essas médias.")
    if "sl_h50" in hist:
        out.append(f"   • Quando dá errado, o stop costuma ser atingido em {_dur(hist['sl_h50'])}.")
    out.append(f"   • Lembre: só ~{hist.get('win', 0):.0f}% dos sinais chegam ao alvo — deixe o stop e o "
               "TP colocados e não precisa ficar olhando o tempo todo.")
    out.append("   • Se passar bem desse prazo sem chegar perto do alvo, o trade perdeu força: reavalie.")
    return out


def max_leverage(entry: float, stop: float) -> int:
    """Alavancagem máxima para o stop ser atingido ANTES da liquidação (com folga de 20%
    para a margem de manutenção da corretora)."""
    dist = abs(entry - stop) / entry * 100
    return max(1, int(80 / dist)) if dist > 0 else 1


def leverage_lines(asset: Asset, idea) -> list[str]:
    """Só informativo, para cripto: o stop cripto costuma ficar a 4–8%, e com alavancagem
    alta a corretora liquida antes do stop."""
    if asset.market != "crypto":
        return []
    dist = abs(idea.entry - idea.stop) / idea.entry * 100
    lev = max_leverage(idea.entry, idea.stop)
    return [f"⚠️ Alavancagem: o stop está a {dist:.1f}% — use no máximo ~{lev}x para o stop funcionar",
            f"   (com mais que isso a corretora liquida antes do stop; ex.: 50x liquida com ~2% contra)"]


def format_idea(asset: Asset, idea, tf: str, rates: dict[str, float], news_line: str,
                hist: dict | None, valid_until: str | None = None,
                bar_end=None) -> tuple[str, str]:
    buy = idea.direction == "BUY"
    icon, word = ("🟢", "COMPRA") if buy else ("🔴", "VENDA")
    limit = idea.order == "LIMITE"
    subject = (f"{icon} {word}{' LIMITE' if limit else ''} {asset.name} {tf} — "
               f"{MODEL_NAME[idea.model]} — Confiança {idea.confidence}")
    pos_txt, real_risk, pct = position(asset, idea, rates)
    inval_side = "abaixo" if buy else "acima"

    lines = [
        f"{icon} {word} — {asset.name} — {tf}",
        f"📍 Onde operar: {asset.tradingview} (TradingView)",
        f"Modelo: {MODEL_NAME[idea.model]} · Confiança: {idea.confidence}",
    ]
    if hist and hist.get("n"):
        lines.append(f"Histórico do modelo ({MARKET_NAME[asset.market]}, 2 anos): "
                     f"{hist['n']} trades, acerto {hist['win']:.0f}%, média {hist['avg']:+.2f}R")
    if asset.market == "crypto":
        lines.append("💡 Cripto se move em bloco: se chegarem vários sinais de cripto juntos, eles são")
        lines.append("   quase a mesma aposta — considere entrar em no máximo 2–3 ao mesmo tempo.")
    if idea.confidence == "BAIXA":
        lines.append("⚠️ ATENÇÃO: no backtest este modelo NÃO teve vantagem neste mercado.")
        lines.append("   Trate como ideia para estudar; risco reduzido para 0,25%.")
    lines += [
        "",
        f"Ordem:     {'LIMITE (pendente)' if limit else 'A MERCADO (agora)'}",
        f"Entrada:   {fmt(idea.entry)}",
        f"Stop:      {fmt(idea.stop)}  ({_dist(asset, idea.entry, idea.stop)})",
        f"TP1:       {fmt(idea.tp1)}  ({_dist(asset, idea.entry, idea.tp1)}) → R:R 1:{idea.rr1:.1f}",
        f"TP2:       {fmt(idea.tp2)}  ({_dist(asset, idea.entry, idea.tp2)}) → R:R 1:{idea.rr2:.1f}",
        f"Posição:   {pos_txt}  → risco {real_risk / chf_usd(rates):.0f} CHF ({pct:g}%)",
        *leverage_lines(asset, idea),
        *timing_lines(hist, bar_end, idea.rr1),
        "",
        "Por quê:",
        *[f"• {r}" for r in idea.reasons],
        "",
        news_line,
    ]
    if limit:
        lines.append(f"Validade: até {valid_until} (Suíça). Cancele a ordem se um candle {tf} "
                     f"fechar {inval_side} de {fmt(idea.cancel_level)} antes de ser executada.")
    lines.append(f"Invalidação: stop em {fmt(idea.stop)}")
    lines += [
        "",
        "Os preços vêm de fonte gratuita e podem diferir um pouco da sua corretora —",
        "confira no gráfico antes de entrar. A decisão é sua.",
        "",
        "Ferramenta de apoio — não é garantia de resultado.",
    ]
    return subject, "\n".join(lines)
