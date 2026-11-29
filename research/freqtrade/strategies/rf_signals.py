"""Sinais de ENTRADA (long) das estratégias pré-registradas, em 4h, sem otimização.

Cada função recebe o DataFrame OHLCV de 4h e devolve uma Series booleana: sinal no FECHAMENTO do candle.
Indicadores e limites = os dos arquivos originais do freqtrade-strategies (ou o padrão da indicação clássica).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import talib.abstract as ta
import freqtrade.vendor.qtpylib.indicators as qtpylib
import technical.indicators as ftt


def _cross_above(a: pd.Series, b) -> pd.Series:
    return qtpylib.crossed_above(a, b)


def donchian(df: pd.DataFrame, n: int = 120) -> pd.Series:
    hh = df["high"].rolling(n).max().shift(1)
    return ((df["close"] > hh) & (df["close"].shift(1) <= hh.shift(1))).fillna(False)


def turtle55(df): return donchian(df, 330)


def s001(df):
    ema20, ema50 = ta.EMA(df, timeperiod=20), ta.EMA(df, timeperiod=50)
    ha = qtpylib.heikinashi(df)
    return (_cross_above(ema20, ema50) & (ha["close"] > ema20) & (ha["open"] < ha["close"])).fillna(False)


def _fisher_rsi(rsi):
    x = 0.1 * (rsi - 50)
    return (np.exp(2 * x) - 1) / (np.exp(2 * x) + 1)


def s002(df):
    stoch = ta.STOCH(df)
    rsi = ta.RSI(df)
    bb = qtpylib.bollinger_bands(qtpylib.typical_price(df), window=20, stds=2)
    return ((rsi < 30) & (stoch["slowk"] < 20) & (bb["lower"] > df["close"])
            & (ta.CDLHAMMER(df) == 100)).fillna(False)


def s003(df):
    rsi = ta.RSI(df)
    fisher = _fisher_rsi(rsi)
    mfi = ta.MFI(df)
    sf = ta.STOCHF(df)
    sma = ta.SMA(df, timeperiod=40)
    ema5, ema10 = ta.EMA(df, timeperiod=5), ta.EMA(df, timeperiod=10)
    ema50, ema100 = ta.EMA(df, timeperiod=50), ta.EMA(df, timeperiod=100)
    return ((rsi < 28) & (rsi > 0) & (df["close"] < sma) & (fisher < -0.94) & (mfi < 16.0)
            & ((ema50 > ema100) | _cross_above(ema5, ema10))
            & (sf["fastd"] > sf["fastk"]) & (sf["fastd"] > 0)).fillna(False)


def s004(df):
    adx, slowadx, cci = ta.ADX(df), ta.ADX(df, 35), ta.CCI(df)
    st = ta.STOCHF(df, 5)
    slow = ta.STOCHF(df, 50)
    mv = df["volume"].rolling(12).mean()
    fk, fd = st["fastk"], st["fastd"]
    sk, sd = slow["fastk"], slow["fastd"]
    return (((adx > 50) | (slowadx > 26)) & (cci < -100)
            & (fk.shift(1) < 20) & (fd.shift(1) < 20)
            & (sk.shift(1) < 30) & (sd.shift(1) < 30)
            & (fk.shift(1) < fd.shift(1)) & (fk > fd)
            & (mv > 0.75) & (df["close"] > 0.000001)).fillna(False)


def hlhb(df):
    hl2 = (df["close"] + df["open"]) / 2
    rsi = ta.RSI(df.assign(hl2=hl2), timeperiod=10, price="hl2")
    ema5, ema10 = ta.EMA(df, timeperiod=5), ta.EMA(df, timeperiod=10)
    return (_cross_above(rsi, 50) & _cross_above(ema5, ema10) & (ta.ADX(df) > 25)
            & (df["volume"] > 0)).fillna(False)


def supertrend3(df):
    ok = pd.Series(True, index=df.index)
    for m, p in ((4, 8), (7, 9), (1, 8)):
        _, stx = ftt.supertrend(df, period=p, multiplier=m)
        ok &= (pd.Series(stx, index=df.index).fillna("") == "up")
    return (ok & (df["volume"] > 0)).fillna(False)


def bandtastic(df):
    bb = qtpylib.bollinger_bands(qtpylib.typical_price(df), window=20, stds=1)
    return ((df["close"] < bb["lower"]) & (df["volume"] > 0)).fillna(False)


def trend_obv(df):
    trend = df["close"].ewm(span=20, adjust=False).mean()
    obv = pd.Series(ta.OBV(df["close"], df["volume"]), index=df.index)
    return ((df["close"] > trend) & (df["close"].shift(1) <= trend.shift(1)) & (obv > obv.shift(1))).fillna(False)


def volsys(df):
    atr2 = ta.ATR(df, timeperiod=14) * 2.0
    chg = df["close"].diff()
    return (chg > atr2.shift(1)).fillna(False)


def macd_ema200(df):
    m = ta.MACD(df, fastperiod=12, slowperiod=26, signalperiod=9)
    return (_cross_above(m["macd"], m["macdsignal"]) & (m["macd"] < 0)
            & (df["close"] > ta.EMA(df, timeperiod=200))).fillna(False)


def rsi_rev(df):
    rsi = ta.RSI(df, timeperiod=14)
    return (_cross_above(rsi, 30) & (df["close"] > ta.EMA(df, timeperiod=200))).fillna(False)


def squeeze(df):
    c = df["close"]
    mid = c.rolling(20).mean()
    sd = c.rolling(20).std(ddof=0)
    atr = pd.Series(ta.ATR(df, timeperiod=14), index=df.index)
    kc = 1.5 * atr
    sq = ((mid + 2 * sd) < (mid + kc)) & ((mid - 2 * sd) > (mid - kc))
    run = sq.astype(int).groupby((~sq).cumsum()).cumsum()
    return ((run.shift(1) >= 6) & (c > mid + 2 * sd)).fillna(False)


SIGNALS = {
    "donchian": donchian, "s001": s001, "s002": s002, "s003": s003, "s004": s004, "hlhb": hlhb,
    "supertrend": supertrend3, "bandtastic": bandtastic, "trendobv": trend_obv, "volsys": volsys,
    "turtle55": turtle55, "macd200": macd_ema200, "rsirev": rsi_rev, "squeeze": squeeze,
}
ORDER = [k for k in SIGNALS if k != "donchian"]  # as 13 estratégias pré-registradas


def daily_trend_up(daily: pd.DataFrame, fast: int = 20, slow: int = 50) -> pd.Series:
    """True nos dias em que o diário está em alta (mesma regra do projeto). Index = data do dia."""
    c = daily["close"]
    f = c.ewm(span=fast, adjust=False).mean()
    s = c.ewm(span=slow, adjust=False).mean()
    up = (c > s) & (f > s)
    up.iloc[:slow] = False  # aquecimento (projeto: 'flat')
    return up


def map_daily(df4h: pd.DataFrame, up: pd.Series) -> pd.Series:
    """Para cada candle de 4h com data D (UTC), usa a tendência do dia D-2 (mesma defasagem do projeto)."""
    s = up.copy()
    s.index = pd.DatetimeIndex(s.index).normalize() + pd.Timedelta(days=2)
    s = s[~s.index.duplicated(keep="last")].sort_index()
    left = pd.DataFrame({"day": pd.DatetimeIndex(df4h["date"]).normalize()}, index=df4h.index)
    right = pd.DataFrame({"day": s.index, "v": s.to_numpy(dtype=bool)})
    left["day"] = left["day"].astype(right["day"].dtype)
    m = pd.merge_asof(left.reset_index(drop=True), right, on="day")
    return pd.Series(m["v"].fillna(False).to_numpy(dtype=bool), index=df4h.index)
