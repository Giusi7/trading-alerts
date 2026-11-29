"""Utilidades comuns da pesquisa Freqtrade (dados, estatística, bootstrap)."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

COST_BASE = 0.0015   # 0,15 % ida e volta (projeto)
COST_HARD = 0.0030   # 0,30 % ida e volta (duro)


def load_pair(datadir: Path, base: str, tf: str = "4h") -> pd.DataFrame:
    df = pd.read_feather(datadir / f"{base}_USD-{tf}.feather")
    df["date"] = pd.to_datetime(df["date"], utc=True)
    return df.set_index("date")


def pairs(datadir: Path) -> list[str]:
    return (datadir / "_pairs.txt").read_text().split()


def kraken_bases(datadir: Path) -> list[str]:
    """Pares com arquivo de dados que existem na Kraken (todos menos THETA e IOTA)."""
    return [p.split("/")[0] for p in pairs(datadir) if p.split("/")[0] not in ("THETA", "IOTA")]


def split_time(frames: dict[str, pd.DataFrame]) -> pd.Timestamp:
    first = min(f.index[0] for f in frames.values())
    last = max(f.index[-1] for f in frames.values())
    return first + (last - first) / 2


def summarize(r: np.ndarray) -> dict:
    r = np.asarray(r, float)
    if len(r) == 0:
        return {"n": 0, "win": float("nan"), "avg": float("nan")}
    return {"n": int(len(r)), "win": float((r > 0).mean() * 100), "avg": float(r.mean())}


def month_blocks(times: pd.Series) -> np.ndarray:
    return pd.PeriodIndex(pd.to_datetime(times, utc=True).dt.tz_localize(None), freq="M").astype(str).to_numpy()


def block_bootstrap_ci(r: np.ndarray, blocks: np.ndarray, level: float = 0.95, n: int = 10000,
                       seed: int = 1) -> tuple[float, float, float]:
    """IC da média sorteando MESES inteiros (trades do mesmo mês andam juntos).
    Retorna (baixo, alto, p unilateral de média <= 0)."""
    rng = np.random.default_rng(seed)
    r = np.asarray(r, float)
    ub = np.unique(blocks)
    sums = np.array([r[blocks == b].sum() for b in ub])
    cnts = np.array([(blocks == b).sum() for b in ub])
    k = len(ub)
    idx = rng.integers(0, k, size=(n, k))
    m = sums[idx].sum(1) / np.maximum(cnts[idx].sum(1), 1)
    a = (1 - level) / 2
    return float(np.quantile(m, a)), float(np.quantile(m, 1 - a)), float((m <= 0).mean())
