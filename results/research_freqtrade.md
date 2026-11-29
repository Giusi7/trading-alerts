# Pesquisa com Freqtrade — cripto 4h (laboratório de backtest)

Dados: Yahoo 1h → 4h (mesma função do projeto), 62 criptos da Kraken (as 62 do WATCHLIST que existem lá), 2024-12 → 2026-11. 1º ano = treino, 2º ano = prova (divisão em 2025-11-30). Custos de ida e volta 0,15 % (projeto) e 0,30 % (duro). 1 trade por vez por moeda.

> **Só pesquisa em histórico. Não é garantia de lucro.** Nada daqui foi para o scanner, o WATCHLIST, o risco ou os workflows. Não foi rodado bot, dry-run contínuo nem nenhuma operação.

## Resumo

- **Sanidade:** o Donchian do projeto foi reproduzido. Código do projeto nos meus dados (64 criptos): **2369 trades, acerto 39%, média +0.106R** (1º ano +0.09R, 2º ano +0.12R); o JSON do projeto diz n=2306, 39%, +0.11R (janela de dados 11 dias diferente). O Freqtrade só entra com **compra**; nesse lado ele bate com o meu simulador numpy em **693 de 695** trades, com o mesmo R em 99.1% deles.
- **Descoberta importante (não veio do Freqtrade):** o +0,10R do Donchian vem **todo do lado VENDA** (1711 trades, +0.18R). O lado COMPRA dá **-0.07R** (658 trades; 1º ano -0.12R, 2º ano -0.02R). Contexto: neste período 56 das 62 criptos caíram (mediana -82%; BTC -35%). Vender rompimentos para baixo funcionou num mercado que só caiu — um único regime.
- **A vantagem do Donchian é menos firme do que parecia:** no modo Freqtrade (62 moedas, entrada no abrir seguinte) a média é +0.102R (n=2510), mas o IC 95% sorteando **meses inteiros** é [-0.05; +0.24]R — **inclui zero** (chance de média ≤ 0: 10%). Contra entradas aleatórias a favor do diário (mesma moldura) ele ganha: placebo +0.021R, chance de igualar 0.2%. Ou seja: tem algo além de 'stop curto + tendência', mas pequeno, e 2 anos de um regime só não separam vantagem de sorte.
- **Viés de futuro:** o `lookahead-analysis` do Freqtrade (20 sinais) e o `recursive-analysis` **não acharam viés** no Donchian em versão Freqtrade; um teste independente no código do projeto (recalcular com dados cortados, 1051 candles) deu 0 diferenças. O +0,10R **não depende de enxergar o futuro**.
- **Estratégias públicas/clássicas:** **0 de 26 aprovadas** (13 estratégias × 2 variantes, nada otimizado). Nenhuma passa no intervalo de confiança corrigido pelos 26 testes. As que mais se aproximam (s004 com diário, Turtle 55d, RSI reversão) têm IC largo, amostra pequena ou são do mesmo tipo do Donchian — ficam como **candidatas a observar**, não aprovadas.
- **Freqtrade:** **descartar o Freqtrade** como ferramenta do projeto. Ele reproduziu o que o projeto já calcula e confirmou ausência de viés (útil, mas replicável em 20 linhas), não vende a descoberto aqui (e o jeito de contornar, o 'espelho' 1/preço, **superestima** a venda: +0.26R contra +0.15R da venda de verdade), e é muito mais lento (minutos a dezenas de minutos por estratégia, contra segundos no simulador). Nenhuma decisão mudou por causa dele; as informações úteis (lado venda, IC por meses, regime) vieram do próprio simulador.

## 1. Sanidade: reproduzir o Donchian

| Fonte | Trades | Acerto | Média | 1º ano | 2º ano |
|---|---|---|---|---|---|
| JSON do projeto (citado pelo gerente, dados até 18/11) | 2306 | 39% | +0.110R | – | – |
| Código do projeto nos meus dados, 64 criptos — compra+venda | 2369 | 39% | +0.106R | +0.091R | +0.119R |
| &nbsp;&nbsp;só compra | 658 | 32% | -0.074R | -0.124R | -0.020R |
| &nbsp;&nbsp;só venda | 1711 | 41% | +0.175R | +0.188R | +0.165R |
| Código do projeto, só as 62 da Kraken — compra+venda | 2296 | 39% | +0.102R | +0.084R | +0.118R |
| Simulador numpy, regra do projeto (entrada no fechamento), 62 — compra+venda | 2301 | 38% | +0.100R | +0.084R | +0.113R |
| &nbsp;&nbsp;só compra | 644 | 32% | -0.067R | -0.129R | +0.000R |
| &nbsp;&nbsp;só venda | 1657 | 41% | +0.164R | +0.181R | +0.151R |
| Simulador numpy, modo Freqtrade (entrada no abrir seguinte), 62 — compra+venda | 2510 | 38% | +0.102R | +0.058R | +0.142R |
| &nbsp;&nbsp;só compra | 704 | 34% | -0.020R | -0.074R | +0.039R |
| &nbsp;&nbsp;só venda | 1806 | 40% | +0.150R | +0.117R | +0.177R |
| **Freqtrade, só compra** | 695 | 34% | -0.021R | -0.085R | +0.048R |
| Freqtrade com o 'espelho' (preço invertido) — venda aproximada ⚠ enviesada | 1841 | 43% | +0.255R | +0.288R | +0.229R |

Como ler e diferenças com franqueza:
- O simulador numpy na regra do projeto bate com o código do projeto (2301 × 2296 trades; +0.100R × +0.102R): as poucas diferenças vêm de detalhes de ordem do 'um trade por vez'.
- Freqtrade × numpy (mesmas regras, lado compra): 693 trades em comum de 695 (Freqtrade) e 704 (numpy); R idêntico (±0,002) em 99.1%. As exceções são casos raros: um candle em que stop e alvo caem juntos (o Freqtrade pegou o alvo, o projeto conta perda) e saídas por tempo (o Freqtrade sai na abertura do candle seguinte, o projeto no fechamento do último).
- Entrada: o projeto entra no **fechamento do candle do sinal**, o Freqtrade no **abrir do candle seguinte**. Em cripto 24h dá quase o mesmo preço; o efeito na média do livro completo é pequeno (+0.100R contra +0.102R).
- Custos: Freqtrade rodou com fee 0 e o custo (0,15 % / 0,30 % de ida e volta sobre o preço de entrada, dividido pelo risco) foi descontado depois, como no projeto — a diferença só seria sensível se o stop mudasse com o custo, o que não ocorre.
- **Limitação central:** o Freqtrade com a Kraken (a única exchange liberada aqui) não vende a descoberto. Como o edge do Donchian está na venda, ele só consegue reproduzir a COMPRA (n=695, -0.021R; 1º ano -0.085R, 2º ano +0.048R), que é o lado **sem** vantagem. O 'espelho' (rodar a compra no preço 1/p) não serve: converte o alvo e o stop de forma assimétrica e dá +0,26R para uma venda que vale +0,15R. Por isso o lado VENDA e o livro combinado foram calculados com o simulador numpy, **que foi validado contra o Freqtrade** no lado compra.

## 2. Detector de viés de futuro

| Teste | Resultado |
|---|---|
| Freqtrade `lookahead-analysis` (Donchian compra+diário; BTC ETH SOL XRP ADA DOGE LINK AVAX; 2025-04-01 a 2025-11-01) | **sem viés**: 20 sinais conferidos, 0 de entrada, 0 de saída, 0 indicadores |
| Freqtrade `recursive-analysis` (BTC ETH SOL; aquecimento [130, 199, 399]) | **sem viés**: só o ATR muda (-0.003%, -0.000%, 0.000%), sinais e tendência diária não |
| Teste independente no código do projeto (`models.donchian_idea` com dados cortados em cada candle) | **0 diferenças** em 1051 candles de 10 moedas |

Ressalva: o `lookahead-analysis` testa a versão Freqtrade (a mesma regra, reescrita); o teste independente cobre o código real do projeto. O diário usa só dias fechados com defasagem de 2 dias (conservador).

## 3. Estratégias públicas e clássicas (pré-registro commitado antes dos resultados)

**Testes: 13 estratégias × 2 variantes (A = sinal puro, B = só a favor do diário) = 26 combinações; nenhuma otimizada, parâmetros dos arquivos originais; moldura de saída igual para todas (stop 2 ATR, alvo 2R, 90 candles).** Cada uma avaliada em compra+venda (a venda = as mesmas regras no preço invertido, diário 'down'), como o Donchian do projeto. O Freqtrade rodou o lado compra de 26/26; o resto (e a venda) é o numpy validado.

Regras de aprovação (todas): média > 0 no total e nos 2 anos (custo 0,15 %), n ≥ 300 (≥ 100 por ano), média > Donchian do mesmo framework (+0.102R), IC por blocos de mês com nível 99,8 % (Bonferroni 26) acima de zero, custo 0,30 % > 0, e controle aleatório p ≤ 0,0019.

Referência — **Donchian compra+venda no mesmo framework**: n=2510, +0.102R, 1º ano +0.058R, 2º ano +0.142R, custo 0,30 %: +0.069R, IC 95% [-0.05; +0.24]R. Lado compra -0.020R (n=704), lado venda +0.150R (n=1806).

| Estratégia | Var. | Trades | Acerto | Média | 1º ano | 2º ano | Custo 0,30% | IC 95% | IC 99,8% (corrigido) | Compra / Venda | Reprovada em |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Strategy004 (ADX/CCI/estocásticos) | diário | 319 | 52% | +0.451R | +0.89R | +0.16R | +0.42R | [+0.09; +0.74] | [-0.12; +0.91] | +0.07R / +0.55R | IC corrigido > 0 |
| RSI reversão (>30, acima EMA200) | puro | 430 | 42% | +0.215R | +0.14R | +0.29R | +0.18R | [-0.19; +0.62] | [-0.37; +0.83] | -0.11R / +0.33R | IC corrigido > 0, controle aleatório |
| RSI reversão (>30, acima EMA200) | diário | 418 | 42% | +0.215R | +0.14R | +0.29R | +0.18R | [-0.20; +0.63] | [-0.38; +0.84] | -0.15R / +0.34R | IC corrigido > 0, controle aleatório |
| Strategy004 (ADX/CCI/estocásticos) | puro | 1134 | 43% | +0.204R | +0.49R | +0.00R | +0.17R | [+0.03; +0.42] | [-0.05; +0.56] | +0.23R / +0.20R | IC corrigido > 0 |
| Turtle 55 dias | diário | 1785 | 39% | +0.140R | +0.04R | +0.22R | +0.11R | [-0.01; +0.28] | [-0.09; +0.37] | -0.03R / +0.22R | IC corrigido > 0 |
| Turtle 55 dias | puro | 2010 | 39% | +0.138R | +0.03R | +0.22R | +0.11R | [+0.01; +0.26] | [-0.06; +0.33] | +0.04R / +0.19R | IC corrigido > 0 |
| hlhb (RSI50+EMA5/10+ADX) | diário | 852 | 39% | +0.115R | +0.15R | +0.09R | +0.08R | [-0.10; +0.32] | [-0.21; +0.44] | -0.28R / +0.29R | IC corrigido > 0, controle aleatório |
| Squeeze (Bollinger/Keltner) | diário | 1230 | 38% | +0.099R | +0.20R | +0.05R | +0.06R | [-0.12; +0.32] | [-0.24; +0.45] | -0.14R / +0.18R | melhor que o Donchian, IC corrigido > 0 |
| VolatilitySystem (salto > 2 ATR) | diário | 2720 | 37% | +0.065R | +0.16R | -0.03R | +0.03R | [-0.11; +0.25] | [-0.19; +0.33] | -0.03R / +0.10R | média>0 total e 2 anos, melhor que o Donchian, IC corrigido > 0 |
| MACD + EMA200 | diário | 2620 | 36% | +0.043R | +0.07R | +0.02R | +0.01R | [-0.17; +0.26] | [-0.28; +0.41] | -0.19R / +0.15R | melhor que o Donchian, IC corrigido > 0 |
| MACD + EMA200 | puro | 3087 | 36% | +0.037R | +0.06R | +0.01R | -0.00R | [-0.15; +0.24] | [-0.25; +0.36] | -0.18R / +0.17R | melhor que o Donchian, IC corrigido > 0, custo 0,30% > 0 |
| TrendFollowing (EMA20+OBV) | diário | 5639 | 36% | +0.031R | +0.05R | +0.01R | -0.00R | [-0.12; +0.18] | [-0.19; +0.27] | -0.18R / +0.13R | melhor que o Donchian, IC corrigido > 0, custo 0,30% > 0 |
| Strategy001 (EMA20×EMA50 + Heikin-Ashi) | puro | 4113 | 36% | +0.025R | +0.07R | -0.02R | -0.01R | [-0.10; +0.15] | [-0.18; +0.23] | -0.05R / +0.09R | média>0 total e 2 anos, melhor que o Donchian, IC corrigido > 0, custo 0,30% > 0 |
| VolatilitySystem (salto > 2 ATR) | puro | 5535 | 35% | +0.014R | +0.06R | -0.03R | -0.02R | [-0.12; +0.16] | [-0.20; +0.24] | -0.05R / +0.06R | média>0 total e 2 anos, melhor que o Donchian, IC corrigido > 0, custo 0,30% > 0 |
| Strategy001 (EMA20×EMA50 + Heikin-Ashi) | diário | 1619 | 36% | +0.014R | +0.21R | -0.16R | -0.02R | [-0.20; +0.25] | [-0.32; +0.37] | -0.12R / +0.07R | média>0 total e 2 anos, melhor que o Donchian, IC corrigido > 0, custo 0,30% > 0 |
| Supertrend ×3 | puro | 10801 | 35% | +0.011R | -0.03R | +0.05R | -0.02R | [-0.10; +0.13] | [-0.16; +0.21] | -0.02R / +0.04R | média>0 total e 2 anos, melhor que o Donchian, IC corrigido > 0, custo 0,30% > 0 |
| Bandtastic (Bollinger 1σ) | diário | 8258 | 35% | +0.010R | -0.02R | +0.04R | -0.03R | [-0.13; +0.16] | [-0.21; +0.25] | -0.17R / +0.08R | média>0 total e 2 anos, melhor que o Donchian, IC corrigido > 0, custo 0,30% > 0 |
| Squeeze (Bollinger/Keltner) | puro | 2546 | 35% | +0.009R | +0.16R | -0.07R | -0.03R | [-0.14; +0.17] | [-0.22; +0.25] | -0.12R / +0.12R | média>0 total e 2 anos, melhor que o Donchian, IC corrigido > 0, custo 0,30% > 0 |
| Supertrend ×3 | diário | 6357 | 35% | +0.000R | -0.06R | +0.06R | -0.03R | [-0.12; +0.14] | [-0.19; +0.23] | -0.11R / +0.05R | média>0 total e 2 anos, melhor que o Donchian, IC corrigido > 0, custo 0,30% > 0 |
| TrendFollowing (EMA20+OBV) | puro | 7460 | 35% | -0.001R | +0.09R | -0.09R | -0.04R | [-0.09; +0.09] | [-0.14; +0.14] | -0.16R / +0.14R | média>0 total e 2 anos, melhor que o Donchian, IC corrigido > 0, custo 0,30% > 0 |
| hlhb (RSI50+EMA5/10+ADX) | puro | 2439 | 35% | -0.022R | +0.04R | -0.09R | -0.06R | [-0.14; +0.09] | [-0.20; +0.18] | -0.20R / +0.18R | média>0 total e 2 anos, melhor que o Donchian, IC corrigido > 0, custo 0,30% > 0 |
| Bandtastic (Bollinger 1σ) | puro | 13691 | 34% | -0.048R | -0.05R | -0.04R | -0.08R | [-0.14; +0.05] | [-0.19; +0.10] | -0.11R / +0.09R | média>0 total e 2 anos, melhor que o Donchian, IC corrigido > 0, custo 0,30% > 0 |
| Strategy002 (RSI+estocástico+Bollinger+martelo) | puro | 319 | 30% | -0.139R | -0.31R | +0.08R | -0.17R | [-0.38; +0.16] | [-0.49; +0.35] | -0.15R / -0.12R | média>0 total e 2 anos, melhor que o Donchian, IC corrigido > 0, custo 0,30% > 0 |
| Strategy003 (RSI+Fisher+MFI+EMAs) | puro | 703 | 30% | -0.153R | +0.09R | -0.38R | -0.19R | [-0.44; +0.20] | [-0.57; +0.37] | -0.21R / -0.14R | média>0 total e 2 anos, melhor que o Donchian, IC corrigido > 0, custo 0,30% > 0 |
| Strategy003 (RSI+Fisher+MFI+EMAs) | diário | 584 | 30% | -0.156R | +0.09R | -0.36R | -0.19R | [-0.47; +0.24] | [-0.61; +0.44] | -0.09R / -0.18R | média>0 total e 2 anos, melhor que o Donchian, IC corrigido > 0, custo 0,30% > 0 |
| Strategy002 (RSI+estocástico+Bollinger+martelo) | diário | 103 | 28% | -0.207R | -0.40R | +0.05R | -0.24R | [-0.47; +0.15] | [-0.59; +0.38] | -0.08R / -0.27R | média>0 total e 2 anos, n grande, melhor que o Donchian, IC corrigido > 0, custo 0,30% > 0 |

Leituras:
- **Nenhuma** aprovada. A maioria nem tem média positiva nos dois anos.
- Em **23 das 26** combinações o lado venda é melhor que o lado compra — o mesmo padrão do Donchian, provável consequência do regime (mercado que só caiu).
- Candidatas a observar (passam em tudo, menos no IC corrigido): **Strategy004 (ADX/CCI/estocásticos)** (diário): n=319, +0.45R, IC 95% [+0.09; +0.74], controle aleatório p<0,0005; **Strategy004 (ADX/CCI/estocásticos)** (puro): n=1134, +0.20R, IC 95% [+0.03; +0.42], controle aleatório p<0,0005; **Turtle 55 dias** (diário): n=1785, +0.14R, IC 95% [-0.01; +0.28], controle aleatório p<0,0005; **Turtle 55 dias** (puro): n=2010, +0.14R, IC 95% [+0.01; +0.26], controle aleatório p<0,0005.
  Com 26 testes é de se esperar que alguns passem a régua não-corrigida só por sorte; o s004 em particular tem n=319 (a régua é 300) e 79 % de vendas. **Não incluir.**

### Conferência Freqtrade × numpy no lado compra

| Estratégia / variante | Freqtrade: trades / média | numpy: trades / média |
|---|---|---|
| Strategy001 (EMA20×EMA50 + Heikin-Ashi) (diário) | 462 / -0.120R | 470 / -0.120R |
| Strategy001 (EMA20×EMA50 + Heikin-Ashi) (puro) | 2110 / -0.047R | 2173 / -0.045R |
| Strategy002 (RSI+estocástico+Bollinger+martelo) (diário) | 33 / -0.080R | 33 / -0.080R |
| Strategy002 (RSI+estocástico+Bollinger+martelo) (puro) | 172 / -0.174R | 185 / -0.149R |
| Strategy003 (RSI+Fisher+MFI+EMAs) (diário) | 129 / -0.071R | 128 / -0.087R |
| Strategy003 (RSI+Fisher+MFI+EMAs) (puro) | 178 / -0.180R | 180 / -0.206R |
| Strategy004 (ADX/CCI/estocásticos) (diário) | 66 / +0.090R | 67 / +0.073R |
| Strategy004 (ADX/CCI/estocásticos) (puro) | 577 / +0.216R | 593 / +0.227R |
| hlhb (RSI50+EMA5/10+ADX) (diário) | 249 / -0.284R | 257 / -0.283R |
| hlhb (RSI50+EMA5/10+ADX) (puro) | 1446 / -0.208R | 1479 / -0.203R |
| Supertrend ×3 (diário) | 2065 / -0.102R | 2098 / -0.108R |
| Supertrend ×3 (puro) | 5308 / -0.022R | 5449 / -0.015R |
| Bandtastic (Bollinger 1σ) (diário) | 2420 / -0.158R | 2466 / -0.166R |
| Bandtastic (Bollinger 1σ) (puro) | 8966 / -0.107R | 9201 / -0.110R |
| TrendFollowing (EMA20+OBV) (diário) | 1790 / -0.177R | 1819 / -0.184R |
| TrendFollowing (EMA20+OBV) (puro) | 6740 / -0.156R | 6917 / -0.160R |
| VolatilitySystem (salto > 2 ATR) (diário) | 714 / -0.033R | 721 / -0.030R |
| VolatilitySystem (salto > 2 ATR) (puro) | 2802 / -0.054R | 2884 / -0.052R |
| Turtle 55 dias (diário) | 551 / -0.027R | 557 / -0.026R |
| Turtle 55 dias (puro) | 729 / +0.046R | 740 / +0.044R |
| MACD + EMA200 (diário) | 843 / -0.187R | 854 / -0.187R |
| MACD + EMA200 (puro) | 1139 / -0.182R | 1163 / -0.178R |
| RSI reversão (>30, acima EMA200) (diário) | 102 / -0.169R | 106 / -0.145R |
| RSI reversão (>30, acima EMA200) (puro) | 105 / -0.137R | 109 / -0.114R |
| Squeeze (Bollinger/Keltner) (diário) | 323 / -0.134R | 327 / -0.136R |
| Squeeze (Bollinger/Keltner) (puro) | 1175 / -0.113R | 1216 / -0.122R |

## 4. Controle aleatório

Entradas em candles sorteados (a favor do diário, lado conforme a proporção do livro, mesmo nº de trades por moeda, 2 000 sorteios, mesma moldura). Donchian: placebo médio +0.021R (faixa 5–95%: -0.03R a +0.07R), chance de igualar o Donchian 0.2%. O placebo ser levemente positivo mostra que a moldura (stop 2 ATR / alvo 2R) a favor da tendência não é neutra num mercado em queda.

## 5. Hyperopt

Não usado. É o caminho mais fácil de se enganar: com milhares de combinações de parâmetros em 2 anos de um só regime, o melhor resultado é quase sempre ajuste ao passado. Só valeria com walk-forward pré-registrado e contando cada combinação como teste múltiplo.

## 6. Ressalvas honestas

- Dados gratuitos do Yahoo (sem bid/ask, sem profundidade); o custo (0,15 % / 0,30 %) é suposição, e em altcoins pequenas o spread real e o slippage podem ser piores.
- **Um só regime**: 2 anos em que 56 de 62 criptos caíram. Toda vantagem de venda pode desaparecer (ou virar prejuízo) num mercado de alta.
- A Kraken lista as moedas, mas as vendas a descoberto simuladas pressupõem futuros/margem (funding e liquidação não foram modelados).
- Os trades de um mesmo mês são correlacionados (cripto se move em bloco): o IC por blocos de mês é bem mais largo que o ingênuo — e é o honesto.
- 62 moedas; THETA e IOTA do projeto não existem na Kraken (Freqtrade), por isso os números do Freqtrade/numpy usam 62.
- O pré-registro foi commitado antes dos resultados; uma **emenda** (livro compra+venda) foi commitada depois de olhar só o Donchian e **depois de iniciar** (mas antes de abrir) a rodada das 26 estratégias — ver `research/freqtrade/PREREGISTRO.md`.
- Resultados de 'qualidade de dados' (buracos, candles planos, extremos) no JSON: nenhum duplicado; no máximo 8 buracos curtos por moeda; 46 candles > 8 ATR em 62 moedas (movimentos reais de cripto, não erro de dado).

## 7. Recomendação

- **Estratégias novas: não incluir nenhuma.** Nada passou; nada é melhor do que o Donchian de forma estatisticamente distinguível.
- **Freqtrade: descartar.** Não adiciona ao `requirements.txt`; os scripts ficam em `research/freqtrade/` só como registro reproduzível.
- **Decisão que o gerente pode querer tomar (informação, não mudança):** nos números do próprio projeto o Donchian de **COMPRA** tem média negativa (-0.07R, 1º ano -0.12R, 2º ano -0.02R); o que sustenta o modelo é a VENDA. Vale decidir se os alertas de compra do Donchian continuam, e se a nota de confiança deve separar os dois lados. E lembrar que o IC por meses do conjunto inclui zero.

## Como reproduzir

```
python -m venv .venv && .venv/bin/pip install freqtrade requests pandas numpy
# (o TA-Lib já vem como wheel no pip; se o certificado do proxy falhar, acrescente o CA ao certifi do venv)
U=ft/user_data; D=$U/data/kraken
.venv/bin/python research/freqtrade/prepare_data.py $U            # baixa 1h do Yahoo → 4h/1d feather
.venv/bin/python research/freqtrade/fix_tiny_prices.py $D          # SHIB/BONK ×1e6
.venv/bin/python research/freqtrade/make_mirror.py $D $U/data_inv/kraken   # só para mostrar o viés do espelho
.venv/bin/python research/freqtrade/make_config.py $D ft/config.json
.venv/bin/python research/freqtrade/reference_project.py $D out    # Donchian do projeto
FT_BIN=.venv/bin/freqtrade .venv/bin/python research/freqtrade/run_grid.py ft out 3   # Freqtrade, 26 backtests
.venv/bin/python research/freqtrade/analysis.py $D out out/analysis.json
.venv/bin/python research/freqtrade/sanity.py $D out out/sanity.json
research/freqtrade/run_bias.sh ft .venv/bin/freqtrade ; .venv/bin/python research/freqtrade/bias_project.py $D
.venv/bin/python research/freqtrade/make_report.py out results
```
O Freqtrade usa a exchange `kraken` só para ter mercados; o config é dry-run, sem chaves. O `ccxt` do Freqtrade precisa confiar no CA do proxy do ambiente.
