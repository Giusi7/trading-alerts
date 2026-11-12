"""Download de preços (grátis) e montagem dos candles de 4h.

Fonte principal: Yahoo Finance (forex, cripto, ações).
Reserva para cripto: Kraken (API pública).

Os candles de 4h são montados a partir dos de 1h, alinhados como no
TradingView: forex começa às 17:00 de Nova York, cripto às 00:00 UTC e
ações na abertura do pregão.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

import pandas as pd
import requests

from config import Asset

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) trading-alerts/1.0"}
COLS = ["open", "high", "low", "close"]

# Minutos de espera após o fechamento do candle antes de confiar no dado
# (ações europeias no Yahoo podem vir com atraso).
SETTLE_MIN = {"forex": 3, "crypto": 3, "us_stock": 5, "eu_stock": 20}


def _get(url: str, params: dict | None = None, tries: int = 3) -> dict:
    last: Exception | None = None
    for i in range(tries):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=30)
            if r.status_code == 429:
                raise RuntimeError("rate limited (429)")
            r.raise_for_status()
            return r.json()
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 * (i + 1))
    raise RuntimeError(f"Falha ao baixar {url}: {last}")


def yahoo(symbol: str, interval: str, days: int) -> pd.DataFrame:
    now = int(time.time())
    params = {
        "interval": interval,
        "period1": now - days * 86400,
        "period2": now,
        "includePrePost": "false",
    }
    data = None
    for host in ("query1", "query2"):
        try:
            data = _get(f"https://{host}.finance.yahoo.com/v8/finance/chart/{symbol}", params)
            break
        except RuntimeError:
            continue
    if data is None:
        raise RuntimeError(f"Yahoo indisponível para {symbol}")
    res = (data.get("chart") or {}).get("result") or []
    if not res or not res[0].get("timestamp"):
        raise RuntimeError(f"Yahoo sem dados para {symbol}")
    r = res[0]
    q = r["indicators"]["quote"][0]
    df = pd.DataFrame(
        {c: q.get(c) for c in COLS},
        index=pd.to_datetime(r["timestamp"], unit="s", utc=True),
    ).dropna()
    df = df[~df.index.duplicated(keep="last")].sort_index()
    return df.astype(float)


def kraken_1h(pair: str) -> pd.DataFrame:
    data = _get("https://api.kraken.com/0/public/OHLC", {"pair": pair, "interval": 60})
    if data.get("error"):
        raise RuntimeError(f"Kraken: {data['error']}")
    key = next(k for k in data["result"] if k != "last")
    rows = data["result"][key]
    df = pd.DataFrame(rows, columns=["t", "open", "high", "low", "close", "vwap", "vol", "n"])
    df.index = pd.to_datetime(df["t"].astype(int), unit="s", utc=True)
    return df[COLS].astype(float)


def hourly(asset: Asset, days: int = 60) -> pd.DataFrame:
    try:
        return yahoo(asset.yahoo, "1h", days)
    except RuntimeError:
        if asset.kraken:
            return kraken_1h(asset.kraken)
        raise


def daily(asset: Asset, days: int = 500) -> pd.DataFrame:
    return yahoo(asset.yahoo, "1d", days)


def _hm(s: str) -> int:
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def resample_4h(h1: pd.DataFrame, asset: Asset, now: datetime | None = None) -> pd.DataFrame:
    """Agrupa candles de 1h em candles de 4h alinhados como no TradingView.

    Retorna só candles *fechados* (fim + tempo de assentamento ≤ agora).
    Colunas: open, high, low, close, end (fim do candle, UTC).
    """
    if h1.empty:
        return h1.assign(end=pd.Series(dtype="datetime64[ns, UTC]"))
    now = now or datetime.now(timezone.utc)
    local = h1.index.tz_convert(asset.tz)
    mins = local.hour * 60 + local.minute
    since_anchor = (mins - _hm(asset.anchor)) % 1440
    offset = pd.to_timedelta(since_anchor % 240, unit="m")
    # Calcula o início do candle em UTC (evita erros na troca de horário de verão)
    bucket_utc = (h1.index - offset).floor("min")
    bucket_local = bucket_utc.tz_convert(asset.tz)

    g = h1.groupby(bucket_local)
    out = pd.DataFrame(
        {
            "open": g["open"].first(),
            "high": g["high"].max(),
            "low": g["low"].min(),
            "close": g["close"].last(),
        }
    )
    end_local = out.index + pd.Timedelta(hours=4)
    if asset.session_close:
        close_min = _hm(asset.session_close)
        day_close = out.index.normalize() + pd.to_timedelta(close_min, unit="m")
        end_local = end_local.where(end_local <= day_close, day_close)
    out.index = out.index.tz_convert("UTC")
    out["end"] = pd.DatetimeIndex(end_local).tz_convert("UTC")

    settle = pd.Timedelta(minutes=SETTLE_MIN.get(asset.market, 5))
    out = out[out["end"] + settle <= pd.Timestamp(now)]
    return out


def closed_1h(h1: pd.DataFrame, asset: Asset, now: datetime | None = None) -> pd.DataFrame:
    """Candles de 1h já fechados, com a coluna 'end'."""
    now = now or datetime.now(timezone.utc)
    df = h1.copy()
    df["end"] = df.index + pd.Timedelta(hours=1)
    if asset.session_close:
        local_end = df["end"].dt.tz_convert(asset.tz)
        day_close = local_end.dt.normalize() + pd.to_timedelta(_hm(asset.session_close), unit="m")
        df["end"] = local_end.where(local_end <= day_close, day_close).dt.tz_convert("UTC")
    settle = pd.Timedelta(minutes=SETTLE_MIN.get(asset.market, 5))
    return df[df["end"] + settle <= pd.Timestamp(now)]


def fx_rates(latest_close: dict[str, float]) -> dict[str, float]:
    """Quanto vale 1 unidade de cada moeda em USD, a partir dos pares da lista."""
    r = {"USD": 1.0}
    if "EUR/USD" in latest_close:
        r["EUR"] = latest_close["EUR/USD"]
    if "GBP/USD" in latest_close:
        r["GBP"] = latest_close["GBP/USD"]
    if "AUD/USD" in latest_close:
        r["AUD"] = latest_close["AUD/USD"]
    if "USD/JPY" in latest_close:
        r["JPY"] = 1.0 / latest_close["USD/JPY"]
    if "USD/CHF" in latest_close:
        r["CHF"] = 1.0 / latest_close["USD/CHF"]
    if "USD/CAD" in latest_close:
        r["CAD"] = 1.0 / latest_close["USD/CAD"]
    return r


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ago(**kw) -> datetime:
    return utcnow() - timedelta(**kw)


def expected_last_end(asset: Asset, now: datetime) -> pd.Timestamp:
    """Fim (UTC) do último candle de 4h que JÁ deveria estar fechado e assentado.

    Usado para não baixar dados à toa: se a memória já tem esse candle, pula.
    (Não considera feriados — nesse caso só baixa e não acha nada novo.)
    """
    settle = timedelta(minutes=SETTLE_MIN.get(asset.market, 5))
    ref = pd.Timestamp(now - settle).tz_convert(asset.tz)
    if not asset.session_close:
        mins = ref.hour * 60 + ref.minute
        offset = (mins - _hm(asset.anchor)) % 1440 % 240
        end = (ref - pd.Timedelta(minutes=offset)).floor("min")
        return end.tz_convert("UTC")
    o, c = _hm(asset.anchor), _hm(asset.session_close)
    ends = []
    for back in range(0, 6):
        day = (ref - pd.Timedelta(days=back)).normalize()
        if day.weekday() >= 5:
            continue
        m = o + 240
        while m < c:
            ends.append(day + pd.Timedelta(minutes=m))
            m += 240
        ends.append(day + pd.Timedelta(minutes=c))
    past = [e for e in ends if e <= ref]
    return max(past).tz_convert("UTC")
