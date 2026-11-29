"""Estratégias de pesquisa para o Freqtrade (4h, só long). NÃO é para operar. Backtest apenas.

Moldura igual para todas: stop = entrada − 2 ATR(14) do candle do sinal; alvo = +2R; saída por tempo = 90 candles.
Seleção por variável de ambiente: RF_STRAT (nome em rf_signals.SIGNALS) e RF_FILTER (raw|daily).
"""
from __future__ import annotations

import os
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
import talib.abstract as ta
from freqtrade.persistence import Trade
from freqtrade.strategy import IStrategy, stoploss_from_absolute
from pandas import DataFrame

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rf_signals as rs  # noqa: E402

MAX_HOLD = 90
ATR_MULT = 2.0
RR = 2.0


class RFStrategy(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "4h"
    can_short = False
    startup_candle_count = int(os.environ.get("RF_STARTUP", "130"))
    process_only_new_candles = True
    minimal_roi = {"0": 100}      # inativo; o alvo vem do custom_roi
    stoploss = -0.99              # inativo; o stop vem do custom_stoploss
    use_custom_stoploss = True
    use_custom_roi = True
    use_exit_signal = True
    order_types = {"entry": "market", "exit": "market", "stoploss": "market", "stoploss_on_exchange": False}

    strat_name = os.environ.get("RF_STRAT", "donchian")
    filter_mode = os.environ.get("RF_FILTER", "daily")

    def informative_pairs(self):
        if self.filter_mode == "daily":
            return [(p, "1d") for p in self.dp.current_whitelist()]
        return []

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["atr"] = ta.ATR(dataframe, timeperiod=14)
        dataframe["sig"] = rs.SIGNALS[self.strat_name](dataframe)
        if self.filter_mode == "daily":
            d = self.dp.get_pair_dataframe(metadata["pair"], "1d")
            if os.environ.get("RF_DEBUG"):
                print("DAILY", metadata["pair"], d["date"].iloc[0], len(d), "4h", dataframe["date"].iloc[0])
            up = rs.daily_trend_up(d.set_index("date"))
            dataframe["d_up"] = rs.map_daily(dataframe, up)
        else:
            dataframe["d_up"] = True
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[dataframe["sig"] & dataframe["d_up"] & dataframe["atr"].notna(), "enter_long"] = 1
        if os.environ.get("RF_DEBUG"):
            print("ENTRY", metadata["pair"], int(dataframe["sig"].sum()), int(dataframe["d_up"].sum()), int((dataframe["enter_long"] == 1).sum()))
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return dataframe

    # -- moldura de saída ------------------------------------------------------------------
    def _levels(self, pair: str, trade: Trade) -> tuple[float, float] | None:
        stop = trade.get_custom_data("stop")
        tp = trade.get_custom_data("tp")
        if stop is not None:
            return float(stop), float(tp)
        df, _ = self.dp.get_analyzed_dataframe(pair, self.timeframe)
        sig = df[df["date"] < trade.open_date_utc]
        if sig.empty:
            return None
        atr = float(sig["atr"].iloc[-1])
        entry = float(trade.open_rate)
        stop = entry - ATR_MULT * atr
        tp = entry + RR * (entry - stop)
        trade.set_custom_data("stop", stop)
        trade.set_custom_data("tp", tp)
        return stop, tp

    def custom_stoploss(self, pair, trade, current_time, current_rate, current_profit, after_fill, **kw):
        lv = self._levels(pair, trade)
        if lv is None:
            return None
        return stoploss_from_absolute(lv[0], current_rate, is_short=False, leverage=trade.leverage)

    def custom_roi(self, pair, trade, current_time, trade_duration, entry_tag, side, **kw):
        lv = self._levels(pair, trade)
        if lv is None:
            return None
        return (lv[1] / float(trade.open_rate) - 1.0)

    def custom_exit(self, pair, trade, current_time, current_rate, current_profit, **kw):
        if (current_time - trade.open_date_utc) >= pd.Timedelta(hours=4 * MAX_HOLD):
            return "timeout"
        return None


class DonchianProjectFT(RFStrategy):
    """O Donchian 20d do projeto, versão Freqtrade (só compra)."""
    strat_name = "donchian"
    filter_mode = "daily"
