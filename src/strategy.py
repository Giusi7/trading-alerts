"""Motor da estratégia: Price Action / SMC em regras objetivas.

Ingredientes (todos calculados só com candles FECHADOS, sem olhar o futuro):
  • ATR(14)                 -> mede a volatilidade, usado em todas as distâncias
  • Topos/fundos (pivôs)    -> viram zonas de suporte/resistência
  • Zona de liquidez        -> zona com 2+ toques (topos/fundos iguais)
  • Rompimento              -> candle FECHA além da zona que vinha segurando o preço
  • FVG                     -> gap de 3 candles deixado pelo movimento
  • Varrida de liquidez     -> pavio passa do último fundo/topo e fecha de volta
  • Tendência do diário     -> EMA 20/50 no gráfico diário

Pontuação (0–5): rompimento forte, FVG, zona de liquidez, varrida, diário a favor.
  5 -> MUITO ALTA | 4 -> ALTA | 3 -> MÉDIA (espera reteste) | ≤2 -> ignora
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from config import MIN_RR, PARAMS, StrategyParams


# ---------------------------------------------------------------- estruturas
@dataclass
class Zone:
    bottom: float
    top: float
    touches: int
    last_idx: int

    @property
    def mid(self) -> float:
        return (self.bottom + self.top) / 2


@dataclass
class Setup:
    direction: str  # BUY | SELL
    t: int  # índice do candle do rompimento
    zone: Zone
    atr: float
    strong: bool
    fvg: tuple[float, float] | None
    liquidity: bool
    sweep: tuple[int, float] | None  # (índice, preço do pavio)
    daily: str  # up | down | flat
    reasons: list[str] = field(default_factory=list)

    @property
    def score(self) -> int:
        return sum(
            [
                self.strong,
                self.fvg is not None,
                self.liquidity,
                self.sweep is not None,
                self.daily == ("up" if self.direction == "BUY" else "down"),
            ]
        )

    @property
    def confidence(self) -> str | None:
        s = self.score
        if s >= 5:
            return "MUITO ALTA"
        if s == 4:
            return "ALTA"
        if s == 3:
            return "MÉDIA"
        return None


@dataclass
class Signal:
    direction: str
    confidence: str
    score: int
    entry: float
    stop: float
    tp1: float
    tp2: float
    projected: bool  # alvo projetado (sem zona à frente)
    reasons: list[str]
    bar_index: int
    retest: bool = False

    @property
    def risk(self) -> float:
        return abs(self.entry - self.stop)

    @property
    def rr1(self) -> float:
        return abs(self.tp1 - self.entry) / self.risk

    @property
    def rr2(self) -> float:
        return abs(self.tp2 - self.entry) / self.risk


# ---------------------------------------------------------------- indicadores
def atr(h: np.ndarray, l: np.ndarray, c: np.ndarray, n: int) -> np.ndarray:
    prev_c = np.concatenate([[c[0]], c[:-1]])
    tr = np.maximum(h - l, np.maximum(np.abs(h - prev_c), np.abs(l - prev_c)))
    out = np.full_like(tr, np.nan)
    if len(tr) < n:
        return out
    out[n - 1] = tr[:n].mean()
    for i in range(n, len(tr)):
        out[i] = (out[i - 1] * (n - 1) + tr[i]) / n
    return out


def pivots(h: np.ndarray, l: np.ndarray, k: int) -> tuple[np.ndarray, np.ndarray]:
    """Topo no índice i = maior máxima de k candles de cada lado.

    Só fica 'conhecido' no candle i+k (precisa dos k candles seguintes).
    """
    n = len(h)
    ph = np.zeros(n, bool)
    pl = np.zeros(n, bool)
    for i in range(k, n - k):
        win_h = h[i - k : i + k + 1]
        win_l = l[i - k : i + k + 1]
        ph[i] = h[i] == win_h.max() and (win_h == h[i]).sum() == 1
        pl[i] = l[i] == win_l.min() and (win_l == l[i]).sum() == 1
    return ph, pl


def daily_trend_series(daily: pd.DataFrame, p: StrategyParams = PARAMS) -> pd.Series:
    """'up' / 'down' / 'flat' para cada dia (calculado no fechamento daquele dia)."""
    c = daily["close"]
    fast = c.ewm(span=p.daily_fast, adjust=False).mean()
    slow = c.ewm(span=p.daily_slow, adjust=False).mean()
    up = (c > slow) & (fast > slow)
    down = (c < slow) & (fast < slow)
    out = pd.Series("flat", index=daily.index)
    out[up] = "up"
    out[down] = "down"
    out.iloc[: p.daily_slow] = "flat"  # aquecimento
    return out


# ---------------------------------------------------------------- motor
class Engine:
    """Analisa uma série de candles (4h ou 1h) de um ativo."""

    def __init__(self, df: pd.DataFrame, daily: pd.DataFrame | None, tz: str,
                 p: StrategyParams = PARAMS):
        self.p = p
        self.df = df
        self.o = df["open"].to_numpy(float)
        self.h = df["high"].to_numpy(float)
        self.l = df["low"].to_numpy(float)
        self.c = df["close"].to_numpy(float)
        self.n = len(df)
        self.atr = atr(self.h, self.l, self.c, p.atr_len)
        self.ph, self.pl = pivots(self.h, self.l, p.pivot_k)
        self.tph, self.tpl = pivots(self.h, self.l, p.target_pivot_k)
        self._daily = self._map_daily(daily, tz)
        self._zcache: dict[tuple, list[Zone]] = {}

    # -- tendência do diário: usa só dias já FECHADOS antes do candle
    def _map_daily(self, daily: pd.DataFrame | None, tz: str) -> list[str]:
        if daily is None or daily.empty or self.n == 0:
            return ["flat"] * self.n
        trend = daily_trend_series(daily, self.p)
        d_dates = pd.DatetimeIndex(daily.index).tz_convert(tz).normalize()
        trend.index = d_dates
        trend = trend[~trend.index.duplicated(keep="last")]
        bar_dates = pd.DatetimeIndex(self.df.index).tz_convert(tz).normalize()
        # Usa só dias fechados com folga de 1 dia: os rótulos de data do Yahoo
        # variam de fuso por mercado, e a folga garante que nunca olhamos o futuro.
        pos = trend.index.searchsorted(bar_dates - pd.Timedelta(days=1), side="left") - 1
        vals = trend.to_numpy()
        return [vals[i] if i >= 0 else "flat" for i in pos]

    def daily_at(self, t: int) -> str:
        return self._daily[t]

    # -- zonas de suporte/resistência conhecidas no candle t
    def zones(self, t: int, ph: np.ndarray, pl: np.ndarray, k: int, lookback: int) -> list[Zone]:
        key = (t, id(ph), k, lookback)
        if key not in self._zcache:
            self._zcache[key] = self._zones(t, ph, pl, k, lookback)
        return self._zcache[key]

    def _zones(self, t: int, ph: np.ndarray, pl: np.ndarray, k: int, lookback: int) -> list[Zone]:
        a = self.atr[t]
        lo = max(0, t - lookback)
        hi = t - k  # pivô em i só é conhecido em i+k
        pts: list[tuple[float, int]] = []
        for i in range(lo, hi + 1):
            if ph[i]:
                pts.append((self.h[i], i))
            if pl[i]:
                pts.append((self.l[i], i))
        if not pts:
            return []
        pts.sort()
        tol = self.p.cluster_tol_atr * a
        clusters: list[list[tuple[float, int]]] = [[pts[0]]]
        for price, idx in pts[1:]:
            cl = clusters[-1]
            mean = sum(x for x, _ in cl) / len(cl)
            if price - mean <= tol:
                cl.append((price, idx))
            else:
                clusters.append([(price, idx)])
        out = []
        half_min = self.p.min_zone_half_atr * a
        for cl in clusters:
            prices = [x for x, _ in cl]
            b, tp = min(prices), max(prices)
            mid = (b + tp) / 2
            b, tp = min(b, mid - half_min), max(tp, mid + half_min)
            out.append(Zone(b, tp, len(cl), max(i for _, i in cl)))
        return out

    # -- procura um rompimento no candle t
    def detect(self, t: int) -> Setup | None:
        p = self.p
        if t < max(p.atr_len, p.target_pivot_k * 2 + 1) + 5 or np.isnan(self.atr[t]):
            return None
        a = self.atr[t]
        o, h, l, c = self.o, self.h, self.l, self.c
        zones = self.zones(t, self.ph, self.pl, p.pivot_k, p.zone_lookback)
        if not zones:
            return None

        def respected(z: Zone, bull: bool) -> bool:
            seg = c[z.last_idx + 1 : t]
            return bool(np.all(seg <= z.top)) if bull else bool(np.all(seg >= z.bottom))

        bulls = [z for z in zones
                 if c[t - 1] <= z.top < c[t] and z.last_idx < t
                 and c[t] - z.top <= p.max_extension_atr * a and respected(z, True)]
        bears = [z for z in zones
                 if c[t - 1] >= z.bottom > c[t] and z.last_idx < t
                 and z.bottom - c[t] <= p.max_extension_atr * a and respected(z, False)]
        if c[t] >= o[t] and bulls:
            return self._build(t, "BUY", max(bulls, key=lambda z: z.top))
        if c[t] < o[t] and bears:
            return self._build(t, "SELL", min(bears, key=lambda z: z.bottom))
        return None

    def _build(self, t: int, d: str, z: Zone) -> Setup:
        p, a = self.p, self.atr[t]
        o, h, l, c = self.o, self.h, self.l, self.c
        bull = d == "BUY"
        rng = max(h[t] - l[t], 1e-12)
        body = (c[t] - o[t]) if bull else (o[t] - c[t])
        pos = (c[t] - l[t]) / rng if bull else (h[t] - c[t]) / rng
        strong = body >= p.strong_body_atr * a and pos >= p.strong_close_frac

        fvg = None
        for j in (t, t - 1):
            if j - 2 < 0:
                continue
            if bull and l[j] > h[j - 2] and l[j] >= z.bottom:
                fvg = (h[j - 2], l[j])
                break
            if not bull and h[j] < l[j - 2] and h[j] <= z.top:
                fvg = (h[j], l[j - 2])
                break

        sweep = None
        k = p.pivot_k
        for m in range(t - 1, max(t - 1 - p.sweep_lookback, k), -1):
            src = self.pl if bull else self.ph
            idx = [i for i in range(max(0, m - 60), m - k + 1) if src[i]]
            if not idx:
                continue
            ref = (l if bull else h)[idx[-1]]
            if bull and l[m] < ref < c[m]:
                sweep = (m, l[m])
                break
            if not bull and h[m] > ref > c[m]:
                sweep = (m, h[m])
                break

        s = Setup(d, t, z, a, strong, fvg, z.touches >= 2, sweep, self.daily_at(t))
        word = "resistência" if bull else "suporte"
        side = "acima" if bull else "abaixo"
        s.reasons.append(f"Candle fechou {side} da {word} {fmt(z.bottom)}–{fmt(z.top)}")
        if strong:
            s.reasons.append("Rompimento forte (corpo grande, fechou na ponta)")
        if fvg:
            s.reasons.append(f"Movimento deixou um FVG em {fmt(fvg[0])}–{fmt(fvg[1])}")
        if s.liquidity:
            s.reasons.append(f"Zona de liquidez ({z.touches} toques — topos/fundos iguais)")
        if sweep:
            what = "abaixo do último fundo" if bull else "acima do último topo"
            s.reasons.append(f"Varreu liquidez {what} ({fmt(sweep[1])}) e voltou")
        want = "up" if bull else "down"
        if s.daily == want:
            s.reasons.append(f"Diário em tendência de {'alta' if bull else 'baixa'} ✅")
        elif s.daily == "flat":
            s.reasons.append("Diário sem tendência clara")
        else:
            s.reasons.append(f"⚠️ Diário em tendência contrária ({'baixa' if bull else 'alta'})")
        return s

    # -- setup MÉDIO: espera o reteste segurar
    def retest(self, s: Setup, u: int) -> str:
        """'confirmed' | 'invalid' | 'wait' para o candle u (u > s.t)."""
        p, a = self.p, self.atr[u]
        z = s.zone
        o, h, l, c = self.o, self.h, self.l, self.c
        if u - s.t > p.pending_bars:
            return "invalid"
        if s.direction == "BUY":
            if c[u] < z.bottom:
                return "invalid"
            touched = l[u] <= z.top + p.retest_tol_atr * a or (s.fvg and l[u] <= s.fvg[1])
            if touched and c[u] > z.top and c[u] > o[u]:
                return "confirmed"
        else:
            if c[u] > z.top:
                return "invalid"
            touched = h[u] >= z.bottom - p.retest_tol_atr * a or (s.fvg and h[u] >= s.fvg[0])
            if touched and c[u] < z.bottom and c[u] < o[u]:
                return "confirmed"
        return "wait"

    # -- entrada, stop e alvos
    def levels(self, s: Setup, u: int, confidence: str, retest: bool = False
               ) -> tuple[Signal | None, str]:
        p = self.p
        a = self.atr[u]
        entry = self.c[u]
        bull = s.direction == "BUY"
        z = s.zone
        if bull:
            base = z.bottom if not s.fvg else min(z.bottom, s.fvg[0])
            stop = base - p.stop_buffer_atr * a
            if retest:
                stop = min(stop, self.l[u] - p.stop_buffer_atr * a)
            risk = entry - stop
        else:
            base = z.top if not s.fvg else max(z.top, s.fvg[1])
            stop = base + p.stop_buffer_atr * a
            if retest:
                stop = max(stop, self.h[u] + p.stop_buffer_atr * a)
            risk = stop - entry
        if risk < p.min_stop_atr * a:
            risk = p.min_stop_atr * a
            stop = entry - risk if bull else entry + risk
        if risk > p.max_stop_atr * a:
            return None, "stop muito largo"

        tz = self.zones(u, self.tph, self.tpl, p.target_pivot_k, p.target_lookback)
        if bull:
            ahead = sorted((z2 for z2 in tz if z2.bottom > entry + 0.25 * a), key=lambda z2: z2.bottom)
            tgts = [z2.bottom for z2 in ahead]
        else:
            ahead = sorted((z2 for z2 in tz if z2.top < entry - 0.25 * a), key=lambda z2: -z2.top)
            tgts = [z2.top for z2 in ahead]
        sign = 1 if bull else -1
        projected = False
        if not tgts:
            projected = True
            tp1 = entry + sign * MIN_RR * risk
            tp2 = entry + sign * 3 * risk
        else:
            tp1 = tgts[0]
            nxt = [x for x in tgts[1:] if abs(x - tp1) > 0.5 * a]
            tp2 = nxt[0] if nxt else entry + sign * max(3 * risk, abs(tp1 - entry) * 1.5)
        rr1 = abs(tp1 - entry) / risk
        if rr1 < MIN_RR:
            return None, "alvo muito perto (R:R < 2)"
        reasons = list(s.reasons)
        if retest:
            reasons.append("2ª confirmação: reteste da zona segurou ✅")
        return Signal(s.direction, confidence, s.score, entry, stop, tp1, tp2,
                      projected, reasons, u, retest), "ok"


def fmt(x: float) -> str:
    if x >= 1000:
        return f"{x:,.2f}"
    if x >= 10:
        return f"{x:.3f}"
    return f"{x:.5f}"
