"""Teste rápido das regras de gestão (rode: python tests/test_portfolio.py)."""
import os
import sys
from types import SimpleNamespace as NS

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import portfolio as pf  # noqa: E402
pf.EU_STOCKS_PAUSED = False
pf.CRYPTO_PAUSED = False  # os testes antigos cobrem a cripto; a pausa é testada no fim
pf.ALL_ALTA = False  # os testes antigos cobrem cota e vagas; o modo ALL_ALTA é testado no fim
pf.SEND_MEDIA = True  # os testes antigos cobrem as regras dos MÉDIA; o desligado é testado no fim

M = "2026-11"
fx = lambda n: NS(name=n, market="forex", currency="USD")  # noqa: E731
idea = lambda d="BUY", rr=3.0, model="VARRIDA": NS(direction=d, rr1=rr, model=model, entry=1.1,  # noqa: E731
                                                   stop=1.09, tp1=1.13, confidence="ALTA")


def add(state, asset, d, model="VARRIDA", opened=M + "-05T10:00:00+00:00"):
    t = pf.record(state, asset, idea(d, model=model), pd.Timestamp("2026-11-05 10:00", tz="UTC"), None, 1.5,
                  pd.Timestamp(opened))
    return t


# aprovação por modelo/confiança
assert pf.tier("VARRIDA", "ALTA") == "A" and pf.tier("DONCHIAN", "MÉDIA") == "B"
assert pf.tier("FVG", "ALTA") is None and pf.tier("VARRIDA_AMPLA", "MÉDIA") is None
assert pf.tier("VARRIDA", "BAIXA") is None
# Donchian: só VENDA (a compra teve média negativa nos 2 anos); a Varrida não é afetada
assert pf.tier("DONCHIAN", "MÉDIA", "SELL") == "B" and pf.tier("DONCHIAN", "ALTA", "SELL") == "A"
assert pf.tier("DONCHIAN", "MÉDIA", "BUY") is None and pf.tier("DONCHIAN", "ALTA", "BUY") is None
assert pf.tier("VARRIDA", "ALTA", "BUY") == "A" and pf.tier("VARRIDA", "ALTA", "SELL") == "A"

# exposição: EUR/USD compra + AUD/USD compra = ambos vendidos em USD -> bloqueia
s = {}
add(s, fx("EUR/USD"), "BUY")
assert pf.conflict(s, fx("AUD/USD"), "BUY")  # mesma aposta contra o dólar
assert pf.conflict(s, fx("EUR/USD"), "SELL")  # mesmo ativo aberto
assert pf.conflict(s, fx("USD/CAD"), "BUY") is None  # USD comprado: oposto, ok
assert pf.conflict(s, fx("EUR/CHF"), "SELL") is None  # EUR vendido x EUR comprado: oposto

# limite de trades abertos
s = {}
for n, d in (("EUR/USD", "BUY"), ("USD/JPY", "BUY"), ("GBP/CHF", "SELL"), ("AUD/CAD", "BUY")):
    add(s, fx(n), d)
assert "abertos" in pf.conflict(s, fx("NZD/JPY"), "BUY")

# cota mensal
s = {}
for i in range(8):
    add(s, NS(name=f"X{i}/Y{i}", market="forex", currency="USD"), "BUY")
    s["_trades"][-1]["status"] = "closed"
    s["_trades"][-1]["r"] = 0.1
    s["_trades"][-1]["closed"] = M + "-06"
assert "MÉDIA" in pf.admit(s, fx("EUR/USD"), idea(model="DONCHIAN"), "B", M)  # 8 enviados: sem vaga MÉDIA
assert pf.admit(s, fx("EUR/USD"), idea(), "A", M) is None  # ALTA ainda cabe
for i in range(8, 12):
    add(s, NS(name=f"X{i}/Y{i}", market="forex", currency="USD"), "BUY")
    s["_trades"][-1]["status"] = "closed"; s["_trades"][-1]["r"] = 0.1; s["_trades"][-1]["closed"] = M + "-07"  # noqa: E702
assert "cota" in pf.admit(s, fx("EUR/USD"), idea(rr=2.0), "A", M)  # 12 enviados, R:R < 2.5
assert pf.admit(s, fx("EUR/USD"), idea(rr=3.0), "A", M) is None  # muito bom: passa do limite

# pausa depois de -5R
s = {}
for i in range(4):
    add(s, NS(name=f"X{i}/Y{i}", market="forex", currency="USD"), "BUY")
    s["_trades"][-1].update(status="closed", r=-1.6, closed=M + "-08")
assert "pausa" in pf.admit(s, fx("EUR/USD"), idea(), "A", M)

# acompanhamento: stop, TP1 e tempo (mesmas regras do backtest)
asset = NS(name="EUR/USD", market="forex", currency="USD")
ends = pd.date_range("2026-11-05 14:00", periods=5, freq="4h", tz="UTC")
df = pd.DataFrame({"end": ends, "high": [1.105, 1.10, 1.131, 1.10, 1.10],
                   "low": [1.095, 1.095, 1.095, 1.08, 1.095], "close": [1.1] * 5})
s = {}
add(s, asset, "BUY")  # entrada 1.10, stop 1.09, tp1 1.13; since = 2026-11-05 10:00
done = pf.resolve(s, asset, df, pd.Timestamp("2026-11-06", tz="UTC"))
assert done and done[0]["outcome"] == "TP1" and 2.9 < done[0]["r"] < 3.0, done  # 3R - custo
df2 = df.copy(); df2.loc[0, "low"] = 1.085  # noqa: E702  (bate o stop no 1º candle)
s = {}
add(s, asset, "BUY")
d2 = pf.resolve(s, asset, df2, pd.Timestamp("2026-11-06", tz="UTC"))
assert d2[0]["outcome"] == "STOP" and d2[0]["r"] < -1.0

# memória antiga: Donchian aberto migra, conta para exposição mas não para a cota
s = {"_donchian_open": {"FIL/USD": {"dir": "SELL", "stop": 0.61, "tp1": 0.50, "since": "2026-11-18T16:00:00+00:00"}}}
pf.migrate_legacy(s)
assert "_donchian_open" not in s and len(pf.open_trades(s)) == 1
assert pf.conflict(s, NS(name="FIL/USD", market="crypto", currency="USD"), "SELL")
assert len(pf.month_trades(s, M)) == 0
fil = NS(name="FIL/USD", market="crypto", currency="USD")
dfl = pd.DataFrame({"end": pd.date_range("2026-11-18 20:00", periods=2, freq="4h", tz="UTC"),
                    "high": [0.62, 0.55], "low": [0.55, 0.50], "close": [0.58, 0.52]})
dl = pf.resolve(s, fil, dfl, pd.Timestamp("2026-11-20", tz="UTC"))
assert dl and dl[0]["outcome"] == "STOP" and dl[0]["r"] is None  # 0.62 >= stop 0.61
print("portfolio: todos os testes passaram")

# forex é o foco nº 1: sinais de cripto não ocupam as vagas do mês do forex
cr = lambda n: NS(name=n, market="crypto", currency="USD")  # noqa: E731
s = {}
for i in range(pf.MONTHLY_LIMIT):
    t = add(s, cr(f"C{i}/USD"), "SELL", model="DONCHIAN")
    t["status"] = "closed"
    t["r"] = 0.5
assert pf.admit(s, fx("EUR/USD"), idea("BUY", rr=2.0), "A", M) is None  # forex ainda tem vaga
assert pf.admit(s, cr("BTC/USD"), idea("SELL", rr=2.0, model="DONCHIAN"), "A", M)  # cripto: cota cheia

# filtro ALTA do Donchian em cripto: só VENDA e preço não esticado
import numpy as np  # noqa: E402
import models  # noqa: E402
c = np.linspace(100, 90, 200)
eng = NS(c=c, atr=np.full(200, 1.0))
sell = NS(model="DONCHIAN", direction="SELL", reasons=[])
assert models.donchian_alta(eng, 199, sell) and sell.reasons
assert not models.donchian_alta(eng, 199, NS(model="DONCHIAN", direction="BUY", reasons=[]))
c2 = c.copy()
c2[-1] = 80  # despencou 10 ATR de uma vez: esticado demais
assert not models.donchian_alta(NS(c=c2, atr=np.full(200, 1.0)), 199, NS(model="DONCHIAN", direction="SELL", reasons=[]))
print("filtro ALTA cripto e vagas do forex: ok")

# prioridade ALTA: MÉDIA não ocupa vaga de ALTA; MÉDIA só sai sem nenhum ALTA aberto
med = lambda d="SELL": NS(direction=d, rr1=2.0, model="DONCHIAN", entry=1.1, stop=1.2,  # noqa: E731
                         tp1=0.9, confidence="MÉDIA")
s = {}
for n in ("XMR/USD", "INJ/USD", "SOL/USD"):
    pf.record(s, cr(n), med(), pd.Timestamp("2026-12-05 10:00", tz="UTC"), None, 0.5,
              pd.Timestamp("2026-12-05T10:00:00+00:00"))
D = "2026-12"
assert pf.admit(s, cr("ARB/USD"), idea("SELL", rr=2.0, model="DONCHIAN"), "A", D) is None  # ALTA passa
assert pf.admit(s, cr("INJ/USD"), idea("SELL", rr=2.0, model="DONCHIAN"), "A", D) is None  # mesmo ativo de um MÉDIA
assert "criptos" in pf.admit(s, cr("DOT/USD"), med(), "B", D)  # MÉDIA ainda respeita as 3 vagas
s2 = {}
pf.record(s2, cr("XDC/USD"), idea("SELL", rr=2.0, model="DONCHIAN"), pd.Timestamp("2026-12-05", tz="UTC"),
          None, 2.0, pd.Timestamp("2026-12-05T10:00:00+00:00"))
assert "prioridade ALTA" in pf.admit(s2, cr("DOT/USD"), med(), "B", D)  # há ALTA aberto: MÉDIA não sai
assert pf.is_alta({"risk_pct": 2.0}) and not pf.is_alta({"risk_pct": 0.5})  # trades antigos
print("prioridade ALTA: ok")

# MUITO ALTA: 1 vaga extra além dos limites normais
s = {}
for n in ("A/USD", "B/USD", "C/USD"):
    pf.record(s, cr(n), idea("SELL", rr=2.0, model="DONCHIAN"), pd.Timestamp("2026-12-05", tz="UTC"),
              None, 2.0, pd.Timestamp("2026-12-05T10:00:00+00:00"))
assert pf.admit(s, cr("D/USD"), idea("SELL", rr=2.0, model="DONCHIAN"), "A", "2026-12")  # ALTA: cheio
ma = NS(direction="SELL", rr1=2.0, model="DONCHIAN", entry=1.1, stop=1.2, tp1=0.9, confidence="MUITO ALTA")
assert pf.tier("DONCHIAN", "MUITO ALTA") == "A"
assert pf.admit(s, cr("D/USD"), ma, "A", "2026-12") is None  # MUITO ALTA usa a vaga extra
pf.record(s, cr("D/USD"), ma, pd.Timestamp("2026-12-05", tz="UTC"), None, 2.0,
          pd.Timestamp("2026-12-05T10:00:00+00:00"))
assert pf.admit(s, cr("E/USD"), ma, "A", "2026-12")  # só 1 vaga extra
print("vaga extra MUITO ALTA: ok")

# aviso de notícias durante o trade (3 dias)
import news  # noqa: E402
T = lambda s: pd.Timestamp(s, tz="UTC")  # noqa: E731
gbp = NS(name="GBP/USD", news_ccy=("GBP", "USD"))
ev = [{"title": "FOMC Statement", "ccy": "USD", "impact": "High", "time": T("2026-12-09 19:00")},
      {"title": "BOJ", "ccy": "JPY", "impact": "High", "time": T("2026-12-08 03:00")}]
txt = news.news_line(ev, gbp, T("2026-12-07 10:05"))
assert "SAIR ANTES" in txt and "Decisão de juros" in txt and "qua às 20:00" in txt
assert news.news_line(ev, gbp, T("2026-12-09 21:00")) == ""  # nada a fazer = nada no e-mail
assert "daqui a pouco" in news.news_line(ev, gbp, T("2026-12-09 17:00"))
assert news.news_line(None, gbp, T("2026-12-09 17:00")) == ""
print("aviso de notícias durante o trade: ok")

# etiqueta Alex G (zona do diário): só informativa
import alexg  # noqa: E402
idx = pd.date_range("2026-06-01", periods=150, freq="D", tz="UTC")
base = 1.30 + 0.01 * np.sin(np.arange(150) / 6)
dly = pd.DataFrame({"open": base, "high": base + 0.002, "low": base - 0.002, "close": base}, index=idx)
top = float(dly["close"].iloc[100:140].max())
assert alexg.daily_zone(dly, idx[-1], top) is not None  # no topo de fechamento = zona
assert alexg.daily_zone(dly, idx[-1], 1.50) is None  # longe de tudo = fora
it = NS(entry=top, reasons=[], tags={})
alexg.annotate(it, dly, idx[-1])
assert it.tags["alexg_zona"] and "Alex G" in it.reasons[-1]
print("etiqueta Alex G: ok")

# pausa de ativo: trade aberto é cancelado, libera a vaga e não conta no mês
eu = NS(name="Novartis", market="eu_stock", currency="CHF")
s = {}
pf.record(s, eu, idea("BUY", rr=2.8), pd.Timestamp("2026-12-10 16:00", tz="UTC"), None, 2.0,
          pd.Timestamp("2026-12-10T19:05:00+00:00"))
assert len(pf.month_trades(s, "2026-12")) == 1
assert len(pf.cancel_open(s, "Novartis", pd.Timestamp("2026-12-10T20:00:00+00:00"))) == 1
assert pf.open_trades(s) == [] and pf.month_trades(s, "2026-12") == []
import scanner  # noqa: E402
from datetime import datetime as _dt  # noqa: E402
nov = NS(name="Novartis")
assert scanner.is_paused(nov, _dt(2026, 12, 11, 9)) and not scanner.is_paused(nov, _dt(2027, 5, 10, 9))
assert scanner.is_paused(NS(name="Nestlé"), _dt(2026, 12, 14, 9)) and scanner.is_paused(NS(name="UBS"), _dt(2026, 12, 14, 9))
assert not scanner.is_paused(NS(name="ASML"), _dt(2026, 12, 11, 9))
print("pausa de ativo: ok")

# SEND_MEDIA=False (pedido do usuário, 14/12/2026): nenhum MÉDIA é enviado, ALTA continua
pf.SEND_MEDIA = False
s0 = {}
assert "MÉDIA desligado" in pf.admit(s0, fx("EUR/USD"), idea(), "B", M)
assert pf.admit(s0, fx("EUR/USD"), idea(), "A", M) is None
pf.SEND_MEDIA = True
print("MÉDIA desligado: ok")

# ALL_ALTA=True (pedido do usuário, 16/12/2026): ALTA passa mesmo com cota e vagas cheias; mesmo ativo não
pf.ALL_ALTA = True
full = {"_trades": [{"asset": f"X{i}", "market": "crypto", "model": "DONCHIAN", "dir": "SELL", "conf": "ALTA",
                     "status": "open", "opened": "2026-12-0%dT10:00:00+00:00" % (i % 9 + 1)} for i in range(14)]}
assert pf.admit(full, cr("DOT/USD"), idea(), "A", "2026-12") is None
assert "neste ativo" in pf.admit(full, cr("X3"), idea(), "A", "2026-12")
assert "de 12" not in pf.status_line(full, "2026-12")
pf.ALL_ALTA = False
print("ALL_ALTA: ok")

# CRYPTO_PAUSED (17/12/2026): nenhum sinal de cripto; forex continua
pf.CRYPTO_PAUSED = True
assert "cripto em pausa" in pf.admit({}, cr("DOT/USD"), idea(), "A", "2026-12")
assert pf.admit({}, fx("EUR/USD"), idea(), "A", "2026-12") is None
pf.CRYPTO_PAUSED = False
print("cripto em pausa: ok")

# CRYPTO_ONLY_MAIN (17/12/2026): só as 25 principais; risco sugerido de cripto ALTA = 5%
assert "fora das 25" in pf.admit({}, NS(name="XDC/USD", market="crypto", currency="USD", weekend_only=True), idea(), "A", "2026-12")
assert pf.admit({}, NS(name="SOL/USD", market="crypto", currency="USD", weekend_only=False), idea(), "A", "2026-12") is None
import config as _cfg
assert _cfg.risk_pct(NS(market="crypto"), "ALTA") == 5.0 and _cfg.risk_pct(NS(market="forex"), "ALTA") == 10.0 and _cfg.risk_pct(NS(market="eu_stock"), "ALTA") == 5.0
assert len([a for a in _cfg.WATCHLIST if a.market == "crypto" and not a.weekend_only]) == 25
print("cripto 25 principais e risco 5%: ok")

# EU_STOCKS_PAUSED (17/12/2026): ações Europa sem sinais; forex continua
pf.EU_STOCKS_PAUSED = True
assert "ações Europa em pausa" in pf.admit({}, NS(name="SAP", market="eu_stock", currency="EUR"), idea(), "A", "2026-12")
assert pf.admit({}, fx("EUR/USD"), idea(), "A", "2026-12") is None
pf.EU_STOCKS_PAUSED = False
print("ações Europa em pausa: ok")

# loss_streak (21/12/2026): conta só as perdas seguidas mais recentes
def _c(r, when):
    return {"status": "closed", "r": r, "outcome": "STOP" if r < 0 else "TP1", "closed": when}
stt = {"_trades": [_c(-1, "2026-12-01"), _c(2, "2026-12-02"), _c(-1, "2026-12-03"), _c(-1.03, "2026-12-04"),
                   {"status": "open", "r": None}, {"status": "closed", "r": None, "outcome": "CANCELADO", "closed": "2026-12-05"}]}
assert pf.loss_streak(stt) == 2
stt["_trades"].append(_c(0.5, "2026-12-06"))
assert pf.loss_streak(stt) == 0
print("sequência de stops: ok")
