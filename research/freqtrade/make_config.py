"""Gera o config.json de pesquisa (só backtest, dry-run, sem chaves)."""
import json
import sys
from pathlib import Path

d = Path(sys.argv[1])  # .../data/kraken
out = Path(sys.argv[2])
pairs = [p for p in (d / "_pairs.txt").read_text().split() if p.split("/")[0] not in ("THETA", "IOTA")]
cfg = {
    "max_open_trades": -1, "stake_currency": "USD", "stake_amount": 100000, "dry_run": True,
    "dry_run_wallet": 10000000000, "timeframe": "4h", "trading_mode": "spot", "cancel_open_orders_on_exit": False,
    "unfilledtimeout": {"entry": 10, "exit": 10, "unit": "minutes"},
    "entry_pricing": {"price_side": "other", "use_order_book": False},
    "exit_pricing": {"price_side": "other", "use_order_book": False},
    "exchange": {"name": "kraken", "key": "", "secret": "", "pair_whitelist": pairs, "pair_blacklist": [],
                 "ccxt_config": {}, "ccxt_async_config": {}},
    "pairlists": [{"method": "StaticPairList"}],
    "internals": {"process_throttle_secs": 5},
    "bot_name": "pesquisa", "initial_state": "stopped", "force_entry_enable": False,
}
out.write_text(json.dumps(cfg, indent=1))
