"""Roda as 13 estratégias pré-registradas × 2 variantes (raw/daily) no Freqtrade (LONG, dados reais) e salva os trades.
Uso: python run_grid.py <ftdir> <outdir> [paralelo=3]
(Os trades ficam em <outdir>/ft_<estratégia>_<variante>.csv.)"""
from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "strategies"))
import ft_run  # noqa: E402
import rf_signals as rs  # noqa: E402


def one(args):
    ftdir, out, strat, flt = args
    f = out / f"ft_{strat}_{flt}.csv"
    if f.exists():
        return strat, flt, "cache"
    tag = f"{strat}_{flt}"
    tr = ft_run.run_backtest(ftdir, "RFStrategy", "user_data/data/kraken", tag,
                             env_extra={"RF_STRAT": strat, "RF_FILTER": flt})
    tr.to_csv(f, index=False)
    return strat, flt, len(tr)


def main() -> None:
    ftdir, out = Path(sys.argv[1]), Path(sys.argv[2])
    par = int(sys.argv[3]) if len(sys.argv) > 3 else 3
    out.mkdir(parents=True, exist_ok=True)
    jobs = [(ftdir, out, s, f) for s in rs.ORDER for f in ("daily", "raw")]
    with ThreadPoolExecutor(par) as ex:
        for res in ex.map(one, jobs):
            print(res, flush=True)


if __name__ == "__main__":
    main()
