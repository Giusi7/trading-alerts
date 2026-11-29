# Pré-registro — pesquisa Freqtrade (cripto 4h)

> Escrito e commitado **antes** de rodar qualquer estratégia nova. Só a "sanidade" (reproduzir o Donchian)
> pode ter sido olhada antes; nenhum resultado das estratégias abaixo foi visto.
> Qualquer mudança depois deste commit vai para a seção **Emendas** no fim, com data e motivo.

## Dados e regras fixas

- Dados: Yahoo 1h (~728 dias) das 64 criptos do WATCHLIST → 4h alinhado como no projeto
  (`data.resample_4h`, âncora 00:00 UTC) + diário do Yahoo (1100 dias) só para a tendência.
  Freqtrade roda com exchange `kraken` (só para ter mercados/precisão) e pares `XXX/USD`; 62 das 64 existem
  na Kraken (ficam de fora THETA e IOTA do lado Freqtrade; o simulador do projeto usa as 64).
- 1º ano = treino, 2º ano = prova (meio entre o 1º e o último candle).
- Custo de ida e volta: **0,15 %** (projeto) e **0,30 %** (duro). No Freqtrade = `fee` de 0,075 % / 0,15 % por lado.
- 1 trade por vez por moeda. Entrada no abrir do candle seguinte ao sinal (regra do Freqtrade); no projeto é no
  fechamento do candle do sinal (em cripto 24h, o mesmo preço, a menos de ruído do Yahoo).
- **Só compra (long).** Kraken spot/Freqtrade offline não permite vender a descoberto aqui; o benchmark justo é
  o **Donchian só-compra** medido no mesmo framework. O Donchian completo do projeto (compra+venda) é só referência.
- Moldura de saída **igual para todas** (para o R ser comparável e para isolar só a qualidade do SINAL de entrada):
  stop = entrada − 2 ATR(14, Wilder, calculado no candle do sinal); alvo = +2R; saída por tempo = 90 candles
  (fecha no último fechamento); stop e alvo no mesmo candle = perda. Não usamos as saídas originais das estratégias.
- R de cada trade = (preço de saída − entrada)/(entrada − stop inicial) − custo/risco.
- Sem hyperopt. Parâmetros = os do arquivo original (ou padrão da indicação clássica). Não se mexe em nada depois.

## Estratégias (13) — escolhidas ANTES de ver resultados

Todas com indicadores/limites do código original, só trocando o timeframe para 4h. Cada uma roda em 2 variantes:
**(A)** sinal puro; **(B)** sinal + diário em alta (a mesma tendência do projeto, `daily_trend` com a mesma defasagem).
Total = 13 × 2 = **26 testes** (+ o Donchian-benchmark, que é a referência, não conta como teste de aprovação).

Do repositório `freqtrade/freqtrade-strategies` (sinal de ENTRADA long):

| # | Nome | Sinal de entrada |
|---|---|---|
| 1 | Strategy001 | EMA20 cruza acima da EMA50, fechamento Heikin-Ashi > EMA20, candle HA verde |
| 2 | Strategy002 | RSI<30, estocástico slowk<20, fechamento < banda inferior de Bollinger(20,2, preço típico), martelo (TA-Lib CDLHAMMER) |
| 3 | Strategy003 | RSI<28, close<SMA40, fisher_rsi<-0,94, MFI<16, (EMA50>EMA100 ou EMA5 cruza EMA10), fastd>fastk |
| 4 | Strategy004 | (ADX>50 ou ADX35>26), CCI<-100, estocásticos rápido/lento sobrevendidos, fastk cruza fastd, volume médio 12 > 0,75 |
| 5 | hlhb | RSI(10 do hl2) cruza 50, EMA5 cruza EMA10, ADX>25 (já nasce em 4h) |
| 6 | Supertrend | 3 Supertrends (mult/período = 4/8, 7/9, 1/8, os `buy_params` do arquivo) todos em 'alta' |
| 7 | Bandtastic | fechamento < banda inferior de Bollinger(20, 1 desvio, preço típico), volume>0 (guardas desligadas, padrão do arquivo) |
| 8 | TrendFollowingStrategy | fechamento cruza acima da EMA20 e OBV sobe |
| 9 | VolatilitySystem | variação do fechamento > 2×ATR(14) do candle anterior (ATR em 4h; o original reamostra para 3h/1h) |

Clássicas de tendência/reversão:

| # | Nome | Sinal de entrada |
|---|---|---|
| 10 | Turtle 55d | fecha acima da máxima dos últimos 55 dias (330 candles de 4h), cruzando |
| 11 | MACD+EMA200 | MACD(12,26,9) cruza acima da linha de sinal com MACD<0 e fechamento > EMA200 |
| 12 | RSI reversão | RSI(14) cruza acima de 30 vindo de baixo, com fechamento > EMA200 |
| 13 | Squeeze | já existente em `crypto_research.py`: squeeze (Bollinger dentro de Keltner) ≥ 6 candles e fecha acima da banda superior |

Obs.: as estratégias 2–4 e 7 são de reversão a muito curto prazo, 5m/15m; em 4h devem gerar poucos sinais.
Isso é aceitável: o objetivo é testar se algo sobrevive, não "salvar" estratégia.

## Critério de aprovação (todos obrigatórios), por estratégia/variante

1. Custo 0,15 %: média de R > 0 no total **e** no 1º ano **e** no 2º ano.
2. n ≥ 300 trades no total e ≥ 100 em cada ano (amostra grande).
3. Média > média do Donchian só-compra no mesmo framework/mesmos pares.
4. Intervalo de confiança da média por bootstrap em blocos de mês (10 000 sorteios) **com nível corrigido por Bonferroni
   para 26 testes** (IC de 1 − 0,05/26 ≈ 99,81 %) **não encosta em zero**.
5. Custo 0,30 %: média ainda > 0.
6. Controle aleatório: entradas em candles sorteados (mesmo nº de trades por moeda, mesma moldura de stop/alvo,
   2 000 sorteios, simulador numpy validado contra o Freqtrade) — a chance de um sorteio aleatório igualar ou passar a estratégia tem de ser p ≤ 0,05/26 (≈ 0,0019).

Qualquer falha em qualquer item = **não aprovada**. Conclusão honesta possível: "descartar".

## Viés de futuro

- `lookahead-analysis` e `recursive-analysis` do Freqtrade na versão Freqtrade do Donchian (e nas estratégias novas,
  se chegarem a ser aprovadas). Resultado reportado como está.

## Hyperopt

- Não usado. Se algum dia for usado: só com walk-forward pré-registrado e contando cada combinação como teste múltiplo.

## Emendas

(nenhuma até este commit)
