"""Os 2 modelos que sobreviveram ao backtest (treino + prova).

  VARRIDA  — o pavio caça a liquidez além de uma zona e o candle 4h FECHA de
             volta; entrada a mercado CONTRA o rompimento falso, só a favor da
             tendência do diário. Alvo: a próxima zona do outro lado (≥ 1:2).
  FVG      — na tendência do diário, um candle de deslocamento forte deixa um
             FVG; ordem LIMITE no meio do FVG, stop além da perna, alvo 1:2.

As mesmas funções são usadas no histórico (model_stats.py) e ao vivo
(scanner.py), para o alerta seguir exatamente o que foi testado.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from research import BUF, _swept, clamp_stop, target, trend_ok
from strategy import Engine, fmt

FVG_VALID_BARS = 10  # ordem limite vale por 10 candles de 4h (~40h)


@dataclass
class Idea:
    model: str  # VARRIDA | FVG
    direction: str  # BUY | SELL
    order: str  # MERCADO | LIMITE
    t: int  # candle que gerou a ideia
    entry: float
    stop: float
    tp1: float
    tp2: float
    reasons: list[str] = field(default_factory=list)
    cancel_level: float | None = None  # só LIMITE: cancela se fechar além disso
    confidence: str = "MÉDIA"
    tags: dict = field(default_factory=dict)  # etiquetas só informativas (ex.: pd_sess)

    @property
    def risk(self) -> float:
        return abs(self.entry - self.stop)

    @property
    def rr1(self) -> float:
        return abs(self.tp1 - self.entry) / self.risk

    @property
    def rr2(self) -> float:
        return abs(self.tp2 - self.entry) / self.risk


def _next_target(eng: Engine, t: int, entry: float, tp1: float, risk: float, bull: bool) -> float:
    p, a = eng.p, eng.atr[t]
    zs = eng.zones(t, eng.tph, eng.tpl, p.target_pivot_k, p.target_lookback)
    sign = 1 if bull else -1
    if bull:
        nxt = sorted(z.bottom for z in zs if z.bottom > tp1 + 0.5 * a)
    else:
        nxt = sorted((z.top for z in zs if z.top < tp1 - 0.5 * a), reverse=True)
    return nxt[0] if nxt else entry + sign * max(3 * risk, abs(tp1 - entry) * 1.5)


DISP_CLOSE_FRAC = 0.7  # displacement: fecha nos 30% finais do candle
DISP_WINDOW = 3  # displacement precisa vir até 3 candles depois da varrida
PD_LOOKBACK = 60  # premium/discount: faixa dos últimos 60 candles 4h (~10 dias)


def is_displacement(eng: Engine, u: int, bull: bool, disp_atr: float) -> bool:
    """Candle forte na direção da reversão: corpo ≥ disp_atr × ATR e fecha perto da ponta."""
    o, h, l, c, a = eng.o[u], eng.h[u], eng.l[u], eng.c[u], eng.atr[u]
    rng = max(h - l, 1e-12)
    body = (c - o) if bull else (o - c)
    pos = (c - l) / rng if bull else (h - c) / rng
    return body >= disp_atr * a and pos >= DISP_CLOSE_FRAC


def dealing_range(eng: Engine, s: int, n: int = PD_LOOKBACK) -> tuple[float, float, float]:
    """(mínima, equilíbrio 50%, máxima) da faixa entre o swing high e o swing low recentes."""
    lo, hi = float(eng.l[max(0, s - n):s].min()), float(eng.h[max(0, s - n):s].max())
    return lo, (lo + hi) / 2, hi


SESS_HOURS_NY = (5, 9, 13)  # candle 4h que FECHA às 05h/09h/13h de Nova York (Londres + NY)


def pd_sess_confluence(eng: Engine, t: int, bull: bool) -> tuple[bool, bool]:
    """(Premium/Discount a favor, candle fechou na sessão Londres/NY) no candle t.
    Mesma definição do estudo vectorbt (results/research_vectorbt.md, etapa 4)."""
    _, mid, _ = dealing_range(eng, t)
    entry = float(eng.c[t])
    pd_ok = (bull and entry < mid) or (not bull and entry > mid)
    hour = eng.df["end"].iloc[t].tz_convert("America/New_York").hour
    return bool(pd_ok), hour in SESS_HOURS_NY


def annotate_pd_sess(idea: "Idea", eng: Engine, t: int) -> None:
    """Etiqueta INFORMATIVA da Varrida em forex: PD+SESS. Em observação: no estudo de 2 anos
    (48 trades) deu +0.64R contra +0.35R da Varrida em geral, mas o intervalo de confiança
    encosta em zero e a correção por testes múltiplos não confirmou. Não muda o risco."""
    pd_ok, sess = pd_sess_confluence(eng, t, idea.direction == "BUY")
    idea.tags["pd_sess"] = bool(pd_ok and sess)
    if pd_ok and sess:
        idea.reasons.append(
            "🔎 Confluência PD+SESS: SIM ✅ (Premium/Discount a favor + candle fechou na sessão "
            "Londres/NY). No estudo de 2 anos esses sinais deram +0.64R (48 trades) contra +0.35R da "
            "Varrida em geral. Ainda é hipótese em observação: não muda o tamanho da posição.")
    else:
        idea.reasons.append(
            f"🔎 Confluência PD+SESS: não (Premium/Discount a favor: {'sim' if pd_ok else 'não'} · "
            f"fechou na sessão Londres/NY: {'sim' if sess else 'não'}). Em observação: a Varrida em "
            "geral deu +0.35R no estudo.")


def sweep_idea(eng: Engine, t: int, displacement: bool = False, pd_zone: bool = False,
               disp_atr: float = 0.8, trend_mode: str = "with", min_rr: float = 2.0) -> Idea | None:
    """Varrida de liquidez no candle t (ou, com displacement, varrida até 3 candles
    antes e o candle forte de confirmação em t)."""
    a = eng.atr[t]
    if t < PD_LOOKBACK + 5 or np.isnan(a):
        return None
    o, h, l, c = eng.o, eng.h, eng.l, eng.c

    if not displacement:
        s = t
        sw = _swept(eng, t, 1)
        if not sw:
            return None
        d, z = sw
        bull = d == "BUY"
    else:
        sw = None
        for s in range(t, max(t - DISP_WINDOW, 0) - 1, -1):
            sw = _swept(eng, s, 1)
            if sw:
                break
        if not sw:
            return None
        d, z = sw
        bull = d == "BUY"
        if not is_displacement(eng, t, bull, disp_atr):
            return None
        for u in range(s, t):  # já houve confirmação antes? então este não é o 1º
            if is_displacement(eng, u, bull, disp_atr):
                return None
        for u in range(s + 1, t):  # varrida invalidada no meio do caminho
            if (bull and c[u] < z.bottom) or (not bull and c[u] > z.top):
                return None

    if not trend_ok(eng, s, bull, trend_mode):
        return None
    entry = c[t]
    if pd_zone:
        lo, mid, hi = dealing_range(eng, s)
        if (bull and entry >= mid) or (not bull and entry <= mid):
            return None
    extreme = l[s:t + 1].min() if bull else h[s:t + 1].max()
    stop = clamp_stop(entry, (extreme - BUF * a) if bull else (extreme + BUF * a), a, bull)
    if stop is None:
        return None
    tp1 = target(eng, t, entry, stop, bull, "zone", min_rr=min_rr)
    if tp1 is None:
        return None
    risk = abs(entry - stop)
    tp2 = _next_target(eng, t, entry, tp1, risk, bull)
    if bull:
        why = [f"Pavio varreu abaixo do suporte {fmt(z.bottom)}–{fmt(z.top)} "
               f"(mínima {fmt(extreme)}) e o candle 4h fechou de volta acima",
               "Leitura: rompimento falso — stops caçados abaixo dos fundos"]
    else:
        why = [f"Pavio varreu acima da resistência {fmt(z.bottom)}–{fmt(z.top)} "
               f"(máxima {fmt(extreme)}) e o candle 4h fechou de volta abaixo",
               "Leitura: rompimento falso — stops caçados acima dos topos"]
    if z.touches >= 2:
        why.append(f"Zona de liquidez ({z.touches} toques — topos/fundos iguais)")
    d_tr = eng.daily_at(s)
    if d_tr == ("up" if bull else "down"):
        why.append(f"Diário em tendência de {'alta' if bull else 'baixa'} ✅")
    elif d_tr == "flat":
        why.append("Diário sem tendência clara")
    else:
        why.append(f"⚠️ Diário em tendência contrária ({'baixa' if bull else 'alta'})")
    why.append("Stop além do pavio da varrida; alvo na próxima zona do outro lado")

    # --- Confirmações extras: INFORMATIVAS (no backtest não melhoraram como filtro).
    #     Servem para o seu julgamento final no gráfico.
    body = (c[t] - o[t] if bull else o[t] - c[t]) / a
    if displacement or is_displacement(eng, t, bull, disp_atr):
        why.append(f"Displacement: ✅ candle forte {'de alta' if bull else 'de baixa'} "
                   f"(corpo = {body:.1f}× ATR, fechou perto da {'máxima' if bull else 'mínima'})")
    else:
        why.append(f"Displacement: ainda não (corpo = {max(body, 0):.1f}× ATR). Confirmação extra "
                   f"opcional: um candle 4h {'de alta' if bull else 'de baixa'} com corpo ≥ 0,8× ATR "
                   f"nos próximos 3 candles")
    lo, mid, hi = dealing_range(eng, s)
    in_favor = (bull and entry < mid) or (not bull and entry > mid)
    zone = "Discount (metade de baixo)" if entry < mid else "Premium (metade de cima)"
    if in_favor:
        why.append(f"Premium/Discount: ✅ {zone} da faixa {fmt(lo)}–{fmt(hi)} "
                   f"(equilíbrio {fmt(mid)}) — bom lugar para {'comprar' if bull else 'vender'}")
    else:
        why.append(f"Premium/Discount: ⚠️ {zone} da faixa {fmt(lo)}–{fmt(hi)} "
                   f"(equilíbrio {fmt(mid)}) — {'comprando caro' if bull else 'vendendo barato'}, "
                   f"mais cuidado")
    return Idea("VARRIDA", d, "MERCADO", t, entry, stop, tp1, tp2, why)


def fvg_idea(eng: Engine, t: int) -> Idea | None:
    a = eng.atr[t]
    if t < 60 or np.isnan(a):
        return None
    o, h, l, c = eng.o, eng.h, eng.l, eng.c
    m = t - 1
    body = c[m] - o[m]
    if l[t] > h[t - 2] and body >= 1.0 * a and trend_ok(eng, t, True, "with"):
        bull, lo, hi, leg = True, h[t - 2], l[t], min(l[t - 2], l[m])
    elif h[t] < l[t - 2] and -body >= 1.0 * a and trend_ok(eng, t, False, "with"):
        bull, lo, hi, leg = False, h[t], l[t - 2], max(h[t - 2], h[m])
    else:
        return None
    mid = (lo + hi) / 2
    stop = clamp_stop(mid, (leg - BUF * a) if bull else (leg + BUF * a), a, bull)
    if stop is None:
        return None
    sign = 1 if bull else -1
    risk = abs(mid - stop)
    tp1 = mid + sign * 2 * risk
    tp2 = mid + sign * 3 * risk
    why = [f"Candle de deslocamento forte {'de alta' if bull else 'de baixa'} "
           f"(corpo ≥ 1 ATR) a favor do diário ✅",
           f"Deixou um FVG em {fmt(lo)}–{fmt(hi)}",
           f"Ordem LIMITE no meio do FVG ({fmt(mid)}) — espera o preço voltar",
           f"Stop além da perna do movimento ({fmt(leg)})"]
    cancel = lo if bull else hi
    return Idea("FVG", "BUY" if bull else "SELL", "LIMITE", t, mid, stop, tp1, tp2, why,
                cancel_level=cancel)


def fvg_fill(eng: Engine, idea: Idea, u: int) -> str:
    """Para uma ordem LIMITE criada em idea.t: 'filled' | 'cancel' | 'wait' no candle u."""
    if u - idea.t > FVG_VALID_BARS:
        return "cancel"
    bull = idea.direction == "BUY"
    if (bull and eng.l[u] <= idea.entry) or (not bull and eng.h[u] >= idea.entry):
        return "filled"  # executa primeiro: se o preço passou pela ordem, ela foi executada
    if (bull and eng.c[u] < idea.cancel_level) or (not bull and eng.c[u] > idea.cancel_level):
        return "cancel"
    return "wait"


def wide_sweep_idea(eng: Engine, t: int) -> Idea | None:
    """VARRIDA AMPLA (estratégia EXTRA): a mesma Varrida, mas sem exigir o diário a
    favor. Só pega os sinais que a Varrida atual NÃO pega (sem duplicar alertas)."""
    if sweep_idea(eng, t) is not None:
        return None
    idea = sweep_idea(eng, t, trend_mode="any")
    if idea:
        idea.model = "VARRIDA_AMPLA"
    return idea


DONCHIAN_BARS = 120  # 20 dias de candles 4h


def donchian_idea(eng: Engine, t: int) -> Idea | None:
    """ROMPIMENTO DE 20 DIAS (Donchian) — estratégia EXTRA para cripto (tendência).
    COMPRA: candle 4h fecha acima da máxima dos últimos 20 dias, com o diário em alta.
    VENDA: fecha abaixo da mínima dos últimos 20 dias, com o diário em baixa.
    Stop 2 ATR; alvo 2R (o que foi testado); TP2 3R opcional."""
    n = DONCHIAN_BARS
    a = eng.atr[t]
    if t < n + 2 or np.isnan(a):
        return None
    h, l, c = eng.h, eng.l, eng.c
    hh, hh_prev = h[t - n:t].max(), h[t - n - 1:t - 1].max()
    ll, ll_prev = l[t - n:t].min(), l[t - n - 1:t - 1].min()
    if c[t] > hh and c[t - 1] <= hh_prev and eng.daily_at(t) == "up":
        bull = True
    elif c[t] < ll and c[t - 1] >= ll_prev and eng.daily_at(t) == "down":
        bull = False
    else:
        return None
    sign = 1 if bull else -1
    entry = c[t]
    stop = entry - sign * 2 * a
    risk = abs(entry - stop)
    why = [f"Candle 4h fechou {'ACIMA da máxima' if bull else 'ABAIXO da mínima'} dos últimos 20 dias "
           f"({fmt(hh if bull else ll)})",
           f"Diário em tendência de {'alta' if bull else 'baixa'} ✅ — rompimento a favor da tendência",
           "Estratégia de tendência: cripto costuma continuar o movimento depois de romper extremos",
           "Stop = 2 ATR; alvo testado = 2R (TP2 em 3R é opcional)"]
    return Idea("DONCHIAN", "BUY" if bull else "SELL", "MERCADO", t, entry, stop,
                entry + sign * 2 * risk, entry + sign * 3 * risk, why)


# ---------------------------------------------------------------- Donchian cripto: filtro ALTA
ALTA_MAX_STRETCH = 2.5  # fechamento a no máximo 2.5 ATR da EMA20 (4h)


def donchian_stretch(eng: Engine, t: int, bull: bool) -> float:
    """Quantos ATR o fechamento está além da EMA20 (4h), no sentido do rompimento."""
    k = 2 / 21
    ema = eng.c[0]
    for x in eng.c[1:t + 1]:
        ema = ema + k * (x - ema)
    return (eng.c[t] - ema) * (1 if bull else -1) / eng.atr[t]


def donchian_alta(eng: Engine, t: int, idea: Idea) -> bool:
    """Filtro ALTA do Donchian em cripto (pesquisa crypto_alta_research, treino E prova):
    VENDA + preço NÃO esticado (≤ 2.5 ATR da EMA20) → +0.44R treino / +0.31R prova, 797 trades.
    Compras com o mesmo filtro deram -0.14R → continuam MÉDIA (não viram ALTA)."""
    if idea.model != "DONCHIAN" or idea.direction != "SELL":
        return False
    s = donchian_stretch(eng, t, False)
    if s >= ALTA_MAX_STRETCH:
        return False
    idea.reasons.append(f"🏆 Filtro ALTA: venda com preço não esticado ({s:.1f} ATR da EMA20, "
                        f"limite {ALTA_MAX_STRETCH}) — no teste de 2 anos: +0,36R por trade")
    return True
