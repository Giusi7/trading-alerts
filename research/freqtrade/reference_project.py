"""Referência: Donchian do PROJETO (src/models.donchian_idea + research.simulate) sobre os mesmos dados do Freqtrade.
Saída: <out>/project_donchian_trades.csv  (asset, time, exit, dir, r, entry, stop, risk)
Uso: python research/freqtrade/reference_project.py <userdir/data/kraken> <outdir>"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402,F401
from config import WATCHLIST  # noqa: E402
from models import donchian_idea  # noqa: E402
from research import Trade, cost_price, simulate  # noqa: E402
from strategy import Engine  # noqa: E402


def main() -> None:
    d = Path(sys.argv[1])
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for a in WATCHLIST:
        if a.market != "crypto":
            continue
        base = a.name.split("/")[0]
        f = d / f"{base}_USD-4h.feather"
        if not f.exists():
            continue
        h4 = common.load_pair(d, base, "4h")
        h4["end"] = h4.index + pd.Timedelta(hours=4)
        daily = common.load_pair(d, base, "1d")
        eng = Engine(h4, daily, "UTC")
        busy = -1
        for t in range(60, eng.n):
            if t <= busy:
                continue
            idea = donchian_idea(eng, t)
            if not idea:
                continue
            tr = Trade(a.name, a.market, t, eng.df.index[t], idea.direction, idea.entry, idea.stop, idea.tp1)
            res = simulate(eng, tr, cost_price(a, idea.entry))
            if res is None:
                break
            rows.append({"asset": base, "time": eng.df.index[t], "exit": eng.df.index[res[1]],
                         "dir": idea.direction, "r": res[0], "entry": idea.entry, "stop": idea.stop,
                         "risk": abs(idea.entry - idea.stop)})
            busy = res[1]
    df = pd.DataFrame(rows)
    df.to_csv(out / "project_donchian_trades.csv", index=False)
    split = common.split_time({b: common.load_pair(d, b) for b in common.pairs(d) and [p.split('/')[0] for p in common.pairs(d)]})
    for name, sel in (("TODOS (compra+venda)", df), ("só COMPRA", df[df.dir == "BUY"]), ("só VENDA", df[df.dir == "SELL"])):
        a, b = sel[sel.time < split], sel[sel.time >= split]
        print(f"{name}: n={len(sel)} acerto={(sel.r>0).mean()*100:.0f}% média={sel.r.mean():+.3f}R  "
              f"1º ano n={len(a)} {a.r.mean():+.3f}R  2º ano n={len(b)} {b.r.mean():+.3f}R")
    print("split:", split)


if __name__ == "__main__":
    main()
