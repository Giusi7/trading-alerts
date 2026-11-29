"""Cria o conjunto de dados ESPELHO (preço invertido) para testar o lado VENDA dentro do Freqtrade.

Por quê: o Freqtrade só vende a descoberto em futuros, e a Kraken (a única exchange liberada aqui) não tem
futuros no Freqtrade. Uma COMPRA no preço invertido K/p equivale (aproximadamente) a uma VENDA no preço p.
 - os sinais de rompimento (Donchian) são exatamente simétricos (a inversão é monotônica);
 - ATR/stop em R ficam aproximados (distância do stop em 1/p ≠ em p; diferença pequena para movimentos de 2 ATR);
 - K = (1º fechamento)^2 por moeda: só mantém a escala parecida (o R não depende de escala).
Uso: python research/freqtrade/make_mirror.py <data/kraken> <data_inv/kraken>
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pandas as pd


def main() -> None:
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])
    dst.mkdir(parents=True, exist_ok=True)
    shutil.copy(src / "_pairs.txt", dst / "_pairs.txt")
    for f in sorted(src.glob("*.feather")):
        df = pd.read_feather(f)
        if f.name.endswith("-4h.feather"):
            k = float(df["close"].iloc[0]) ** 2
            kk = {f.name.split("-")[0]: k}
        else:
            k = float(pd.read_feather(src / f.name.replace("-1d", "-4h"))["close"].iloc[0]) ** 2
        out = df.copy()
        out["open"] = k / df["open"]
        out["high"] = k / df["low"]
        out["low"] = k / df["high"]
        out["close"] = k / df["close"]
        out.to_feather(dst / f.name)


if __name__ == "__main__":
    main()
