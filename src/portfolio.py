"""Gestão dos sinais: cota mensal, exposição, acompanhamento dos resultados e relatório.

Regras (pedidas pelo dono da conta):
  • Só alerta modelos com vantagem comprovada no backtest (confiança ALTA ou MÉDIA).
    FVG e Varrida ampla não alertam mais.
  • Até MONTHLY_LIMIT (12) sinais por mês; MÉDIA só até o MEDIA_UNTIL-ésimo. Depois do
    limite, só ALTA com R:R mínimo de 1:2.5.
  • Sem acumular a mesma aposta: 1 trade por ativo, 1 por moeda/direção no forex,
    no máximo MAX_OPEN_TRADES abertos (e MAX_OPEN_CRYPTO criptos).
  • Se o mês já fechou -5R (≈ -10% com risco de 2%), pausa os alertas até o mês seguinte.
  • Cada sinal enviado é acompanhado até o stop/alvo, com as mesmas regras do backtest
    (saída no TP1, custos descontados), para comparar o resultado real com o histórico.
"""

from __future__ import annotations

import pandas as pd

from config import (label, ALL_ALTA, CRYPTO_ONLY_MAIN, CRYPTO_PAUSED, EU_STOCKS_PAUSED, BEYOND_LIMIT_MIN_RR, MAX_OPEN_CRYPTO, MAX_OPEN_TRADES, MEDIA_UNTIL, RISK_PCT, SEND_MEDIA,
                    MONTH_STOP_R, MONTHLY_LIMIT, TZ_LOCAL)
from research import cost_price
from strategy import fmt

APPROVED_MODELS = {"VARRIDA", "DONCHIAN"}
MAX_HOLD = 90  # candles de 4h (igual ao backtest)
KEEP_TRADES = 400


def migrate_legacy(state: dict) -> None:
    """Passa os Donchian abertos da memória antiga (_donchian_open) para o acompanhamento novo.
    Contam para exposição, mas não para a cota do mês (foram enviados antes das regras novas)."""
    for name, op in list(state.pop("_donchian_open", {}).items()):
        state.setdefault("_trades", []).append({
            "asset": name, "market": "crypto", "model": "DONCHIAN", "dir": op["dir"], "entry": None,
            "stop": op["stop"], "tp1": op["tp1"], "rr1": None, "risk_pct": 0.5, "since": op["since"],
            "opened": "", "status": "open", "r": None, "closed": None, "outcome": None})


def month_key(ts) -> str:
    return f"{ts:%Y-%m}"


def tier(model: str, conf: str | None, direction: str | None = None) -> str | None:
    """'A' (ALTA), 'B' (MÉDIA) ou None (não alerta).

    Donchian de COMPRA não alerta: em 2 anos (research_freqtrade, 2369 trades) a compra deu
    -0.07R (1º ano -0.12R, 2º ano -0.02R) e a vantagem do modelo vem toda da VENDA (+0.18R).
    Regra do projeto: só alerta o que tem média positiva no total e nos dois anos."""
    if model not in APPROVED_MODELS:
        return None
    if model == "DONCHIAN" and direction == "BUY":
        return None
    return {"MUITO ALTA": "A", "ALTA": "A", "MÉDIA": "B"}.get(conf or "")


# ---------------------------------------------------------------- exposição
def exposure(asset_name: str, direction: str) -> dict[str, int]:
    """EUR/USD COMPRA = comprado em EUR (+1) e vendido em USD (-1)."""
    base, quote = asset_name.split("/")
    s = 1 if direction == "BUY" else -1
    return {base: s, quote: -s}


def open_trades(state: dict) -> list[dict]:
    return [t for t in state.get("_trades", []) if t["status"] == "open"]


def is_alta(t: dict) -> bool:
    if t.get("conf"):
        return t["conf"] in ("ALTA", "MUITO ALTA")
    return t.get("risk_pct", 0) >= 2.0  # trades antigos, sem o campo "conf" (ALTA era 2%)


def conflict(state: dict, asset, direction: str, alta_only: bool = False,
             extra: int = 0) -> str | None:
    """alta_only: para sinais ALTA só contam os trades ALTA abertos (os MÉDIA não ocupam vaga
    de um ALTA — o usuário opera só os ALTA)."""
    opened = open_trades(state)
    if alta_only:
        opened = [t for t in opened if is_alta(t)]
    if any(t["asset"] == asset.name for t in opened):
        return "já há trade aberto neste ativo"
    if alta_only and ALL_ALTA:
        return None  # todas as ALTA/MUITO ALTA passam: sem limite de abertos nem trava de moeda
    if len(opened) >= MAX_OPEN_TRADES + extra:
        return f"já há {len(opened)} trades abertos (limite {MAX_OPEN_TRADES + extra})"
    if asset.market == "forex":
        new = exposure(asset.name, direction)
        for t in opened:
            if t["market"] != "forex":
                continue
            for ccy, sign in exposure(t["asset"], t["dir"]).items():
                if new.get(ccy) == sign:
                    lado = "comprada" if sign > 0 else "vendida"
                    return f"já há posição {lado} em {ccy} ({t['asset']}): seria a mesma aposta"
    if asset.market == "crypto" and sum(t["market"] == "crypto" for t in opened) >= MAX_OPEN_CRYPTO + extra:
        return f"já há {MAX_OPEN_CRYPTO} criptos abertas (se movem em bloco)"
    return None


# ---------------------------------------------------------------- cota do mês
def month_trades(state: dict, month: str, field: str = "opened") -> list[dict]:
    return [t for t in state.get("_trades", []) if (t.get(field) or "").startswith(month)
            and t.get("outcome") != "CANCELADO"]


def cancel_open(state: dict, asset_name: str, now) -> list[dict]:
    """Ativo posto em pausa: o trade aberto dele sai do rastreador (libera a vaga, não conta no mês)."""
    out = []
    for t in state.get("_trades", []):
        if t["status"] == "open" and t["asset"] == asset_name:
            t["status"], t["outcome"], t["r"] = "closed", "CANCELADO", None
            t["closed"] = pd.Timestamp(now).isoformat()
            out.append(t)
    return out


def loss_streak(state: dict) -> int:
    """Quantos trades fechados seguidos (os mais recentes) terminaram com perda."""
    closed = sorted((t for t in state.get("_trades", []) if t.get("status") == "closed"
                     and t.get("r") is not None and t.get("outcome") != "CANCELADO"),
                    key=lambda t: t.get("closed") or "")
    n = 0
    for t in reversed(closed):
        if t["r"] >= 0:
            break
        n += 1
    return n


def month_realized_r(state: dict, month: str) -> float:
    return sum(t["r"] for t in month_trades(state, month, "closed") if t.get("r") is not None)


def admit(state: dict, asset, idea, tr: str, month: str) -> str | None:
    """None = pode enviar; texto = motivo de não enviar."""
    if asset.market == "eu_stock" and EU_STOCKS_PAUSED:
        return "ações Europa em pausa (EU_STOCKS_PAUSED=True): foco só no forex"
    if asset.market == "crypto" and CRYPTO_PAUSED:
        return "cripto em pausa (CRYPTO_PAUSED=True): investigação em andamento"
    if asset.market == "crypto" and CRYPTO_ONLY_MAIN and getattr(asset, "weekend_only", False):
        return "cripto fora das 25 principais (CRYPTO_ONLY_MAIN=True)"
    if tr == "B" and not SEND_MEDIA:
        return "MÉDIA desligado (SEND_MEDIA=False): só ALTA e MUITO ALTA são enviados"
    realized = month_realized_r(state, month)
    if realized <= MONTH_STOP_R:
        return f"pausa do mês: já fechou {realized:+.1f}R (limite {MONTH_STOP_R:+.0f}R)"
    trades = month_trades(state, month)
    if asset.market != "crypto":
        # forex é o foco nº 1: sinais de cripto não ocupam as vagas do mês do forex/ações
        trades = [t for t in trades if t["market"] != "crypto"]
    n = len(trades)
    if tr == "B" and any(is_alta(t) for t in open_trades(state)):
        return "prioridade ALTA: MÉDIA só é enviado quando não há nenhum trade ALTA aberto"
    if tr == "B" and n >= MEDIA_UNTIL:
        return f"cota: sinais MÉDIA só até o {MEDIA_UNTIL}º do mês (já enviei {n})"
    if tr == "A" and not ALL_ALTA and n >= MONTHLY_LIMIT and idea.rr1 < BEYOND_LIMIT_MIN_RR:
        return (f"cota: já enviei {n} sinais no mês; depois de {MONTHLY_LIMIT} só ALTA com "
                f"R:R ≥ 1:{BEYOND_LIMIT_MIN_RR:g} (este tem 1:{idea.rr1:.1f})")
    # MUITO ALTA ganha 1 vaga extra (pedido do usuário): passa mesmo com as vagas normais cheias.
    # As travas de mesmo ativo / mesma moeda e a pausa do mês continuam valendo.
    extra = 1 if getattr(idea, "confidence", None) == "MUITO ALTA" else 0
    return conflict(state, asset, idea.direction, alta_only=tr == "A", extra=extra)


def status_line(state: dict, month: str) -> str:
    n = len(month_trades(state, month))  # já inclui o sinal que está sendo enviado
    closed = [t for t in month_trades(state, month, "closed") if t.get("r") is not None]
    w = sum(t["r"] > 0 for t in closed)
    res = f"{month_realized_r(state, month):+.1f}R ({w} ganhos, {len(closed) - w} perdas)" if closed \
        else "ainda sem trades fechados"
    total = "" if ALL_ALTA else f" de {MONTHLY_LIMIT}"
    return f"📊 Sinal {n}{total} do mês · resultado do mês: {res}"


# ---------------------------------------------------------------- acompanhamento
def record(state: dict, asset, idea, bar_end, hist, risk_pct: float, now) -> dict:
    t = {"asset": asset.name, "market": asset.market, "model": idea.model, "dir": idea.direction,
         "entry": float(idea.entry), "stop": float(idea.stop), "tp1": float(idea.tp1),
         "rr1": round(float(idea.rr1), 2), "risk_pct": risk_pct,
         "conf": getattr(idea, "confidence", None),
         "since": pd.Timestamp(bar_end).isoformat(), "opened": pd.Timestamp(now).isoformat(),
         "tags": dict(getattr(idea, "tags", {}) or {}),  # ex.: {"pd_sess": True} para medir depois
         "status": "open", "r": None, "closed": None, "outcome": None}
    trades = state.setdefault("_trades", [])
    trades.append(t)
    del trades[:-KEEP_TRADES]
    return t


def resolve(state: dict, asset, df: pd.DataFrame, now) -> list[dict]:
    """Fecha os trades abertos deste ativo que bateram no stop/alvo. Mesmas regras do backtest:
    saída total no TP1, stop primeiro se o mesmo candle tocar os dois, custos descontados."""
    done = []
    for t in state.get("_trades", []):
        if t["status"] != "open" or t["asset"] != asset.name:
            continue
        after = df[df["end"] > pd.Timestamp(t["since"])]
        bull = t["dir"] == "BUY"
        legacy = t.get("entry") is None  # veio da memória antiga: acompanha, mas sem calcular R
        risk = None if legacy else abs(t["entry"] - t["stop"])
        cost = 0.0 if legacy else cost_price(asset, t["entry"]) / risk
        out = None
        for j, (hi, lo, cl, end) in enumerate(zip(after["high"], after["low"], after["close"], after["end"])):
            if (bull and lo <= t["stop"]) or (not bull and hi >= t["stop"]):
                out = ("STOP", None if legacy else -1.0 - cost, end)
            elif (bull and hi >= t["tp1"]) or (not bull and lo <= t["tp1"]):
                out = ("TP1", None if legacy else abs(t["tp1"] - t["entry"]) / risk - cost, end)
            elif j + 1 >= MAX_HOLD:
                r = None if legacy else (((cl - t["entry"]) if bull else (t["entry"] - cl)) / risk) - cost
                out = ("TEMPO", r, end)
            if out:
                break
        if out:
            t["status"], t["outcome"] = "closed", out[0]
            t["r"] = None if out[1] is None else round(out[1], 3)
            t["closed"] = pd.Timestamp(out[2]).isoformat()
            done.append(t)
    return done


# ---------------------------------------------------------------- aviso de fechamento
OUTCOME_TXT = {"TP1": "bateu no alvo (TP1)", "STOP": "bateu no stop",
               "TEMPO": "fechou pelo prazo máximo (90 candles de 4h)"}


def close_alert(t: dict, state: dict, month: str, balance_chf: float) -> tuple[str, str]:
    """E-mail curto quando um trade acompanhado fecha (stop, alvo ou prazo)."""
    side = "compra" if t["dir"] == "BUY" else "venda"
    what = OUTCOME_TXT.get(t["outcome"], "fechou")
    r = t.get("r")
    if r is None:  # trade da memória antiga: não há entrada guardada para calcular o R
        icon, short, result = "ℹ️", what, "Resultado em R não calculado (trade da memória antiga)."
    else:
        icon = "✅" if r > 0 else "❌" if r < 0 else "⚪"
        risk_chf = balance_chf * t["risk_pct"] / 100
        short = f"{what}: {r:+.1f}R"
        result = (f"Resultado: {r:+.2f}R ≈ {r * risk_chf:+.0f} CHF "
                  f"(no tamanho sugerido: {risk_chf:.0f} CHF de risco, {t['risk_pct']:g}%)")
    name = label(t["asset"], t.get("market", ""))
    lines = [f"{icon} TRADE FECHADO — {name} ({side}) [{t['model']}]", result]
    if t.get("entry") is not None:
        lines.append(f"Entrada {fmt(t['entry'])} · Stop {fmt(t['stop'])} · TP1 {fmt(t['tp1'])}")
    if t.get("opened"):
        lines.append(f"Aberto em {pd.Timestamp(t['opened']).tz_convert(TZ_LOCAL):%d/%m %H:%M} (Suíça)")
    if t.get("closed"):
        lines.append(f"Fechou no candle 4h das {pd.Timestamp(t['closed']).tz_convert(TZ_LOCAL):%d/%m %H:%M}")
    lines += ["", _month_line(state, month)]
    opened = open_trades(state)
    if opened:
        lines.append("Trades ainda abertos: " + ", ".join(
            f"{x['asset']} ({'compra' if x['dir'] == 'BUY' else 'venda'})" for x in opened))
    else:
        lines.append("Nenhum trade aberto agora.")
    lines += ["", "Se você operou na mão, o seu resultado pode ser diferente (lote, hora da saída).",
              "Me conte na reunião de domingo.", "", "Ferramenta de apoio — não é garantia de resultado."]
    return f"{icon} {name} {short}", "\n".join(lines)


def _month_line(state: dict, month: str) -> str:
    n = len(month_trades(state, month))
    closed = [x for x in month_trades(state, month, "closed") if x.get("r") is not None]
    w = sum(x["r"] > 0 for x in closed)
    res = (f"{month_realized_r(state, month):+.1f}R ({w} ganhos, {len(closed) - w} perdas)"
           if closed else "ainda sem trades fechados")
    return f"📊 Mês: {n} de {MONTHLY_LIMIT} sinais · resultado fechado: {res}"


# ---------------------------------------------------------------- relatório mensal
def monthly_report(state: dict, month: str, balance_chf: float) -> tuple[str, str]:
    sent = month_trades(state, month)
    closed = [t for t in month_trades(state, month, "closed") if t.get("r") is not None]
    still = [t for t in sent if t["status"] == "open"]
    total_r = sum(t["r"] for t in closed)
    pct = sum(t["r"] * t["risk_pct"] for t in closed)
    w = [t for t in closed if t["r"] > 0]
    lines = [f"📊 RELATÓRIO DO MÊS — {month}", "",
             f"Sinais enviados: {len(sent)} de {MONTHLY_LIMIT}",
             f"Trades fechados: {len(closed)} ({len(w)} ganhos, {len(closed) - len(w)} perdas)",
             f"Resultado: {total_r:+.2f}R  ≈ {pct:+.1f}% da conta "
             f"(≈ {balance_chf * pct / 100:+.0f} CHF sobre {balance_chf:.0f} CHF)",
             f"Ainda abertos: {len(still)}", ""]
    for t in sent:
        r = (f"{t['r']:+.2f}R ({t['outcome']})" if t["r"] is not None
             else "aberto" if t["status"] == "open" else t["outcome"])
        side = "compra" if t["dir"] == "BUY" else "venda"
        lines.append(f"• {t['asset']} {side} [{t['model']}] — {r}")
    lines += ["", "Lembrete: no backtest cerca de 1 em cada 3 meses fecha negativo. Um mês ruim não",
              "prova que o sistema falhou — o que vale é o resultado acumulado de vários meses.",
              "", "Ferramenta de apoio — não é garantia de resultado."]
    sign = "positivo" if total_r > 0 else "negativo" if total_r < 0 else "zerado"
    return f"📊 Relatório {month} — {total_r:+.1f}R ({sign})", "\n".join(lines)
