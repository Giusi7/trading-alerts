#!/bin/bash
# Detector de viés do Freqtrade na versão Freqtrade do Donchian (variante com diário).
# Uso: run_bias.sh <ftdir> <freqtrade_bin>
FT=$1; BIN=$2
cd "$FT" || exit 1
STR=/home/user/trading-alerts/research/freqtrade/strategies
export RF_STRAT=donchian RF_FILTER=daily
PAIRS="BTC/USD ETH/USD SOL/USD XRP/USD ADA/USD DOGE/USD LINK/USD AVAX/USD"
echo "=== lookahead-analysis"
$BIN lookahead-analysis -c config.json --userdir user_data --strategy-path $STR --strategy DonchianProjectFT \
  --datadir user_data/data/kraken --timeframe 4h --timerange 20250401-20251101 --fee 0 -p $PAIRS --minimum-trade-amount 10 --targeted-trade-amount 20 \
  --lookahead-analysis-exportfilename user_data/lookahead.csv 2>&1 | grep -v -i -E "FutureWarning|import freqtrade.vendor"
echo "=== recursive-analysis"
$BIN recursive-analysis -c config.json --userdir user_data --strategy-path $STR --strategy DonchianProjectFT \
  --datadir user_data/data/kraken --timeframe 4h --timerange 20241201-20261129 -p BTC/USD ETH/USD SOL/USD --startup-candle 199 399 2>&1 | grep -v -i -E "FutureWarning|import freqtrade.vendor"
