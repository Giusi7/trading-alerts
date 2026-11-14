"""Testa quais tickers de cripto têm dados de 1h bons no Yahoo (2 anos)."""

from __future__ import annotations

import os
import sys

import data

CANDIDATES = [
    "XMR-USD", "EOS-USD", "XTZ-USD", "VET-USD", "THETA-USD", "EGLD-USD", "SAND-USD",
    "MANA-USD", "AXS-USD", "CHZ-USD", "CRV-USD", "MKR-USD", "COMP-USD", "SNX-USD",
    "LDO-USD", "INJ-USD", "RUNE-USD", "KAVA-USD", "ZEC-USD", "DASH-USD", "NEO-USD",
    "QNT-USD", "FLOW-USD", "GALA-USD", "ENJ-USD", "BAT-USD", "1INCH-USD", "ZIL-USD",
    "KSM-USD", "FET-USD", "AR-USD", "XDC-USD", "HNT-USD", "ROSE-USD", "MINA-USD",
    "CFX-USD", "IOTA-USD", "RENDER-USD", "JASMY-USD", "PEPE24478-USD", "TON11419-USD",
    "APT21794-USD", "ARB11841-USD", "OP-USD", "IMX10603-USD", "GRT6719-USD",
    "STX4847-USD", "WIF-USD", "BONK-USD", "SEI-USD", "TIA22861-USD", "FLOKI-USD",
    "ONDO-USD", "ENA-USD", "POL28321-USD", "HYPE32196-USD", "TAO22974-USD", "KAS-USD",
]


def main() -> int:
    os.makedirs("results", exist_ok=True)
    lines = ["# Teste de tickers de cripto (Yahoo, 1h)", "", "| Ticker | Candles 1h | Desde | Preço |",
             "|---|---|---|---|"]
    for t in CANDIDATES:
        try:
            df = data.yahoo(t, "1h", 728)
            lines.append(f"| {t} | {len(df)} | {df.index[0]:%Y-%m-%d} | {df['close'].iloc[-1]:.6g} |")
        except Exception as e:  # noqa: BLE001
            lines.append(f"| {t} | ERRO | {type(e).__name__} | – |")
        print(lines[-1], flush=True)
    with open("results/check_tickers.md", "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
