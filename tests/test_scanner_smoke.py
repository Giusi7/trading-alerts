"""Teste de fumaça: roda o scanner INTEIRO com dados simulados (sem internet nem e-mail real).

Cobre o caminho que já quebrou em produção: fechar trades acompanhados (inclusive um da
memória antiga, sem R), mandar o aviso de fechamento, admitir um sinal novo, registrar,
formatar o e-mail e salvar a memória.  Rode: python tests/test_scanner_smoke.py
"""

import json
import os
import sys
import tempfile
from datetime import timedelta, timezone

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import data  # noqa: E402
import mailer  # noqa: E402
import models  # noqa: E402
import news  # noqa: E402
import scanner  # noqa: E402
from config import WATCHLIST  # noqa: E402
from strategy import Engine  # noqa: E402

NOW = pd.Timestamp.now(tz="UTC").floor("h")
BASE = {"EUR/USD": 1.10, "GBP/USD": 1.30, "BTC/USD": 30000.0}


def series(base: float, spike: float | None = None) -> pd.DataFrame:
    """120 dias de candles de 1h, passeio aleatório curto ao redor de `base`.
    Se `spike` for dado, os últimos 2 dias vão até esse nível (para bater alvo ou stop)."""
    idx = pd.date_range(end=NOW - pd.Timedelta(hours=1), periods=120 * 24, freq="h", tz="UTC")
    rng = np.random.default_rng(abs(hash(round(base, 4))) % 2**32)
    close = base * (1 + np.cumsum(rng.normal(0, 0.0004, len(idx))))
    close = base + (close - base) * 0.2  # amplitude pequena: não bate stop/alvo por acaso
    if spike is not None:
        close[-48:] = np.linspace(close[-49], spike, 48)
    open_ = np.r_[close[0], close[:-1]]
    wick = base * 0.0004
    return pd.DataFrame({"open": open_, "high": np.maximum(open_, close) + wick,
                         "low": np.minimum(open_, close) - wick, "close": close}, index=idx)


SPIKE = {"EUR/USD": 1.125, "BTC/USD": 27000.0}  # EUR/USD sobe até o TP1; BTC cai até o TP1


def fake_hourly(asset, days=60):
    return series(BASE[asset.name], SPIKE.get(asset.name))


def fake_daily(asset, days=500):
    h = fake_hourly(asset)
    d = h.resample("1D").agg({"open": "first", "high": "max", "low": "min", "close": "last"})
    return d.dropna()


def fake_sweep(eng, t):
    """Sinal de venda no GBP/USD (preço ~1.30), só no candle mais recente."""
    if t != eng.n - 1 or not (1.2 < eng.c[t] < 1.4):
        return None
    c = float(eng.c[t])
    return models.Idea("VARRIDA", "SELL", "MERCADO", t, c, c + 0.0020, c - 0.0040, c - 0.0060,
                       ["Sinal simulado do teste"])


def check_sessao() -> None:
    """A etiqueta SESS: dos 6 candles 4h seguidos do forex (fecham 21,01,05,09,13,17 em NY),
    exatamente 3 fecham às 05/09/13h de Nova York."""
    asset = next(a for a in WATCHLIST if a.name == "EUR/USD")
    df = data.resample_4h(series(BASE["EUR/USD"]), asset, pd.Timestamp.now(tz="UTC").to_pydatetime())
    eng = Engine(df, fake_daily(asset), asset.tz)
    flags = []
    for t in range(eng.n - 12, eng.n - 6):
        _, sess = models.pd_sess_confluence(eng, t, True)
        hour = df["end"].iloc[t].tz_convert("America/New_York").hour
        assert sess == (hour in (5, 9, 13)), (t, hour, sess)
        flags.append(sess)
    assert sum(flags) == 3, flags


def fake_donchian(direction: str):
    """Rompimento de 20 dias simulado no BTC (preço ~30000), só no candle mais recente."""
    def fn(eng, t):
        if t != eng.n - 1 or not (20000 < eng.c[t] < 40000):
            return None
        c, sign = float(eng.c[t]), (-1 if direction == "SELL" else 1)
        return models.Idea("DONCHIAN", direction, "MERCADO", t, c, c - sign * 600, c + sign * 1200,
                           c + sign * 1800, ["Rompimento simulado do teste"])
    return fn


def check_donchian_lado(direction: str) -> list[str]:
    """Roda o scanner (estado limpo, sem sinal ALTA) com um Donchian simulado e devolve os assuntos."""
    sent: list[tuple[str, str]] = []
    path = os.path.join(tempfile.mkdtemp(), "state.json")
    json.dump({"_fx": {"USD": 1.0, "EUR": 1.10, "GBP": 1.30, "CHF": 1.19}}, open(path, "w"))
    scanner.sweep_idea = lambda eng, t: None
    scanner.donchian_idea = fake_donchian(direction)
    mailer.send_email = lambda subject, body: sent.append((subject, body))
    assert scanner.main(["--state", path, "--force"]) == 0
    return [s for s, _ in sent]


def main() -> None:
    check_sessao()
    sent: list[tuple[str, str]] = []
    state_path = os.path.join(tempfile.mkdtemp(), "state.json")
    long_ago = (NOW - pd.Timedelta(days=10)).isoformat()
    state = {
        "_fx": {"USD": 1.0, "EUR": 1.10, "GBP": 1.30, "CHF": 1.19},
        "_trades": [
            {"asset": "EUR/USD", "market": "forex", "model": "VARRIDA", "dir": "BUY", "entry": 1.10,
             "stop": 1.09, "tp1": 1.12, "rr1": 2.0, "risk_pct": 2.0, "since": long_ago,
             "opened": long_ago, "status": "open", "r": None, "closed": None, "outcome": None},
            # trade da memória antiga (sem entrada): já quebrou o scanner uma vez
            {"asset": "BTC/USD", "market": "crypto", "model": "DONCHIAN", "dir": "SELL", "entry": None,
             "stop": 33000.0, "tp1": 28000.0, "rr1": None, "risk_pct": 0.5, "since": long_ago,
             "opened": "", "status": "open", "r": None, "closed": None, "outcome": None},
        ],
    }
    json.dump(state, open(state_path, "w"))

    # --- troca tudo que depende de internet, relógio ou e-mail real
    scanner.WATCHLIST = [a for a in WATCHLIST if a.name in BASE]
    assert len(scanner.WATCHLIST) == 3, [a.name for a in WATCHLIST][:5]
    scanner.market_open_today = lambda asset, local: True  # roda mesmo no fim de semana
    scanner.STALE_AFTER = timedelta(days=365)  # o teste não pode depender da hora do dia
    scanner.sweep_idea = fake_sweep
    scanner.wide_sweep_idea = scanner.fvg_idea = scanner.donchian_idea = lambda eng, t: None
    data.hourly, data.daily = fake_hourly, fake_daily
    news.load = lambda: []
    mailer.send_email = lambda subject, body: sent.append((subject, body))

    # --- Donchian: a VENDA alerta (controle) e a COMPRA não (média negativa nos 2 anos)
    scanner.portfolio.CRYPTO_PAUSED = False  # o teste cobre o caminho da cripto
    scanner.portfolio.SEND_MEDIA = True  # o Donchian de cripto é MÉDIA: liga só para este controle
    venda = check_donchian_lado("SELL")
    assert any("VENDA BTC/USD" in s for s in venda), venda  # controle: o teste enxerga um e-mail
    compra = check_donchian_lado("BUY")
    assert not any("BTC/USD" in s for s in compra), compra  # a compra de Donchian não sai
    scanner.portfolio.SEND_MEDIA = False  # como no sistema (pedido do usuário): MÉDIA não sai
    assert not any("BTC/USD" in s for s in check_donchian_lado("SELL"))

    scanner.donchian_idea = lambda eng, t: None
    scanner.sweep_idea = fake_sweep
    mailer.send_email = lambda subject, body: sent.append((subject, body))  # o helper trocou
    sent.clear()
    rc = scanner.main(["--state", state_path, "--force"])
    assert rc == 0

    subjects = [s for s, _ in sent]
    joined = "\n".join(b for _, b in sent)
    assert any("EUR/USD" in s and "alvo" in s for s in subjects), subjects  # fechou no TP1
    assert any("BTC/USD" in s for s in subjects), subjects  # legado fechou sem quebrar
    assert any(s.startswith("🔴 VENDA GBP/USD (💱 Forex)") for s in subjects), subjects  # sinal novo, com o mercado
    assert any("EUR/USD (💱 Forex)" in s for s in subjects), subjects  # fechamento também mostra o mercado
    import re
    assert "Onde operar" in joined and re.search(r"Sinal \d+ do mês", joined), joined[:500]
    assert "CHF" in joined
    assert "Confluência PD+SESS" in joined, joined[-800:]  # etiqueta informativa (forex)
    assert "Como colocar no TradingView" in joined and "unidades" in joined and "Comissão estimada" in joined
    assert "mova o stop para a entrada" in joined  # forex: proteção na metade do caminho até o TP

    saved = json.load(open(state_path))
    by_asset = {t["asset"]: t for t in saved["_trades"]}
    assert by_asset["EUR/USD"]["status"] == "closed" and by_asset["EUR/USD"]["outcome"] == "TP1"
    assert by_asset["EUR/USD"]["r"] and by_asset["EUR/USD"]["r"] > 1.5
    assert by_asset["BTC/USD"]["status"] == "closed" and by_asset["BTC/USD"]["r"] is None
    assert by_asset["GBP/USD"]["status"] == "open" and by_asset["GBP/USD"]["risk_pct"] == __import__("config").FOREX_RISK_PCT
    assert isinstance(by_asset["GBP/USD"]["tags"].get("pd_sess"), bool)  # guardada p/ medir depois

    # segunda rodada: nada novo, não repete aviso nem sinal (o GBP/USD já está aberto)
    sent.clear()
    assert scanner.main(["--state", state_path, "--force"]) == 0
    assert not sent, [s for s, _ in sent]
    # pausa do mês: um trade fecha, a soma do mês chega a -5R -> 1 e-mail "PAUSA DO MÊS" e nenhum sinal novo
    month = f"{NOW.tz_convert('Europe/Zurich'):%Y-%m}"
    losses = [{"asset": f"L{i}", "market": "forex", "model": "VARRIDA", "dir": "BUY", "entry": 1.0,
               "stop": 0.99, "tp1": 1.02, "rr1": 2.0, "risk_pct": 2.0, "since": long_ago,
               "opened": f"{month}-01T10:00:00+00:00", "status": "closed", "r": -1.0,
               "closed": f"{month}-01T12:00:00+00:00", "outcome": "STOP"} for i in range(7)]
    st = {"_fx": state["_fx"], "_trades": [dict(state["_trades"][0])] + losses}
    pause_path = os.path.join(tempfile.mkdtemp(), "state.json")
    json.dump(st, open(pause_path, "w"))
    sent.clear()
    assert scanner.main(["--state", pause_path, "--force"]) == 0
    subjects = [s for s, _ in sent]
    assert sum("PAUSA DO MÊS" in s for s in subjects) == 1, subjects
    assert not any("VENDA GBP/USD" in s for s in subjects), subjects  # pausado: sem sinal novo
    sent.clear()
    assert scanner.main(["--state", pause_path, "--force"]) == 0
    assert not any("PAUSA" in s for s, _ in sent)  # avisa uma vez só
    assert not any("ALARME" in s for s in subjects)  # o último trade fechou no alvo: sem sequência

    # alarme de stops seguidos: 3 perdas fechadas + o EUR/USD virado para VENDA (bate o stop agora) = 4 seguidas
    t0 = dict(state["_trades"][0])
    t0["dir"], t0["stop"], t0["tp1"] = "SELL", t0["tp1"], t0["entry"] - 3 * (t0["tp1"] - t0["entry"])
    st = {"_fx": state["_fx"], "_trades": [t0] + losses[:3]}
    json.dump(st, open(pause_path, "w"))
    sent.clear()
    assert scanner.main(["--state", pause_path, "--force"]) == 0
    subjects = [s for s, _ in sent]
    assert sum("ALARME — 4 stops seguidos" in s for s in subjects) == 1, subjects
    assert not any("PAUSA" in s for s in subjects)  # -4R: ainda não é a pausa do mês
    sent.clear()
    assert scanner.main(["--state", pause_path, "--force"]) == 0
    assert not any("ALARME" in s for s, _ in sent)  # avisa uma vez por sequência
    print("scanner (fumaça): todos os testes passaram")


if __name__ == "__main__":
    main()
