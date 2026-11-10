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


def sweep_idea(eng: Engine, t: int) -> Idea | None:
    a = eng.atr[t]
    if t < 60 or np.isnan(a):
        return None
    sw = _swept(eng, t, 1)
    if not sw:
        return None
    d, z = sw
    bull = d == "BUY"
    if not trend_ok(eng, t, bull, "with"):
        return None
    o, h, l, c = eng.o, eng.h, eng.l, eng.c
    entry = c[t]
    stop = clamp_stop(entry, (l[t] - BUF * a) if bull else (h[t] + BUF * a), a, bull)
    if stop is None:
        return None
    tp1 = target(eng, t, entry, stop, bull, "zone")
    if tp1 is None:
        return None
    risk = abs(entry - stop)
    tp2 = _next_target(eng, t, entry, tp1, risk, bull)
    if bull:
        why = [f"Pavio varreu abaixo do suporte {fmt(z.bottom)}–{fmt(z.top)} "
               f"(mínima {fmt(l[t])}) e o candle 4h fechou de volta acima",
               "Leitura: rompimento falso — stops de vendedores/compradores caçados"]
    else:
        why = [f"Pavio varreu acima da resistência {fmt(z.bottom)}–{fmt(z.top)} "
               f"(máxima {fmt(h[t])}) e o candle 4h fechou de volta abaixo",
               "Leitura: rompimento falso — stops caçados acima dos topos"]
    if z.touches >= 2:
        why.append(f"Zona de liquidez ({z.touches} toques — topos/fundos iguais)")
    why.append(f"Diário em tendência de {'alta' if bull else 'baixa'} ✅")
    why.append(f"Stop além do pavio da varrida; alvo na próxima zona do outro lado")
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
