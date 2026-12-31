"""Configuração central: ativos, risco, horários e parâmetros da estratégia.

Tudo que você talvez queira ajustar no futuro está aqui.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# ---------------------------------------------------------------- conta demo
BALANCE_CHF = 2205.88  # saldo da conta demo, em francos suíços (28/12/2026, informado pelo usuário)
FALLBACK_CHF_USD = 1.18  # só usado se ainda não houver cotação USD/CHF salva

# Risco SUGERIDO por trade conforme a confiança (% do saldo). 17/12/2026, pedido do usuário: 5% nos ALTA e
# MUITO ALTA (100 CHF na conta de 2000). 10 stops seguidos = -40% da conta. O usuário decide o tamanho real.
RISK_PCT = {
    "BAIXA": 0.25,  # não é mais enviado (sem vantagem comprovada)
    "MÉDIA": 0.5,  # não é mais enviado (SEND_MEDIA=False)
    "ALTA": 5.0,  # Varrida em forex/ações Europa (+0.34R / +0.23R no backtest)
    "MUITO ALTA": 5.0,  # Varrida forex com PD+SESS (+0.76R no backtest)
}



def risk_pct(asset, confidence: str) -> float:
    """Risco sugerido (% do saldo): cripto ALTA usa CRYPTO_RISK_PCT, forex ALTA/MUITO ALTA usa FOREX_RISK_PCT."""
    pct = RISK_PCT[confidence]
    if getattr(asset, "market", None) == "crypto" and confidence in ("ALTA", "MUITO ALTA"):
        return min(pct, CRYPTO_RISK_PCT)
    if getattr(asset, "market", None) == "forex" and confidence in ("ALTA", "MUITO ALTA"):
        return FOREX_RISK_PCT
    return pct


# 21/12/2026, pedido do usuário: comissão da conta demo do TradingView (0,01% do valor negociado, por lado).
# Só serve para mostrar no e-mail quanto a ordem custa (entrada + saída).
COMMISSION_PCT = 0.01
# 21/12/2026, pedido do usuário: e-mail de alarme quando os sinais fecharem N stops seguidos (só avisa).
LOSS_STREAK_ALERT = 4

# ---------------------------------------------------------------- gestão dos sinais
# 16/12/2026, pedido do usuário: "manda todas as ALTA e MUITO ALTA" — sem cota do mês e sem limite de
# trades abertos para ALTA/MUITO ALTA (continua: 1 trade por ativo e a pausa do mês em -5R). False = regras antigas.
ALL_ALTA = True
# 17/12/2026, pedido do usuário: sinais de cripto PAUSADOS enquanto a cripto ALTA é investigada
# (ao vivo: 1 ganho e 3 perdas). Trades já abertos continuam acompanhados. False = volta a enviar.
CRYPTO_PAUSED = False
# 17/12/2026, pedido do usuário (após a pesquisa moeda por moeda): cripto religada SÓ nas 25 principais
# (as que não são weekend_only). No teste treino/prova: 2º ano +0.50R nas 25 vs +0.31R nas outras 39.
# O filtro de "saltos/armadilhas" não passou. False = volta a enviar as 64.
CRYPTO_ONLY_MAIN = True
# 17/12/2026, pedido do usuário: risco sugerido MENOR na cripto (meses muito violentos). Forex/ações: RISK_PCT.
FOREX_RISK_PCT = 10.0  # 17/12/2026: usuário pediu 200 CHF (10%) no forex ALTA/MUITO ALTA
CRYPTO_RISK_PCT = 5.0  # 17/12/2026: usuário pediu 100 CHF (5%), igual ao forex
# 17/12/2026, pedido do usuário: foco só no forex — ações Europa sem sinais novos. False = volta a enviar.
EU_STOCKS_PAUSED = False
MONTHLY_LIMIT = 12  # máximo de sinais por mês (qualidade > quantidade)
SEND_MEDIA = False  # dez/2026, pedido do usuário: só ALTA e MUITO ALTA por e-mail (True religa os MÉDIA)
MEDIA_UNTIL = 8  # sinais MÉDIA só até o 8º do mês: sobram 4 vagas para os ALTA
BEYOND_LIMIT_MIN_RR = 2.5  # depois dos 12: só ALTA com R:R mínimo de 1:2.5
MONTH_STOP_R = -5.0  # perdeu 5R no mês (fechados, ≈ -10%)? pausa os alertas até o mês seguinte
MAX_OPEN_TRADES = 4  # trades abertos ao mesmo tempo (soma dos riscos fica limitada)
MAX_OPEN_CRYPTO = 3  # cripto se move em bloco
# Estilo Alex G (pesquisa alexg_research, dez/2026). Liga/desliga em 1 linha:
ALEX_G_ZONA_DIARIO = True  # etiqueta "📍 Zona do diário (Alex G)" no e-mail (só informativa)
ALEX_G_SEMANAL = False  # (reservado) bloquear sinal com o semanal contra — desligado por enquanto
EXTRA_CRYPTO_EVERY_DAY = True
# Ativos em pausa até a data (Suíça): sem sinais novos; trade aberto deles é cancelado no rastreador.
PAUSED_UNTIL = {
    "Novartis": "2027-05-10",  # pedido do usuário (dez/2026): no TradingView dele a NOVN vem com atraso
    "Nestlé": "2027-05-10",  # idem (SIX com atraso no plano grátis) — pedido do usuário 13/12/2026
    "UBS": "2027-05-10",  # idem
}  # as 39 criptos "de fim de semana" também de seg a sex (dez/2026)

MIN_RR = 2.0  # risco/retorno mínimo no TP1

# ---------------------------------------------------------------- horários
TZ_LOCAL = "Europe/Zurich"
NIGHT_BLOCK = ("00:30", "06:00")  # nada roda nesse intervalo (horário da Suíça)
LONDON_OPEN_LOCAL = "09:00"  # checagem extra (1h, só excepcional)
NY_OPEN_LOCAL = "15:30"  # checagem extra (1h, só excepcional)


# ---------------------------------------------------------------- ativos
@dataclass(frozen=True)
class Asset:
    name: str  # nome no alerta
    yahoo: str  # ticker no Yahoo Finance
    market: str  # forex | crypto | us_stock | eu_stock
    tz: str  # fuso da sessão (para alinhar os candles de 4h como o TradingView)
    anchor: str  # início do 1º candle de 4h do dia, no fuso acima
    session_close: str | None = None  # só ações: fechamento do pregão
    currency: str = "USD"  # moeda em que o preço é cotado
    news_ccy: tuple[str, ...] = field(default_factory=tuple)  # moedas cujas notícias afetam
    kraken: str | None = None  # par na Kraken (reserva para cripto)
    tradingview: str = ""  # símbolo para você abrir no TradingView
    weekend_only: bool = False  # cripto extra: só analisada sábado e domingo


def _fx(pair: str, tv_prefix: str = "OANDA") -> Asset:
    base, quote = pair[:3], pair[3:]
    return Asset(
        name=f"{base}/{quote}",
        yahoo=f"{pair}=X",
        market="forex",
        tz="America/New_York",
        anchor="17:00",  # sessão forex começa 17:00 Nova York
        currency=quote,
        news_ccy=(base, quote),
        tradingview=f"{tv_prefix}:{pair}",
    )


def _crypto(sym: str, kraken: str | None = None, yahoo: str | None = None,
            weekend: bool = False) -> Asset:
    return Asset(
        name=f"{sym}/USD",
        yahoo=yahoo or f"{sym}-USD",
        market="crypto",
        tz="UTC",
        anchor="00:00",
        currency="USD",
        news_ccy=("USD",),
        kraken=kraken,
        tradingview=f"BINANCE:{sym}USDT",
        weekend_only=weekend,
    )


def _us(sym: str, name: str, exchange: str = "NYSE") -> Asset:
    return Asset(
        name=name,
        yahoo=sym,
        market="us_stock",
        tz="America/New_York",
        anchor="09:30",
        session_close="16:00",
        currency="USD",
        news_ccy=("USD",),
        tradingview=f"{exchange}:{sym.replace('-', '.')}",
    )


def _eu(sym: str, name: str, ccy: str, tv: str) -> Asset:
    return Asset(
        name=name,
        yahoo=sym,
        market="eu_stock",
        tz="Europe/Zurich" if ccy == "CHF" else "Europe/Berlin",
        anchor="09:00",
        session_close="17:30",
        currency=ccy,
        news_ccy=(ccy,),
        tradingview=tv,
    )


WATCHLIST: list[Asset] = [
    # Forex — pares mais líquidos
    _fx("EURUSD"),
    _fx("GBPUSD"),
    _fx("USDJPY"),
    _fx("USDCHF"),
    _fx("AUDUSD"),
    _fx("USDCAD"),
    _fx("EURCHF"),
    # Cripto — maiores por volume
    _crypto("BTC", "XBTUSD"),
    _crypto("ETH", "ETHUSD"),
    _crypto("SOL", "SOLUSD"),
    _crypto("XRP", "XRPUSD"),
    _crypto("DOGE", "XDGUSD"),
    _crypto("LINK", "LINKUSD"),
    _crypto("BNB"),
    _crypto("ADA", "ADAUSD"),
    _crypto("AVAX", "AVAXUSD"),
    _crypto("DOT", "DOTUSD"),
    _crypto("LTC", "XLTCZUSD"),
    _crypto("BCH", "BCHUSD"),
    _crypto("TRX", "TRXUSD"),
    _crypto("XLM", "XXLMZUSD"),
    _crypto("ATOM", "ATOMUSD"),
    _crypto("NEAR", "NEARUSD"),
    _crypto("AAVE", "AAVEUSD"),
    _crypto("ETC", "XETCZUSD"),
    _crypto("FIL", "FILUSD"),
    _crypto("HBAR", "HBARUSD"),
    _crypto("ICP", "ICPUSD"),
    _crypto("ALGO", "ALGOUSD"),
    _crypto("SHIB", "SHIBUSD"),
    _crypto("UNI", "UNIUSD", yahoo="UNI7083-USD"),
    _crypto("SUI", "SUIUSD", yahoo="SUI20947-USD"),
    # Cripto EXTRA — só no fim de semana (sábado e domingo), quando forex e
    # ações estão fechados. Total no fim de semana: 25 + 39 = 64 criptos.
    _crypto("XMR", weekend=True),
    _crypto("HYPE", yahoo="HYPE32196-USD", weekend=True),
    _crypto("TAO", yahoo="TAO22974-USD", weekend=True),
    _crypto("APT", yahoo="APT21794-USD", weekend=True),
    _crypto("ARB", yahoo="ARB11841-USD", weekend=True),
    _crypto("OP", weekend=True),
    _crypto("INJ", weekend=True),
    _crypto("RENDER", weekend=True),
    _crypto("FET", weekend=True),
    _crypto("LDO", weekend=True),
    _crypto("ONDO", weekend=True),
    _crypto("ENA", weekend=True),
    _crypto("POL", yahoo="POL28321-USD", weekend=True),
    _crypto("SEI", weekend=True),
    _crypto("WIF", weekend=True),
    _crypto("BONK", weekend=True),
    _crypto("FLOKI", weekend=True),
    _crypto("IMX", yahoo="IMX10603-USD", weekend=True),
    _crypto("GRT", yahoo="GRT6719-USD", weekend=True),
    _crypto("STX", yahoo="STX4847-USD", weekend=True),
    _crypto("KAS", weekend=True),
    _crypto("AR", weekend=True),
    _crypto("ZEC", weekend=True),
    _crypto("DASH", weekend=True),
    _crypto("QNT", weekend=True),
    _crypto("XTZ", weekend=True),
    _crypto("VET", weekend=True),
    _crypto("THETA", weekend=True),
    _crypto("EGLD", weekend=True),
    _crypto("SAND", weekend=True),
    _crypto("MANA", weekend=True),
    _crypto("AXS", weekend=True),
    _crypto("CRV", weekend=True),
    _crypto("SNX", weekend=True),
    _crypto("RUNE", weekend=True),
    _crypto("NEO", weekend=True),
    _crypto("IOTA", weekend=True),
    _crypto("XDC", weekend=True),
    _crypto("HNT", weekend=True),
    # Ações EUA — só NYSE. Nasdaq e futuros ficam de fora: no TradingView grátis
    # a Nasdaq vem com ~10 min de atraso para o usuário.
    _us("JPM", "JPMorgan"),
    _us("V", "Visa"),
    _us("WMT", "Walmart"),
    _us("XOM", "ExxonMobil"),
    _us("JNJ", "Johnson & Johnson"),
    _us("KO", "Coca-Cola"),
    _us("DIS", "Disney"),
    _us("BRK-B", "Berkshire Hathaway"),
    _us("MA", "Mastercard"),
    _us("BAC", "Bank of America"),
    _us("GS", "Goldman Sachs"),
    _us("PG", "Procter & Gamble"),
    _us("HD", "Home Depot"),
    _us("MCD", "McDonald's"),
    _us("NKE", "Nike"),
    _us("CVX", "Chevron"),
    _us("UNH", "UnitedHealth"),
    _us("LLY", "Eli Lilly"),
    _us("ABBV", "AbbVie"),
    _us("MRK", "Merck"),
    _us("ORCL", "Oracle"),
    _us("CRM", "Salesforce"),
    _us("IBM", "IBM"),
    _us("GE", "GE Aerospace"),
    _us("CAT", "Caterpillar"),
    # Ações Europa — maiores e mais negociadas
    _eu("ASML.AS", "ASML", "EUR", "EURONEXT:ASML"),
    _eu("SAP.DE", "SAP", "EUR", "XETR:SAP"),
    _eu("SIE.DE", "Siemens", "EUR", "XETR:SIE"),
    _eu("MC.PA", "LVMH", "EUR", "EURONEXT:MC"),
    _eu("BNP.PA", "BNP Paribas", "EUR", "EURONEXT:BNP"),  # dez/2026: substitui Nestlé/UBS (eu_stocks_research)
    _eu("TTE.PA", "TotalEnergies", "EUR", "EURONEXT:TTE"),  # dez/2026: substitui Nestlé/UBS (eu_stocks_research)
    _eu("NESN.SW", "Nestlé", "CHF", "SIX:NESN"),
    _eu("NOVN.SW", "Novartis", "CHF", "SIX:NOVN"),
    _eu("UBSG.SW", "UBS", "CHF", "SIX:UBSG"),
]

# ---------------------------------------------------------------- estratégia
@dataclass(frozen=True)
class StrategyParams:
    atr_len: int = 14
    pivot_k: int = 3  # topo/fundo = maior/menor de 3 candles de cada lado
    target_pivot_k: int = 5  # topos/fundos mais fortes para alvos
    zone_lookback: int = 150  # ~25 dias de candles 4h para zonas
    target_lookback: int = 400  # procura alvos mais longe
    cluster_tol_atr: float = 0.5  # pivôs a menos de 0,5 ATR = mesma zona
    min_zone_half_atr: float = 0.1
    strong_body_atr: float = 0.6  # corpo do rompimento ≥ 0,6 ATR
    strong_close_frac: float = 0.7  # fecha no terço extremo do candle
    max_extension_atr: float = 1.5  # rompimento muito esticado = descarta
    sweep_lookback: int = 12  # varrida de liquidez nos últimos 12 candles (2 dias)
    stop_buffer_atr: float = 0.2  # margem contra pavio
    min_stop_atr: float = 0.5
    max_stop_atr: float = 3.0
    pending_bars: int = 6  # setup MÉDIO espera reteste por até 6 candles (24h)
    retest_tol_atr: float = 0.1
    daily_fast: int = 20
    daily_slow: int = 50


PARAMS = StrategyParams()


# etiqueta do mercado ao lado do nome nos e-mails (pedido do usuário, 31/12/2026)
MARKET_TAG = {"forex": "💱 Forex", "crypto": "🪙 Cripto", "eu_stock": "🏢 Ação Europa", "us_stock": "🏢 Ação EUA"}


def label(asset_name: str, market: str) -> str:
    tag = MARKET_TAG.get(market)
    return f"{asset_name} ({tag})" if tag else asset_name
