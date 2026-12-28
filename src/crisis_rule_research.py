"""Pesquisa (28/12/2026): a "regra de crise" (esperar 24h depois de um choque) ajuda?

Só pesquisa: nada no sistema muda. Forex ALTA (Varrida), 7 pares, ~10 anos (Dukascopy).

Duas formas de achar "choques":
 1) PREÇO: candle de 1h com amplitude >= 4x a mediana dos 20 dias anteriores (no próprio par).
 2) EVENTOS REAIS (lista fixa, horários aproximados em UTC; fim de semana -> abertura de domingo).

Compara os sinais que saíram nas 24h depois de um choque com os sinais normais.
Regra fixada ANTES de ver o resultado — a regra de crise VALE A PENA se, no critério 1:
  média depois de choque <= média normal - 0,20R  E  média depois de choque < 0  E  >= 30 trades.
Resultado passado não garante resultado futuro.
"""

from __future__ import annotations

import sys
import traceback

import numpy as np
import pandas as pd

import data
import longdata
from config import WATCHLIST
from model_stats import trades_for
from strategy import Engine

SHOCK_MULT = 4.0
LOOKBACK = 480  # candles de 1h (~20 dias de mercado)
WINDOW = pd.Timedelta(hours=24)
SIGNAL_DELAY = pd.Timedelta(hours=4)  # o sinal sai no fechamento do candle de 4h

EVENTS = {  # horário aproximado em que a notícia saiu (UTC)
    "Brexit (resultado)": "2016-06-24 03:00",
    "Eleição Trump 2016": "2016-11-09 04:00",
    "EUA atacam Síria": "2017-04-07 01:00",
    "Míssil Coreia do Norte sobre o Japão": "2017-08-28 22:00",
    "EUA/RU/FR atacam Síria (sábado)": "2018-04-15 21:00",
    "Morte de Soleimani": "2020-01-03 01:00",
    "Irã ataca bases dos EUA": "2020-01-07 23:30",
    "Rússia invade a Ucrânia": "2022-02-24 03:00",
    "Ataque do Hamas (sábado)": "2023-10-08 21:00",
    "Irã ataca Israel (sábado)": "2024-04-14 21:00",
    "Irã lança mísseis contra Israel": "2024-10-01 16:30",
    "Israel ataca o Irã": "2025-06-13 00:00",
    "EUA atacam o Irã (sábado)": "2025-06-22 22:00",
}


def shocks(h1: pd.DataFrame) -> pd.DatetimeIndex:
    rng = (h1["high"] - h1["low"]).astype(float)
    med = rng.shift(1).rolling(LOOKBACK, min_periods=LOOKBACK // 2).median()
    hit = rng >= SHOCK_MULT * med
    return (h1.index[hit.fillna(False).to_numpy()] + pd.Timedelta(hours=1))  # fim do candle


def after(sig: pd.Timestamp, ends: np.ndarray, lo: pd.Timedelta, hi: pd.Timedelta) -> bool:
    """Existe choque terminado entre sig-hi e sig-lo?"""
    a = np.searchsorted(ends, np.datetime64(sig - hi), side="left")
    b = np.searchsorted(ends, np.datetime64(sig - lo), side="right")
    return b > a


def stat(rs: list[float]) -> str:
    if not rs:
        return "0 | – | – | –"
    a = np.array(rs)
    return f"{len(a)} | {(a > 0).mean():.0%} | {a.mean():+.2f}R | {a.sum():+.0f}R"


def main() -> int:
    groups = {"normal": [], "0-24h depois de choque": [], "24-72h depois de choque": []}
    ev_rows = []
    ev_times = {k: pd.Timestamp(v, tz="UTC") for k, v in EVENTS.items()}
    all_trades = []
    n_shocks = 0
    for a in [x for x in WATCHLIST if x.market == "forex"]:
        try:
            h1 = longdata.forex_hourly(a, 2016)
            sh = shocks(h1)
            n_shocks += len(sh)
            ends = np.array(sh.tz_convert("UTC").tz_localize(None), dtype="datetime64[ns]")
            eng = Engine(data.resample_4h(h1, a), data.daily(a, 4200), a.tz)
            for tr in trades_for(eng, a)["VARRIDA"]:
                sig = pd.Timestamp(tr["time"])
                sig = (sig.tz_localize("UTC") if sig.tzinfo is None else sig.tz_convert("UTC")) + SIGNAL_DELAY
                sig_n = sig.tz_localize(None)
                if after(sig_n, ends, pd.Timedelta(0), WINDOW):
                    groups["0-24h depois de choque"].append(tr["r"])
                elif after(sig_n, ends, WINDOW, pd.Timedelta(hours=72)):
                    groups["24-72h depois de choque"].append(tr["r"])
                else:
                    groups["normal"].append(tr["r"])
                all_trades.append((a.name, sig, tr["r"]))
            print(f"ok {a.name}: {len(sh)} choques, {h1.index.min():%Y-%m} → {h1.index.max():%Y-%m}", flush=True)
        except Exception:  # noqa: BLE001
            traceback.print_exc()

    for name, t0 in ev_times.items():
        got = [(p, s, r) for p, s, r in all_trades if t0 <= s < t0 + WINDOW]
        txt = ", ".join(f"{p} {r:+.1f}R" for p, _, r in got) or "nenhum sinal"
        ev_rows.append((name, t0, got, txt))

    print("\n# Regra de crise — esperar 24h depois de um choque ajuda?\n")
    print(f"Forex ALTA (Varrida), 7 pares, 2016–2026. Choques de preço encontrados: {n_shocks} "
          f"(candle de 1h com amplitude ≥ {SHOCK_MULT:.0f}x o normal).\n")
    print("Grupo | Trades | Ganhos | Média | Total")
    for k, v in groups.items():
        print(f"{k} | {stat(v)}")
    ev_all = [r for _, _, got, _ in ev_rows for _, _, r in got]
    print(f"\nEventos reais (sinais nas 24h depois): {stat(ev_all)}")
    for name, t0, _, txt in ev_rows:
        print(f"  {t0:%d/%m/%Y} {name}: {txt}")
    n, s = groups["normal"], groups["0-24h depois de choque"]
    ok = len(s) >= 30 and np.mean(s) < 0 and np.mean(s) <= np.mean(n) - 0.20 if s and n else False
    print(f"\n**Regra de crise vale a pena:** {'SIM' if ok else 'NÃO (pela regra fixada antes)'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
