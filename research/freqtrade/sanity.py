"""Sanidade: reproduz o Donchian do projeto e compara com o Freqtrade.
Uso: python research/freqtrade/sanity.py <data/kraken> <outdir> <sanity.json>"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analysis as an  # noqa: E402
import common  # noqa: E402


def stats(r, t, split):
    r = np.asarray(r, float)
    y1 = np.asarray(t < split)
    f = lambda x: float(x.mean()) if len(x) else None  # noqa: E731
    return {"n": int(len(r)), "win": float((r > 0).mean() * 100) if len(r) else None, "avg": f(r),
            "n1": int(y1.sum()), "avg1": f(r[y1]), "n2": int((~y1).sum()), "avg2": f(r[~y1])}


def main() -> None:
    d, out, resf = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    assets = an.load_assets(d)
    split = common.split_time({a.base: a.df.set_index("date") for a in assets})
    res = {"split": str(split)}
    pj = pd.read_csv(out / "project_donchian_trades.csv", parse_dates=["time", "exit"])
    k62 = set(common.kraken_bases(d))
    for lab, sel in (("projeto_64moedas", pj), ("projeto_62moedas", pj[pj.asset.isin(k62)])):
        for side, s2 in (("todos", sel), ("compra", sel[sel.dir == "BUY"]), ("venda", sel[sel.dir == "SELL"])):
            res[f"{lab}|{side}"] = stats(s2.r, s2.time, split)
    # simulador numpy, regra do projeto (entrada no fechamento) e modo Freqtrade (abre seguinte)
    for label, ec, strict in (("np_regra_projeto", True, True), ("np_modo_freqtrade", False, False)):
        for sides, lab in (("both", "todos"), ("long", "compra"), ("short", "venda")):
            bks = [an.book(a, *a.signals("donchian", "daily"), sides, entry_close=ec, strict=strict) for a in assets]
            df = an.to_frame(assets, bks)
            r = an.r_cost(df, common.COST_BASE)
            res[f"{label}|{lab}"] = stats(r, df["time"], split)
            if label == "np_modo_freqtrade" and sides == "long":
                np_long = df
    # Freqtrade (compra)
    ft = pd.read_csv(out / "ft_donch_long.csv", parse_dates=["open_date", "sig_time"])
    r = (ft["r0"] - common.COST_BASE * ft["cost_frac"]).to_numpy()
    res["freqtrade|compra"] = stats(r, ft["sig_time"], split)
    m = ft.merge(np_long.rename(columns={"time": "sig_time"}), on=["asset", "sig_time"], suffixes=("_f", "_n"))
    res["freqtrade_vs_np"] = {"trades_ft": int(len(ft)), "trades_np": int(len(np_long)), "em_comum": int(len(m)),
                              "r_identico_pct": float(np.isclose(m["r0_f"], m["r0_n"], atol=2e-3).mean() * 100),
                              "r0_ft_medio_comuns": float(m["r0_f"].mean()), "r0_np_medio_comuns": float(m["r0_n"].mean())}
    # espelho no Freqtrade (venda) — só para mostrar o viés
    p = out / "ft_donch_short.csv"
    if p.exists():
        fs = pd.read_csv(p, parse_dates=["sig_time"])
        rs_ = (fs["r0"] - common.COST_BASE * fs["cost_frac"]).to_numpy()
        res["freqtrade_espelho|venda"] = stats(rs_, fs["sig_time"], split)
    resf.write_text(json.dumps(res, indent=1, ensure_ascii=False))
    for k, v in res.items():
        print(k, v)


if __name__ == "__main__":
    main()
