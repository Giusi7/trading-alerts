# Pesquisa com vectorbt — Varrida de liquidez (forex)

Período dos dados: 2024-12-01 → 2026-11-27 (4h). 1º ano = treino, 2º ano = prova (divisão em 2025-11-29). Dados gratuitos do Yahoo (1h → 4h).

> **Só pesquisa em histórico. Não é garantia de lucro.** Nada daqui foi para o scanner, o WATCHLIST ou o risco.

## Resumo

- **Sanidade:** a reprodução bate: mesmos sinais, mesmos candles de entrada/saída; R diferente em 1 trade(s) (gap de fim de semana). Resultado ~igual ao JSON (diferença só de janela de dados). Isso só prova que a ferramenta executa as mesmas regras; **não** é uma segunda confirmação independente da estratégia (os sinais são os mesmos).
- **Varrida em forex:** média +0.35R, IC 95% [+0.01; +0.70]R (exclui zero; em blocos de mês: [+0.03; +0.67]R — exclui zero). Positiva em 24/27 das combinações de parâmetros e em 21/27 nos dois anos.
- **Vantagem robusta ou sorte?** **Evidência moderada, não conclusiva** — há sinal real (não é só estrutura de stop/alvo), mas a vantagem é pequena e incerta: contra o placebo (candles aleatórios, mesmas regras de stop/alvo) a Varrida ganha: placebo -0.14R, chance de igualar 0.0%; mas o intervalo de confiança é largo ([+0.01; +0.70]R), os 5 melhores trades dão 58% do lucro (sem eles +0.15R) e nos 15 pares extras a mesma regra deu -0.16R. Pode ser vantagem real modesta nos pares principais OU sorte do histórico (2 anos, um só regime). Só mais tempo em paper trading separa as duas hipóteses.
- **Pares extras:** **nenhum** dos 15 pares extras passou (positivo nos 2 anos, n ≥ 15). Juntos: 280 trades, -0.16R (IC 95% [-0.36; +0.04]R); sem custo seria -0.02R. **Não incluir nenhum no WATCHLIST.** Isso também é um aviso: a vantagem da Varrida não se repete em cruzamentos.
- **MUITO ALTA:** 4 de 10 combinações cumprem a regra (≈ 2,5 seriam esperadas só por sorte) e nenhuma é estatisticamente significativa depois da correção por testes múltiplos. A única que também funciona nos pares extras (não usados na escolha) é **PD+SESS**: 48 trades, +0.64R nos pares atuais (+0.64/+0.64R por ano) e +0.36R nos extras (base deles -0.16R; IC 95% nos extras [-0.06; +0.79]R, encosta em zero). É **candidata a observar**, não prova: **não criar o nível MUITO ALTA agora**; sugestão: registrar essa etiqueta nos alertas só como informação e reavaliar com mais dados reais.
- **vectorbt:** **descartar o vectorbt.** Ele reproduziu o simulador do projeto (mesmos candles em 112 trades), mas não mudou nenhuma decisão: o simulador do projeto já roda em milissegundos, e tudo o que foi feito aqui (sensibilidade, bootstrap, placebo, pares, filtros) daria o mesmo resultado com `research.simulate` + numpy, sem a dependência. A única informação nova que veio dele foi o fill realista em buraco de fim de semana (1 trade, ~0,005R na média) — dá para copiar essa regra de 3 linhas para `research.simulate` sem instalar nada. Não adicionar ao requirements.txt; o script fica como registro reproduzível.

## 1. Sanidade: o vectorbt reproduz os números atuais?

| Fonte | Trades | Acerto | Média | 1º ano | 2º ano |
|---|---|---|---|---|---|
| `model_stats.json` (gerado em 18/11/2026) | 111 | 39% | +0.34R | +0.35R | +0.32R |
| Simulador do projeto, dados cortados em 2026-11-18 | 110 | 39% | +0.35R | +0.38R | +0.31R |
| Simulador do projeto, dados de hoje | 112 | 39% | +0.35R | +0.36R | +0.35R |
| **vectorbt, dados de hoje** | 112 | 39% | +0.35R | +0.36R | +0.34R |

- Sinais: 152 sinais de `sweep_idea` conferidos um a um contra os meus candidatos: **0 diferenças**.
- Trades vectorbt x simulador do projeto: entrada e saída no mesmo candle em **112 de 112** trades; R diferente em **1**: AUDUSD 2026-01-29 projeto -1.02R × vectorbt -1.62R (o candle ABRIU além do stop — buraco de fim de semana; o projeto assume saída no stop, o vectorbt sai na abertura, que é o fill realista).
- Por que o JSON não bate 100% com os dados de hoje: o Yahoo só dá ~2 anos de 1h, então a janela anda junto com a data (o JSON foi feito em 18/11; hoje é 29/11 — entraram ~9 dias novos e saíram ~9 dias do começo, e o ponto de corte treino/prova também mudou). O corte em 18/11 acima mostra quanto é só efeito de janela.

## 2. Pares extras de forex

Custos de ida e volta usados (pips): atuais = os da produção (1,2; EUR/CHF 1,5). Extras: EURGBP 1.5, EURJPY 1.8, GBPJPY 2.5, AUDJPY 2.2, CADJPY 2.5, CHFJPY 3.0, NZDUSD 1.8, EURAUD 2.5, GBPAUD 3.0, GBPCHF 3.0, AUDNZD 3.0, NZDJPY 3.0, EURCAD 2.5, AUDCAD 2.5, GBPCAD 3.5. Regra de aprovação: média > 0 no total **e** no 1º **e** no 2º ano, com n ≥ 15 e ≥ 5 trades em cada ano.

| Par | Custo (pips) | Trades | Acerto | Média | 1º ano (n) | 2º ano (n) | Média c/ custo ×1,5 | ×2 | Aprovado? |
|---|---|---|---|---|---|---|---|---|---|
| EURUSD (atual) | 1.2 | 11 | 36% | +0.24R | -0.12R (7) | +0.87R (4) | +0.20R | +0.16R | não |
| GBPUSD (atual) | 1.2 | 12 | 42% | +0.29R | +1.47R (4) | -0.29R (8) | +0.26R | +0.23R | não |
| USDJPY (atual) | 1.2 | 17 | 35% | +0.24R | +0.26R (11) | +0.19R (6) | +0.21R | +0.19R | **SIM** |
| USDCHF (atual) | 1.2 | 24 | 46% | +0.66R | +0.70R (12) | +0.61R (12) | +0.61R | +0.56R | **SIM** |
| AUDUSD (atual) | 1.2 | 13 | 31% | +0.04R | +0.86R (6) | -0.67R (7) | -0.01R | -0.05R | não |
| USDCAD (atual) | 1.2 | 12 | 33% | +0.34R | +0.38R (6) | +0.30R (6) | +0.30R | +0.27R | não |
| EURCHF (atual) | 1.5 | 23 | 44% | +0.38R | -0.17R (14) | +1.23R (9) | +0.31R | +0.25R | não |
| EURGBP (extra) | 1.5 | 19 | 37% | +0.04R | +0.80R (7) | -0.41R (12) | -0.07R | -0.17R | não |
| EURJPY (extra) | 1.8 | 21 | 29% | +0.01R | +0.10R (7) | -0.03R (14) | -0.02R | -0.06R | não |
| GBPJPY (extra) | 2.5 | 15 | 20% | -0.38R | -0.45R (7) | -0.32R (8) | -0.42R | -0.46R | não |
| AUDJPY (extra) | 2.2 | 15 | 13% | -0.64R | -0.75R (10) | -0.43R (5) | -0.69R | -0.75R | não |
| CADJPY (extra) | 2.5 | 20 | 45% | +0.02R | -0.17R (11) | +0.26R (9) | -0.04R | -0.10R | não |
| CHFJPY (extra) | 3.0 | 16 | 31% | +0.04R | +0.52R (9) | -0.59R (7) | -0.02R | -0.08R | não |
| NZDUSD (extra) | 1.8 | 12 | 25% | -0.22R | +0.50R (7) | -1.23R (5) | -0.30R | -0.38R | não |
| EURAUD (extra) | 2.5 | 25 | 28% | -0.03R | +0.00R (9) | -0.05R (16) | -0.08R | -0.13R | não |
| GBPAUD (extra) | 3.0 | 13 | 38% | +0.20R | +0.11R (8) | +0.36R (5) | +0.15R | +0.11R | não |
| GBPCHF (extra) | 3.0 | 22 | 36% | +0.05R | +0.91R (9) | -0.55R (13) | -0.06R | -0.16R | não |
| AUDNZD (extra) | 3.0 | 20 | 30% | -0.16R | -0.56R (10) | +0.24R (10) | -0.26R | -0.36R | não |
| NZDJPY (extra) | 3.0 | 19 | 21% | -0.37R | -0.17R (10) | -0.59R (9) | -0.47R | -0.57R | não |
| EURCAD (extra) | 2.5 | 15 | 20% | -0.49R | -1.11R (7) | +0.05R (8) | -0.56R | -0.63R | não |
| AUDCAD (extra) | 2.5 | 31 | 19% | -0.46R | -0.40R (19) | -0.56R (12) | -0.52R | -0.59R | não |
| GBPCAD (extra) | 3.5 | 17 | 29% | -0.03R | +0.18R (9) | -0.28R (8) | -0.11R | -0.18R | não |

- Extras aprovados: **nenhum**.
- Contagem de controle: dos 7 pares atuais, 2 passam na mesma regra; dos 15 extras, 0 passam. Com 22 pares testados, alguns passam só por sorte.
- Todos os extras juntos (sem escolher): 280 trades, média -0.16R (1º ano -0.07R, 2º ano -0.25R); IC 95% da média [-0.36; +0.04].
- Só os aprovados: 0 trades, média –R — este número é **otimista** porque os pares foram escolhidos olhando o resultado.
- Se o custo fosse ZERO nos extras, a média seria -0.02R (+0.06/-0.10R por ano): o spread maior dos cruzamentos não explica sozinho o resultado ruim.

### Qualidade dos dados (1h do Yahoo → 4h)

| Par | Candles 1h | Candles 4h | Início | Fim | Buracos curtos (4–40h) | Buracos ≥60h | Candles planos % | Candles > 8 ATR | Duplicados |
|---|---|---|---|---|---|---|---|---|---|
| EURUSD | 12268 | 3205 | 2024-12-01 | 2026-11-27 | 5 | 1 | 2.71 | 0 | 0 |
| GBPUSD | 12271 | 3205 | 2024-12-01 | 2026-11-27 | 5 | 1 | 3.03 | 0 | 0 |
| USDJPY | 12201 | 3133 | 2024-12-01 | 2026-11-27 | 4 | 1 | 0.89 | 0 | 0 |
| USDCHF | 12215 | 3149 | 2024-12-01 | 2026-11-27 | 5 | 1 | 1.33 | 0 | 0 |
| AUDUSD | 12334 | 3215 | 2024-12-01 | 2026-11-27 | 1 | 1 | 3.2 | 0 | 0 |
| USDCAD | 12336 | 3209 | 2024-12-01 | 2026-11-27 | 0 | 1 | 1.18 | 0 | 0 |
| EURCHF | 12305 | 3214 | 2024-12-01 | 2026-11-27 | 5 | 0 | 2.43 | 0 | 0 |
| EURGBP | 12292 | 3208 | 2024-12-01 | 2026-11-27 | 4 | 1 | 2.4 | 0 | 0 |
| EURJPY | 12278 | 3207 | 2024-12-01 | 2026-11-27 | 5 | 1 | 2.31 | 0 | 0 |
| GBPJPY | 12275 | 3205 | 2024-12-01 | 2026-11-27 | 5 | 1 | 2.75 | 0 | 0 |
| AUDJPY | 12281 | 3207 | 2024-12-01 | 2026-11-27 | 5 | 1 | 2.56 | 0 | 0 |
| CADJPY | 12280 | 3207 | 2024-12-01 | 2026-11-27 | 5 | 1 | 2.4 | 0 | 0 |
| CHFJPY | 12300 | 3210 | 2024-12-01 | 2026-11-27 | 4 | 0 | 2.93 | 0 | 0 |
| NZDUSD | 12336 | 3216 | 2024-12-01 | 2026-11-27 | 0 | 1 | 2.99 | 0 | 0 |
| EURAUD | 12286 | 3208 | 2024-12-01 | 2026-11-27 | 4 | 1 | 1.96 | 0 | 0 |
| GBPAUD | 12327 | 3215 | 2024-12-01 | 2026-11-27 | 1 | 1 | 2.83 | 0 | 0 |
| GBPCHF | 12277 | 3207 | 2024-12-01 | 2026-11-27 | 5 | 1 | 2.21 | 0 | 0 |
| AUDNZD | 12333 | 3216 | 2024-12-01 | 2026-11-27 | 0 | 1 | 2.64 | 0 | 0 |
| NZDJPY | 12279 | 3207 | 2024-12-01 | 2026-11-27 | 5 | 1 | 2.71 | 0 | 0 |
| EURCAD | 12288 | 3208 | 2024-12-01 | 2026-11-27 | 4 | 1 | 1.22 | 0 | 0 |
| AUDCAD | 12334 | 3216 | 2024-12-01 | 2026-11-27 | 0 | 1 | 2.49 | 0 | 0 |
| GBPCAD | 12329 | 3215 | 2024-12-01 | 2026-11-27 | 1 | 1 | 2.24 | 0 | 0 |

Leitura: fim de semana (~48h sem candles) é normal e não conta. Buracos curtos só caem em Natal/Ano Novo (feriado); candles planos (~2–3%) são horas de baixíssima liquidez (fim de semana/feriado); nenhum candle absurdo (> 8 ATR). USDJPY/USDCHF têm ~70 candles a menos que os outros por diferença de horário de abertura de domingo no Yahoo — sem impacto relevante. (Dado gratuito não tem bid/ask: o spread é suposição.)

## 3. Robustez da Varrida

Universo: EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, USDCAD, EURCHF. Base: 112 trades, acerto 39%, média +0.35R (1º ano +0.36R, 2º ano +0.34R).

### 3a. Sensibilidade (um parâmetro por vez; linha em negrito = valor de produção)

| Parâmetro | Valor | Trades | Acerto | Média | 1º ano | 2º ano |
|---|---|---|---|---|---|---|
| buf | 0.1 | 136 | 38% | +0.33R | +0.37R | +0.30R |
| **buf** | **0.2** | 112 | 39% | +0.35R | +0.36R | +0.34R |
| buf | 0.3 | 91 | 40% | +0.32R | +0.34R | +0.29R |
| buf | 0.4 | 65 | 34% | +0.07R | +0.02R | +0.12R |
| buf | 0.5 | 47 | 30% | -0.05R | +0.06R | -0.13R |
| min_stop | 0.3 | 133 | 38% | +0.30R | +0.13R | +0.48R |
| **min_stop** | **0.5** | 112 | 39% | +0.35R | +0.36R | +0.34R |
| min_stop | 0.75 | 63 | 35% | +0.18R | +0.21R | +0.14R |
| min_stop | 1.0 | 34 | 32% | +0.09R | +0.35R | -0.14R |
| max_stop | 2.0 | 112 | 39% | +0.35R | +0.36R | +0.34R |
| max_stop | 2.5 | 112 | 39% | +0.35R | +0.36R | +0.34R |
| **max_stop** | **3.0** | 112 | 39% | +0.35R | +0.36R | +0.34R |
| max_stop | 4.0 | 112 | 39% | +0.35R | +0.36R | +0.34R |
| min_rr | 1.5 | 185 | 40% | +0.20R | +0.20R | +0.20R |
| **min_rr** | **2.0** | 112 | 39% | +0.35R | +0.36R | +0.34R |
| min_rr | 2.5 | 65 | 34% | +0.32R | +0.16R | +0.46R |
| min_rr | 3.0 | 39 | 23% | +0.03R | +0.19R | -0.16R |
| max_hold | 30 | 112 | 39% | +0.31R | +0.29R | +0.34R |
| max_hold | 60 | 112 | 39% | +0.33R | +0.32R | +0.34R |
| **max_hold** | **90** | 112 | 39% | +0.35R | +0.36R | +0.34R |
| max_hold | 150 | 112 | 39% | +0.35R | +0.36R | +0.34R |
| alvo_fixo_R | 1.5 | 527 | 41% | -0.03R | -0.01R | -0.05R |
| alvo_fixo_R | 2.0 | 508 | 34% | -0.05R | -0.01R | -0.10R |
| alvo_fixo_R | 2.5 | 485 | 30% | -0.03R | +0.01R | -0.08R |
| alvo_fixo_R | 3.0 | 472 | 25% | -0.07R | -0.04R | -0.11R |

### 3b. Grade conjunta (buffer × stop máx × R:R mín = 27 combinações)

- Média positiva no total: **24/27**; positiva nos DOIS anos: **21/27**; média varia de -0.12R a +0.35R.

### 3c. Monte Carlo / bootstrap

- IC 95% da média (sorteando trades): **[+0.01R ; +0.70R]**, chance da média ser ≤ 0: 2.3%.
- IC 95% em blocos de mês (24 meses): [+0.03R ; +0.67R], chance ≤ 0: 1.8%.
- Só 1º ano: IC [-0.12 ; +0.86]R; só 2º ano: [-0.13 ; +0.84]R.
- Custo pior: média com spread ×1,5 = +0.31R, ×2 = +0.26R, ×3 = +0.18R; se cada trade perdesse mais 0,1R: +0.25R.
- Concentração: os 5 melhores trades respondem por 58% do lucro total; sem eles a média cai para +0.15R.
- Perdas seguidas (acerto de só 39%): em ~56 trades (≈1 ano) a pior sequência de perdas é tipicamente 6 (mediana), 10 (percentil 90) e 15 (percentil 99). Chance de ≥ 8 perdas seguidas em 1 ano: 32%.
- Maior queda acumulada em 1 ano (em R): mediana 8.3R, percentil 90 14.1R, percentil 99 21.0R; chance de, em algum momento do ano, estar ≥ 5R abaixo do pico: 92%. (A pausa da produção é de −5R dentro de UM mês, bem mais rara; aqui a queda é medida do pico em qualquer janela. Perder 5–10R seguidos faz parte do normal desta estratégia.)

### 3d. Controle (placebo): entrar em candles aleatórios

Mesmas regras de stop, alvo (próxima zona, ≥ 2R) e tendência do diário, mas em candles sorteados SEM varrida (300 sorteios, ~163 trades cada). Média do placebo: **-0.14R** (faixa 5–95%: -0.34 a +0.07R; melhor sorteio +0.18R). Chance de um sorteio aleatório igualar ou passar a Varrida (+0.35R): **0.0%**. Isto mede se a varrida em si traz algo além de 'tendência + stop curto + alvo na próxima zona'.

## 4. Nível "MUITO ALTA"

Filtros definidos **antes** de olhar resultados (commit de pré-registro): T2 = zona com 2+ toques; DISP = candle de varrida forte (corpo ≥ 0,8 ATR, fecha na ponta); PD = Premium/Discount a favor; SESS = candle que fecha 05h/09h/13h NY (Londres+NY); RR3 = alvo ≥ 3R. "Sem notícia de alto impacto" **não foi testado**: o feed gratuito só tem a semana atual, sem histórico. **10 combinações testadas** (5 simples, 4 duplas, 1 tripla). Universo: EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, USDCAD, EURCHF. Regra: ≥ 30 trades e média melhor que a Varrida base (+0.36R no 1º ano / +0.34R no 2º) nos DOIS anos. `p` = chance de uma amostra sorteada da base ter média igual ou melhor só por sorte (corrigido ×10 pelos testes).

| Filtro | Trades | Acerto | Média | 1º ano (n) | 2º ano (n) | p 1º | p 2º (ajustado ×10) | Passa? | Mesmo filtro nos 15 extras (n; média; 1º/2º ano) |
|---|---|---|---|---|---|---|---|---|---|
| T2 | 80 | 41% | +0.41R | +0.45R (45) | +0.35R (35) | 0.27 | 0.47 (1.00) | **SIM** | 229; -0.14R; -0.01/-0.28R |
| DISP | 1 | 0% | -1.06R | -1.06R (1) | +0.00R (0) | 0.58 | 1.00 (1.00) | não | 7; -0.61R; -0.28/-1.05R |
| PD | 70 | 43% | +0.40R | +0.31R (38) | +0.50R (32) | 0.59 | 0.20 (1.00) | não | 155; +0.03R; +0.25/-0.20R |
| SESS | 78 | 46% | +0.61R | +0.68R (41) | +0.54R (37) | 0.03 | 0.12 (1.00) | **SIM** | 147; -0.01R; -0.02/+0.01R |
| RR3 | 34 | 21% | -0.03R | +0.11R (19) | -0.22R (15) | 0.74 | 0.93 (1.00) | não | 96; -0.26R; -0.24/-0.28R |
| T2+PD | 55 | 46% | +0.48R | +0.52R (31) | +0.43R (24) | 0.26 | 0.36 (1.00) | **SIM** | 137; -0.03R; +0.25/-0.35R |
| DISP+PD | 0 | – | – | – | – | – | – | não | – |
| PD+SESS | 48 | 50% | +0.64R | +0.64R (25) | +0.64R (23) | 0.17 | 0.14 (1.00) | **SIM** | 67; +0.36R; +0.50/+0.23R ✅ |
| T2+DISP | 1 | 0% | -1.06R | -1.06R (1) | +0.00R (0) | 0.58 | 1.00 (1.00) | não | 5; -1.04R; -1.04/-1.05R |
| T2+DISP+PD | 0 | – | – | – | – | – | – | não | – |

Base (sem filtro): 112 trades, +0.35R (1º ano +0.36R, 2º ano +0.34R). Base nos 15 extras: 280 trades, -0.16R (-0.07/-0.25R).

- **4 de 10** combinações cumprem a regra pedida. Cuidado: cortar trades ao acaso já bate a base nos dois anos em ~25% dos casos (0,5 × 0,5), ou seja, **~2,5 combinações passariam só por sorte**.
- `p` = chance de uma amostra do mesmo tamanho, sorteada da própria Varrida base, ter média igual ou melhor. Valores > 0,10 não distinguem o filtro de sorte; depois de corrigir pelos 10 testes, nenhum chega perto de significativo.
- A última coluna é um teste extra (fora do pré-registro): os mesmos filtros em pares que NÃO foram usados para escolhê-los. Se o filtro fosse real, deveria melhorar a base lá também (✅ = positivo nos 2 anos, n ≥ 30 e melhor que a base dos extras).

**PD+SESS** — nos 15 extras: 67 trades, +0.36R, IC 95% [-0.06; +0.79]R, chance de sorte (sorteio da base dos extras) 0.2%. Nos 22 pares juntos: 115 trades, +0.48R, IC 95% [+0.16; +0.81]R (este último inclui os dados usados na escolha, é otimista).

## Como reproduzir

```
python -m venv .venv && .venv/bin/pip install vectorbt requests pandas numpy
.venv/bin/python src/vectorbt_research.py
```
O vectorbt é usado só aqui; ele não está no `requirements.txt` de produção.

