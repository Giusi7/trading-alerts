# Backtest — estratégia 4h (Price Action / SMC)

Gerado em 2026-11-10 08:24 (Suíça). Período: ~2 anos de candles de 4h.

> ⚠️ Resultado passado **não garante** resultado futuro. Simulação conservadora: saída inteira no TP1, empate stop/TP no mesmo candle = perda.

## Resumo

| Grupo | Trades | Acerto | Média | Total | Profit factor | Pior sequência de perdas |
|---|---|---|---|---|---|---|
| **Todos** | 238 | 24% | -0.22R | -52.2R | 0.71 | 23 |
| Confiança MÉDIA | 121 | 23% | -0.25R | -29.8R | 0.68 | 14 |
| Confiança ALTA | 115 | 25% | -0.18R | -20.4R | 0.76 | 10 |
| Confiança MUITO ALTA | 2 | 0% | -1.00R | -2.0R | 0.00 | 2 |
| Forex | 78 | 23% | -0.24R | -19.1R | 0.68 | 10 |
| Cripto | 76 | 22% | -0.26R | -19.4R | 0.67 | 17 |
| Ações EUA | 40 | 25% | -0.21R | -8.3R | 0.72 | 8 |
| Ações Europa | 44 | 27% | -0.12R | -5.4R | 0.83 | 12 |
| Compras | 122 | 26% | -0.20R | -24.7R | 0.73 | 16 |
| Vendas | 116 | 22% | -0.24R | -27.5R | 0.70 | 14 |

Sinais por semana (média, todos os ativos): **2.3**

## Por ativo

| Ativo | Trades | Acerto | Média | Total | PF | Pior seq. |
|---|---|---|---|---|---|---|
| EUR/USD | 7 | 29% | -0.14R | -1.0R | 0.80 | 3 |
| GBP/USD | 11 | 9% | -0.46R | -5.1R | 0.49 | 7 |
| USD/JPY | 10 | 20% | -0.40R | -4.0R | 0.50 | 4 |
| USD/CHF | 9 | 22% | -0.22R | -2.0R | 0.72 | 5 |
| AUD/USD | 10 | 20% | -0.40R | -4.0R | 0.50 | 3 |
| USD/CAD | 17 | 35% | +0.12R | +2.0R | 1.18 | 5 |
| EUR/CHF | 14 | 21% | -0.36R | -5.0R | 0.55 | 4 |
| BTC/USD | 11 | 36% | +0.11R | +1.2R | 1.17 | 4 |
| ETH/USD | 11 | 36% | +0.22R | +2.4R | 1.35 | 3 |
| SOL/USD | 12 | 17% | -0.50R | -6.0R | 0.40 | 7 |
| XRP/USD | 12 | 17% | -0.47R | -5.6R | 0.44 | 8 |
| DOGE/USD | 18 | 17% | -0.30R | -5.5R | 0.63 | 9 |
| LINK/USD | 12 | 17% | -0.49R | -5.9R | 0.41 | 6 |
| Apple | 6 | 17% | -0.50R | -3.0R | 0.40 | 3 |
| Microsoft | 6 | 33% | +0.02R | +0.1R | 1.04 | 3 |
| Nvidia | 2 | 50% | +0.50R | +1.0R | 2.00 | 1 |
| Amazon | 4 | 0% | -1.00R | -4.0R | 0.00 | 4 |
| Meta | 4 | 50% | +0.51R | +2.0R | 2.02 | 2 |
| Alphabet | 7 | 14% | -0.36R | -2.5R | 0.58 | 6 |
| Tesla | 4 | 25% | -0.25R | -1.0R | 0.67 | 3 |
| AMD | 7 | 29% | -0.14R | -1.0R | 0.80 | 4 |
| ASML | 10 | 20% | -0.30R | -3.0R | 0.63 | 5 |
| SAP | 12 | 33% | +0.07R | +0.9R | 1.11 | 5 |
| Siemens | 4 | 25% | -0.25R | -1.0R | 0.67 | 2 |
| LVMH | 8 | 12% | -0.62R | -5.0R | 0.29 | 6 |
| Nestlé | 5 | 20% | -0.40R | -2.0R | 0.50 | 3 |
| Novartis | 5 | 60% | +0.93R | +4.7R | 3.33 | 1 |
| Roche | 0 | – | – | – | – | – |

## Setups descartados (motivo)

- confiança baixa: 3120
- alvo muito perto (R:R < 2): 968
- stop muito largo: 15

## Últimos 25 sinais (confira no TradingView, gráfico 4h)

| Data (Suíça) | Ativo | Lado | Confiança | Entrada | Stop | TP1 | R:R | Resultado |
|---|---|---|---|---|---|---|---|---|
| 2026-11-06 19:00 | AUD/USD | 🔴 Venda | MÉDIA (reteste) | 0.68653 | 0.69059 | 0.67841 | 1:2.0 | ❌ -1.00R |
| 2026-11-06 09:00 | SOL/USD | 🔴 Venda | MÉDIA (reteste) | 89.61 | 91.151 | 86.529 | 1:2.0 | ❌ -1.00R |
| 2026-11-06 01:00 | XRP/USD | 🔴 Venda | ALTA | 1.2058 | 1.2458 | 1.1259 | 1:2.0 | ✅ +2.00R |
| 2026-11-05 13:00 | SAP | 🟢 Compra | ALTA | 219.4 | 215.53 | 227.15 | 1:2.0 | ❌ -1.00R |
| 2026-10-30 01:00 | DOGE/USD | 🔴 Venda | ALTA | 0.07509 | 0.076864 | 0.071542 | 1:2.0 | ❌ -1.00R |
| 2026-10-30 01:00 | XRP/USD | 🔴 Venda | ALTA | 1.2349 | 1.2615 | 1.1818 | 1:2.0 | ❌ -1.00R |
| 2026-10-30 01:00 | ETH/USD | 🔴 Venda | ALTA | 2248.9 | 2302.5 | 2141.8 | 1:2.0 | ❌ -1.00R |
| 2026-10-22 23:00 | EUR/CHF | 🔴 Venda | MÉDIA (reteste) | 0.92004 | 0.92311 | 0.9139 | 1:2.0 | ❌ -1.00R |
| 2026-10-22 22:00 | Apple | 🟢 Compra | MÉDIA (reteste) | 348.32 | 340.45 | 364.06 | 1:2.0 | ❌ -1.00R |
| 2026-10-18 02:00 | LINK/USD | 🔴 Venda | MÉDIA (reteste) | 11.974 | 12.195 | 11.521 | 1:2.05 | ❌ -1.00R |
| 2026-10-14 19:00 | GBP/USD | 🔴 Venda | ALTA | 1.3155 | 1.32 | 1.3066 | 1:2.0 | ❌ -1.00R |
| 2026-10-12 23:00 | EUR/USD | 🔴 Venda | MÉDIA (reteste) | 1.1159 | 1.118 | 1.1119 | 1:2.0 | ❌ -1.00R |
| 2026-10-07 22:00 | Apple | 🟢 Compra | ALTA | 336.62 | 333.5 | 342.99 | 1:2.04 | ❌ -1.00R |
| 2026-10-07 19:30 | AMD | 🟢 Compra | MÉDIA (reteste) | 645.9 | 630.21 | 677.26 | 1:2.0 | ❌ -1.00R |
| 2026-10-01 19:00 | GBP/USD | 🔴 Venda | ALTA | 1.3186 | 1.3214 | 1.3131 | 1:2.0 | ❌ -1.00R |
| 2026-09-29 15:00 | EUR/USD | 🔴 Venda | MÉDIA (reteste) | 1.1347 | 1.1365 | 1.1311 | 1:2.0 | ❌ -1.00R |
| 2026-09-25 22:00 | LINK/USD | 🟢 Compra | MÉDIA (reteste) | 13.882 | 13.567 | 14.511 | 1:2.0 | ❌ -1.00R |
| 2026-09-25 14:00 | SOL/USD | 🟢 Compra | ALTA | 120.81 | 119.14 | 124.14 | 1:2.0 | ❌ -1.00R |
| 2026-09-23 19:00 | USD/CHF | 🟢 Compra | MÉDIA (reteste) | 0.82564 | 0.82115 | 0.83461 | 1:2.0 | ✅ +2.00R |
| 2026-09-18 17:30 | LVMH | 🔴 Venda | MÉDIA (reteste) | 402.05 | 406.15 | 393.85 | 1:2.0 | ❌ -1.00R |
| 2026-09-17 22:00 | Apple | 🟢 Compra | ALTA | 337.08 | 333.84 | 344.1 | 1:2.17 | ❌ -1.00R |
| 2026-09-16 06:00 | LINK/USD | 🔴 Venda | MÉDIA (reteste) | 10.816 | 11.181 | 9.7566 | 1:2.9 | ❌ -1.00R |
| 2026-09-10 19:00 | EUR/CHF | 🟢 Compra | MÉDIA (reteste) | 0.9437 | 0.94212 | 0.94686 | 1:2.0 | ✅ +2.00R |
| 2026-09-02 13:00 | LVMH | 🔴 Venda | ALTA | 436.7 | 448.64 | 412.83 | 1:2.0 | ✅ +2.00R |
| 2026-09-02 03:00 | EUR/CHF | 🟢 Compra | MÉDIA (reteste) | 0.9411 | 0.93979 | 0.94373 | 1:2.0 | ❌ -1.00R |

## Exemplo de e-mail (sinal mais recente)

**Assunto:** 🔴 VENDA AUD/USD 4H — Confiança MÉDIA

```
🔴 VENDA — AUD/USD — 4H
Confiança: MÉDIA (3/5)

Entrada:   0.68653
Stop:      0.69059  (+41 pips)
TP1:       0.67841  (-81 pips) → R:R 1:2.0 (projetado — sem zona à frente)
TP2:       0.67435  (-122 pips) → R:R 1:3.0
Posição:   0.02 lote  → risco 8 USD (0.5%)

Por quê:
• Candle fechou abaixo da suporte 0.68967–0.69012
• Rompimento forte (corpo grande, fechou na ponta)
• Varreu liquidez acima do último topo (0.70269) e voltou
• Diário em tendência de baixa ✅
• 2ª confirmação: reteste da zona segurou ✅

⚠️ Notícia: (no backtest não há checagem de notícias)
Invalidação: fechamento 4H acima de 0.69059

Gráfico: OANDA:AUDUSD no TradingView
Os preços vêm de fonte gratuita e podem diferir um pouco da sua corretora —
confira no gráfico antes de entrar.

Ferramenta de apoio — não é garantia de resultado.
```

## Dados

- EUR/USD: 3205 candles 4h (2024-11-12 → 2026-11-10 07:00)
- GBP/USD: 3205 candles 4h (2024-11-12 → 2026-11-10 07:00)
- USD/JPY: 3133 candles 4h (2024-11-12 → 2026-11-10 07:00)
- USD/CHF: 3148 candles 4h (2024-11-12 → 2026-11-10 07:00)
- AUD/USD: 3215 candles 4h (2024-11-12 → 2026-11-10 07:00)
- USD/CAD: 3209 candles 4h (2024-11-12 → 2026-11-10 07:00)
- EUR/CHF: 3207 candles 4h (2024-11-12 → 2026-11-10 07:00)
- BTC/USD: 4362 candles 4h (2024-11-12 → 2026-11-10 05:00)
- ETH/USD: 4362 candles 4h (2024-11-12 → 2026-11-10 05:00)
- SOL/USD: 4362 candles 4h (2024-11-12 → 2026-11-10 05:00)
- XRP/USD: 4362 candles 4h (2024-11-12 → 2026-11-10 05:00)
- DOGE/USD: 4362 candles 4h (2024-11-12 → 2026-11-10 05:00)
- LINK/USD: 4362 candles 4h (2024-11-12 → 2026-11-10 05:00)
- Apple: 991 candles 4h (2024-11-12 → 2026-11-09 22:00)
- Microsoft: 991 candles 4h (2024-11-12 → 2026-11-09 22:00)
- Nvidia: 991 candles 4h (2024-11-12 → 2026-11-09 22:00)
- Amazon: 991 candles 4h (2024-11-12 → 2026-11-09 22:00)
- Meta: 991 candles 4h (2024-11-12 → 2026-11-09 22:00)
- Alphabet: 991 candles 4h (2024-11-12 → 2026-11-09 22:00)
- Tesla: 991 candles 4h (2024-11-12 → 2026-11-09 22:00)
- AMD: 991 candles 4h (2024-11-12 → 2026-11-09 22:00)
- ASML: 1516 candles 4h (2024-11-12 → 2026-11-09 17:30)
- SAP: 1506 candles 4h (2024-11-12 → 2026-11-09 17:30)
- Siemens: 1506 candles 4h (2024-11-12 → 2026-11-09 17:30)
- LVMH: 1516 candles 4h (2024-11-12 → 2026-11-09 17:30)
- Nestlé: 1487 candles 4h (2024-11-12 → 2026-11-09 17:30)
- Novartis: 1487 candles 4h (2024-11-12 → 2026-11-09 17:30)

## ⚠️ Erros ao baixar dados

- Roche: RuntimeError: Yahoo indisponível para ROG.SW
