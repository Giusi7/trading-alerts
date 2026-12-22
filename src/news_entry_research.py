"""PESQUISA: notícia forte como ENTRADA (não é usado pelo scanner).

Ideia testada: numa notícia de impacto ALTO de uma moeda do par, esperar o candle de 1h da
notícia fechar e entrar
  - MOMENTO: na direção desse candle (stop no outro extremo do candle, alvo 2R), ou
  - CONTRA:  contra a direção desse candle (stop no extremo do candle, alvo 2R).
Saída: stop, alvo, ou fechamento depois de 24h. Se stop e alvo no mesmo candle, conta stop.
Custos: spread normal x2 (spread alarga na notícia) + comissão 0,01% por lado.

Regra para PASSAR (escrita antes de ver o resultado):
  treino 2016-2020 média >= +0,10R com >= 100 trades  E  teste 2021+ média >= +0,10R com >= 100.

Notícias: calendário histórico do Forex Factory (cópias públicas), juntando as fontes disponíveis.
Preços: Dukascopy 1h (artefatos da pesquisa longa), pasta dl/dukas-PAR/AAAA-MM.csv.
"""

from __future__ import annotations

import glob
import io
import os
import sys
import time

import numpy as np
import pandas as pd
import requests
from urllib.parse import quote

PAIRS = {  # spread normal em pips
    "EURUSD": 1.0, "GBPUSD": 1.4, "USDJPY": 1.2, "USDCHF": 1.5,
    "AUDUSD": 1.3, "USDCAD": 1.6, "EURCHF": 2.0,
}
NEWS_SPREAD_MULT = 2.0
COMMISSION_PCT = 0.01
TP_R = 2.0
MAX_BARS = 24
SPLIT = pd.Timestamp("2021-01-01", tz="UTC")
UA = {"User-Agent": "Mozilla/5.0 (research script)"}

HF = ["Tropstan/Forex_Factory_Calendar", "oprizzle/Forex_Factory_Calendar"]
GH = "EPSOFT/dataset-forexfactory"


# ---------------------------------------------------------------- notícias
def _read_any(name: str, content: bytes) -> pd.DataFrame | None:
    try:
        if name.endswith(".parquet"):
            return pd.read_parquet(io.BytesIO(content))
        if name.endswith(".csv"):
            return pd.read_csv(io.BytesIO(content), low_memory=False)
        if name.endswith(".json") or name.endswith(".jsonl"):
            return pd.read_json(io.BytesIO(content), lines=name.endswith(".jsonl"))
    except Exception as e:  # noqa: BLE001
        print(f"  não li {name}: {e}")
    return None


def _hf(repo: str) -> list[pd.DataFrame]:
    out = []
    try:
        info = requests.get(f"https://huggingface.co/api/datasets/{repo}", headers=UA, timeout=60).json()
        files = [s["rfilename"] for s in info.get("siblings", [])]
        if not files:  # a listagem às vezes vem vazia (limite do site): usa o nome conhecido
            print(f"  listagem vazia ({str(info)[:150]}), tentando forex_factory_cache.csv")
            files = ["forex_factory_cache.csv"]
        print(f"HF {repo}: {files}")
        for f in files:
            if f.endswith((".csv", ".parquet", ".json", ".jsonl")):
                for k in range(5):
                    r = requests.get(f"https://huggingface.co/datasets/{repo}/resolve/main/{f}", headers=UA, timeout=300)
                    if r.status_code == 200:
                        break
                    print(f"  HTTP {r.status_code}, nova tentativa"); time.sleep(30 * (k + 1))
                r.raise_for_status()
                df = _read_any(f, r.content)
                if df is not None:
                    df.attrs["src"] = f"hf:{repo}/{f}"
                    out.append(df)
    except Exception as e:  # noqa: BLE001
        print(f"HF {repo} falhou: {e}")
    return out


def _gh(repo: str) -> list[pd.DataFrame]:
    out = []
    try:
        tok = os.environ.get("GH_TOKEN", "")
        h = {"Authorization": f"Bearer {tok}"} if tok else {}
        tree = requests.get(f"https://api.github.com/repos/{repo}/git/trees/HEAD?recursive=1",
                            headers=h, timeout=60).json()
        files = [t["path"] for t in tree.get("tree", []) if t["path"].endswith((".csv", ".parquet", ".json"))]
        print(f"GH {repo}: {files[:20]}")
        for f in files:
            r = requests.get(f"https://raw.githubusercontent.com/{repo}/HEAD/{quote(f)}", headers=UA, timeout=300)
            if r.status_code != 200:
                continue
            df = _read_any(f, r.content)
            if df is not None:
                df.attrs["src"] = f"gh:{repo}/{f}"
                out.append(df)
    except Exception as e:  # noqa: BLE001
        print(f"GH {repo} falhou: {e}")
    return out


def _pick(cols, *keys, avoid=()):
    for k in keys:
        for c in cols:
            lc = c.lower()
            if k in lc and not any(a in lc for a in avoid):
                return c
    return None


def _normalize(df: pd.DataFrame) -> pd.DataFrame | None:
    src = df.attrs.get("src", "?")
    cols = list(df.columns)
    print(f"{src}: {len(df)} linhas, colunas {cols}")
    print(df.head(3).to_string()[:800])
    cur = _pick(cols, "currency", "curr", "country", "symbol")
    imp = _pick(cols, "impact", "importance", "volatility")
    ev = _pick(cols, "event", "title", "name", "news", avoid=("date", "time"))
    dt = _pick(cols, "datetime", "date_time", "timestamp")
    d = _pick(cols, "date") if dt is None else None
    t = _pick(cols, "time", avoid=("date",)) if dt is None else None
    if not (cur and imp and ev and (dt or d)):
        print(f"  {src}: não reconheci as colunas (cur={cur} imp={imp} ev={ev} dt={dt} d={d} t={t})")
        return None
    if dt:
        rawtxt = df[dt].astype(str)
        print("  exemplos crus:", rawtxt[df[ev].astype(str).str.contains("Non-Farm Employment", case=False)].head(4).tolist())
        aware = pd.to_datetime(df[dt], errors="coerce", utc=True)
        naive = pd.to_datetime(rawtxt.str.replace(r"([+-]\d\d:?\d\d|Z)$", "", regex=True), errors="coerce")
        when = naive
        df = df.assign(_aware=aware)
    else:
        raw = df[d].astype(str) + (" " + df[t].astype(str) if t else "")
        when = pd.to_datetime(raw, errors="coerce")
    out = pd.DataFrame({
        "when": when,
        "ccy": df[cur].astype(str).str.upper().str.strip().str[:3],
        "impact": df[imp].astype(str).str.lower(),
        "event": df[ev].astype(str).str.strip(),
    }).dropna(subset=["when"])
    if "_aware" in df.columns:
        out["aware"] = df.loc[out.index, "_aware"]
    out = out[out["impact"].str.contains("high|red|3")]
    out.attrs["src"] = src
    print(f"  {src}: {len(out)} notícias de impacto alto, "
          f"{out['when'].min()} → {out['when'].max()}")
    return out


def _share(ev: pd.DataFrame, pat: str, ccy: str, tz: str, hhmm: set[str], exclude: str = "^$") -> str:
    d = ev[ev["event"].str.contains(pat, case=False) & ~ev["event"].str.contains(exclude, case=False)
           & (ev["ccy"] == ccy) & (ev["when"] >= pd.Timestamp("2016-01-01", tz="UTC"))]
    if d.empty:
        return "sem casos"
    loc = d["when"].dt.tz_convert(tz).dt.strftime("%H:%M")
    return f"{loc.isin(hhmm).mean():.0%} de {len(d)}"


def _fix_tz(ev: pd.DataFrame) -> pd.DataFrame:
    """O arquivo do Forex Factory tem horários deslocados (rótulo +03:30 errado).
    Calibração pelo Payroll (8:30 Nova York): a partir de 2013 o horário escrito está 7h adiantado,
    e 8h nas semanas em que os EUA já estão no horário de verão e a Europa ainda não.
    Depois confiro com outras notícias de horário conhecido; se não bater, a fonte é descartada."""
    a = ev["aware"]
    approx = a - pd.Timedelta(hours=7)
    us = approx.dt.tz_convert("America/New_York").map(lambda x: x.dst() != pd.Timedelta(0))
    uk = approx.dt.tz_convert("Europe/London").map(lambda x: x.dst() != pd.Timedelta(0))
    shift = pd.to_timedelta(np.where(us & ~uk, 8, 7), unit="h")
    ev = ev.copy()
    ev["when"] = (a - shift).dt.tz_convert("UTC")
    ev = ev[ev["when"] >= pd.Timestamp("2015-06-01", tz="UTC")]
    checks = {
        "Payroll EUA 8:30 NY": _share(ev, "Non-Farm Employment Change", "USD", "America/New_York", {"08:30"}, "ADP"),
        "CPI EUA 8:30 NY": _share(ev, "^CPI m/m$", "USD", "America/New_York", {"08:30"}),
        "Juros BCE 13:45/14:15 Frankfurt": _share(ev, "Main Refinancing Rate|Deposit Facility Rate|Monetary Policy Statement",
                                                  "EUR", "Europe/Berlin", {"13:45", "14:15", "14:30"}),
        "Juros RBA 14:30 Sydney": _share(ev, "Cash Rate", "AUD", "Australia/Sydney", {"14:30"}),
        "Emprego Canadá 8:30 NY": _share(ev, "Employment Change", "CAD", "America/New_York", {"08:30"}),
    }
    for k, v in checks.items():
        print(f"  conferência horário — {k}: {v}")
    nfp = checks["Payroll EUA 8:30 NY"]
    if nfp == "sem casos" or int(nfp.split("%")[0]) < 80:
        print("  AVISO: horários não conferem — fonte descartada")
        return ev.iloc[0:0]
    return ev


def load_news() -> pd.DataFrame:
    frames = []
    for repo in HF:  # a segunda é cópia idêntica: só se a primeira falhar
        frames += _hf(repo)
        if frames:
            break
    # EPSOFT (GitHub) cobre só 2007-2023 e já está dentro do arquivo do Forex Factory acima
    good = []
    for df in frames:
        n = _normalize(df)
        if n is not None and len(n):
            good.append(_fix_tz(n))
    if not good:
        sys.exit("Nenhuma fonte de notícias utilizável.")
    ev = pd.concat(good, ignore_index=True)
    ev["hour"] = ev["when"].dt.floor("h")
    ev = ev.drop_duplicates(subset=["hour", "ccy", "event"])
    print(f"\nNotícias fortes juntas (sem duplicadas): {len(ev)}, {ev['when'].min()} → {ev['when'].max()}")
    print(ev["ccy"].value_counts().head(10).to_string())
    return ev


# ---------------------------------------------------------------- preços
def load_prices(pair: str) -> pd.DataFrame | None:
    files = sorted(glob.glob(f"dl/dukas-{pair}/*.csv"))
    if not files:
        print(f"{pair}: sem preços")
        return None
    df = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
    df.index = pd.to_datetime(df["t"], unit="s", utc=True)
    df = df.drop(columns="t")
    return df[~df.index.duplicated()].sort_index()


# ---------------------------------------------------------------- simulação
def simulate(pair: str, px: pd.DataFrame, ev: pd.DataFrame) -> list[dict]:
    pip = 0.01 if pair.endswith("JPY") else 0.0001
    spread = PAIRS[pair] * NEWS_SPREAD_MULT * pip
    ccys = {pair[:3], pair[3:]}
    mine = ev[ev["ccy"].isin(ccys)]
    hours = mine.groupby("hour")["event"].apply(lambda s: " + ".join(sorted(set(s))[:3]))
    idx = px.index
    o, h, l, c = (px[k].to_numpy() for k in ("open", "high", "low", "close"))
    pos = pd.Series(np.arange(len(idx)), index=idx)
    out = []
    for hr, name in hours.items():
        if hr not in pos.index:
            continue
        i = int(pos[hr])
        if i + 1 >= len(idx):
            continue
        move = c[i] - o[i]
        if abs(move) < spread:
            continue
        up = move > 0
        entry = c[i]
        for variant in ("MOMENTO", "CONTRA"):
            buy = up if variant == "MOMENTO" else not up
            sl = l[i] if buy else h[i]
            risk = (entry - sl) if buy else (sl - entry)
            if risk < 2 * spread:
                continue
            tp = entry + TP_R * risk if buy else entry - TP_R * risk
            r = None
            last = min(i + MAX_BARS, len(idx) - 1)
            for j in range(i + 1, last + 1):
                if (l[j] <= sl) if buy else (h[j] >= sl):
                    r = -1.0
                    break
                if (h[j] >= tp) if buy else (l[j] <= tp):
                    r = TP_R
                    break
            if r is None:
                r = ((c[last] - entry) if buy else (entry - c[last])) / risk
            cost = spread + entry * COMMISSION_PCT / 100 * 2
            out.append({"pair": pair, "time": hr, "variant": variant, "event": name,
                        "r": r - cost / risk})
    return out


def streak(rs) -> int:
    best = cur = 0
    for r in rs:
        cur = cur + 1 if r < 0 else 0
        best = max(best, cur)
    return best


def row(df: pd.DataFrame) -> str:
    if df.empty:
        return "0 | — | — | —"
    return (f"{len(df)} | {(df['r'] > 0).mean():.0%} | {df['r'].mean():+.2f}R | "
            f"{df['r'].sum():+.0f}R")


def main() -> None:
    ev = load_news()
    trades = []
    for pair in PAIRS:
        px = load_prices(pair)
        if px is not None:
            print(f"{pair}: {len(px)} candles {px.index.min()} → {px.index.max()}")
            trades += simulate(pair, px, ev)
    t = pd.DataFrame(trades)
    if t.empty:
        sys.exit("Sem trades.")
    t = t.sort_values("time")
    end = ev["when"].max()
    print(f"\n# Notícia forte como ENTRADA — resultado\n")
    print(f"Período: {t['time'].min():%Y-%m} → {t['time'].max():%Y-%m} (calendário vai até {end:%Y-%m-%d}). "
          "Custos: spread x2 + comissão. Regra: treino e teste ≥ +0,10R com ≥ 100 trades cada.\n")
    print("Variante | Parte | Trades | Ganhos | Média | Total | Pior sequência de stops")
    passed = []
    for v in ("MOMENTO", "CONTRA"):
        d = t[t["variant"] == v]
        tr, te = d[d["time"] < SPLIT], d[d["time"] >= SPLIT]
        for name, part in (("treino 2016-20", tr), ("teste 2021+", te), ("tudo", d)):
            print(f"{v} | {name} | {row(part)} | {streak(part['r'].tolist())}")
        ok = (len(tr) >= 100 and len(te) >= 100 and tr["r"].mean() >= 0.10 and te["r"].mean() >= 0.10)
        if ok:
            passed.append(v)
    print("\nPor par (teste 2021+):")
    for v in ("MOMENTO", "CONTRA"):
        for p in PAIRS:
            d = t[(t["variant"] == v) & (t["pair"] == p) & (t["time"] >= SPLIT)]
            print(f"  {v} {p}: {row(d)}")
    print("\nPor tipo de notícia (só informação, tudo):")
    keys = {"Payroll": "Non-Farm", "Inflação (CPI)": "CPI", "Juros": "Rate|Interest|Funds|Monetary Policy",
            "Fed (FOMC)": "FOMC|Fed Chair|Powell"}
    for v in ("MOMENTO", "CONTRA"):
        for k, pat in keys.items():
            d = t[(t["variant"] == v) & t["event"].str.contains(pat, case=False)]
            print(f"  {v} {k}: {row(d)}")
    print(f"\n**Passaram:** {', '.join(passed) if passed else 'nenhuma'}")


if __name__ == "__main__":
    main()
