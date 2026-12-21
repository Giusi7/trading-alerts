# Trading Alertas

Sistema pessoal de alertas para **paper trading** (conta demo).
Estilo: Price Action / SMC (zonas de liquidez, suporte/resistência,
rompimento com fechamento de candle 4h, FVG).

> ⚠️ Ferramenta de apoio à decisão. **Não opera sozinha e não garante lucro.**
> Sempre confira o gráfico antes de qualquer entrada.

## Fases
1. ✅ Carteiro de e-mail (`src/mailer.py`, workflow "Enviar e-mail")
2. ✅ Pesquisa: 12 variações testadas (treino 1º ano / prova 2º ano, custos reais).
   Aprovados: **Varrida de liquidez** (forex e ações Europa) e **Donchian 20 dias** (cripto) — ver `src/model_stats.json`
3. ✅ Scanner automático de hora em hora (`src/scanner.py`, workflow "Scanner"),
   bloqueio 00:30–06:00 Suíça, memória no branch `estado`. Gatilho principal: cron-job.org às :05;
   extra às 13:25 e 17:25 (seg–sex) para as ações Europa não chegarem 1h atrasadas.
4. ✅ Briefing de notícias ~08:11 dias úteis (tarefa agendada do Claude)
5. ⏳ Uso em paper trading e ajustes

## Gestão dos sinais (`src/portfolio.py`)
Qualidade antes de quantidade. Saldo da conta demo: 2000 CHF (`BALANCE_CHF` em `src/config.py`).
- **Só modelos aprovados no backtest:** Varrida de liquidez (forex e ações Europa) = ALTA, risco sugerido 5% (era 2% até 17/12/2026, pedido do usuário);
  Donchian em cripto = MÉDIA, risco 0,5%. FVG, Varrida ampla e confiança BAIXA não alertam mais.
- **Cripto ALTA (dez/2026):** Donchian de VENDA com preço não esticado (≤ 2,5 ATR da EMA20) = ALTA,
  risco 2% (`src/crypto_alta_research.py`: +0,44R treino / +0,31R prova, 797 trades). Compras
  Donchian continuam MÉDIA. Sinais de cripto não ocupam as 12 vagas do mês do forex/ações.
- **Forex + ações Europa (17/12/2026, pedido do usuário):** `CRYPTO_PAUSED = True` (cripto sem sinais; religada só nas 25 depois, veja abaixo) e
  `EU_STOCKS_PAUSED = False` (ações Europa foram pausadas por engano e religadas no mesmo dia).
- **Pausa da cripto (`CRYPTO_PAUSED`):** pausada em 17/12/2026 para investigar e religada no mesmo dia (pedido do
  usuário). Investigação (`crypto_review_research.py`, branch claude/investigacao-cripto): 968 trades em 2 anos, +0.35R,
  últimos 30 dias +0.74R — mas com meses de 4–12% de acerto; só serve com risco pequeno por trade.
  **Pausada de novo em 17/12/2026** (pedido do usuário: foco só no forex por um tempo). `False` religa.
- **Passo a passo da ordem e alarme de stops (21/12/2026, pedido do usuário):** todo e-mail de sinal traz
  "📝 Como colocar no TradingView": 1) SL, 2) TP, 3) Risco CHF, 4) conferir unidades e a linha do stop, mais a
  comissão estimada (`COMMISSION_PCT = 0.01`% por lado). E quando os sinais fecham `LOSS_STREAK_ALERT = 4` stops
  seguidos chega um e-mail "⚠️ ALARME" (uma vez por sequência; só avisa, não para nada).
- **Cripto só nas 25 principais, risco 5% (17/12/2026, pedido do usuário; primeiro 2%, depois 5% = 100 CHF):** `CRYPTO_PAUSED = False`,
  `CRYPTO_ONLY_MAIN = True` (as 39 criptos extras não mandam sinal) e `CRYPTO_RISK_PCT = 5.0` (igual às ações). Forex ALTA/MUITO ALTA: `FOREX_RISK_PCT = 10.0` (200 CHF, pedido do usuário em 17/12/2026).
  Pesquisa `crypto_coins_research.py` (branch claude/pesquisa-moedas-cripto): 2º ano +0.50R nas 25 vs +0.31R nas
  outras; filtrar moedas com saltos ("armadilhas") e escolher as melhores do 1º ano NÃO passaram.
- **Todas as ALTA e MUITO ALTA (16/12/2026, pedido do usuário):** `ALL_ALTA = True` em config.py — sem cota de 12
  por mês e sem limite de trades abertos/trava de moeda para ALTA. Continua: 1 trade por ativo e a pausa do mês em -5R.
- **Só ALTA e MUITO ALTA (14/12/2026, pedido do usuário):** `SEND_MEDIA = False` em config.py — nenhum sinal
  MÉDIA é enviado (nem registrado). Para religar: `SEND_MEDIA = True`.
- **Prioridade ALTA (dez/2026, pedido do usuário):** MÉDIA só é enviado quando não há nenhum trade
  ALTA aberto, e os MÉDIA não ocupam as vagas (3 cripto / 4 no total) dos sinais ALTA.
- **MUITO ALTA ⭐ (dez/2026):** Varrida em forex com a confluência PD+SESS (Premium/Discount a favor +
  candle fechado na sessão Londres/NY). `src/muito_alta_research.py`: +0,78R no 1º ano e +0,72R no 2º
  (45 trades, 53% de acerto) contra +0,29R dos outros ALTA do forex. Risco sugerido 2% (teto) e
  1 vaga extra de trade aberto, além dos limites normais.
- **64 criptos todos os dias** (dez/2026): as 39 extras não ficam mais só no fim de semana.
- **Etiqueta Alex G (dez/2026):** "📍 Zona do diário (Alex G)" nos sinais da Varrida (forex e ações Europa).
  Só informativa; liga/desliga em `ALEX_G_ZONA_DIARIO` (config.py). Teste: +0,39R na zona, ~0R fora.
- **Aviso de notícias (dez/2026):** só aparece quando há algo a fazer — esperar para entrar (notícia forte
  em até 4h) ou "SAIR ANTES" (notícia forte nos próximos 3 dias, com o trade talvez ainda aberto). Antes: listava as dos próximos
  3 dias (o trade pode ainda estar aberto). Só informativo.
- **Pausas (`PAUSED_UNTIL` em config.py):** Novartis, Nestlé e UBS (bolsa suíça SIX) em pausa até 10/05/2027 (no
  TradingView do usuário a SIX vem com atraso).
- **BNP Paribas (dez/2026):** entrou no lugar de Nestlé/UBS (Euronext, sem atraso para o usuário). Varrida em 2 anos:
  8 trades, +0.89R (1º ano +1.27R, 2º ano +0.50R) — pesquisa `eu_stocks_research.py` (branch claude/pesquisa-acoes-eu).
  ING (Amsterdã) tem atraso; a ADR de Nova York foi reprovada no teste.
- **TotalEnergies (dez/2026):** segunda substituta (Euronext Paris, sem atraso para o usuário). Varrida em 2 anos:
  10 trades, +0.70R (1º ano +0.06R, 2º ano +0.97R). Na pausa: sem sinais; trade aberto do ativo é cancelado no rastreador e não conta no mês.
- **Até 12 sinais por mês.** MÉDIA só até o 8º; depois do 12º só ALTA com R:R ≥ 1:2.5.
- **Sem apostas repetidas:** 1 trade por ativo, 1 por moeda/direção no forex (EUR/USD e AUD/USD
  comprados = mesma aposta contra o dólar), no máximo 4 abertos (3 criptos).
- **Pausa do mês** se os trades fechados somarem -5R (≈ -10% da conta). Quando a pausa começa, chega um e-mail "⏸ PAUSA DO MÊS" (uma vez).
- **Resultado real:** cada sinal é acompanhado até o stop/TP1 (regras do backtest, saída no TP1,
  custos descontados) e o 1º dia do mês seguinte chega um relatório em R e em CHF.
- **Donchian em cripto: só VENDA.** Em 2 anos (2369 trades, `results/research_freqtrade.md` na branch
  `claude/pesquisa-freqtrade`) a compra deu -0.07R e a venda +0.18R; a vantagem veio de um mercado que
  só caiu, então é um regime só. A compra do Donchian não alerta mais.
- **Aviso de fechamento:** quando um trade acompanhado bate no stop, no alvo ou no prazo, chega um
  e-mail curto com o resultado em R e em CHF.
- **Etiqueta PD+SESS (histórico; desde dez/2026 vira MUITO ALTA, ver acima):** nos sinais da Varrida em forex, o alerta diz se há a confluência
  Premium/Discount a favor + candle fechado na sessão Londres/NY. No estudo de 2 anos (48 trades) deu
  +0.64R contra +0.35R da Varrida em geral, mas ainda é hipótese (ver `results/research_vectorbt.md` na
  branch `claude/pesquisa-vectorbt`). Não muda o risco; a etiqueta fica guardada em cada trade do
  rastreador para medir com resultado real.
- **Testes:** `python tests/test_portfolio.py` (regras) e `python tests/test_scanner_smoke.py`
  (scanner inteiro com dados simulados). O workflow "Testes" roda os dois em toda mudança, e a
  regra de trabalho é: empurrar para uma branch, esperar o verde e só então levar para a `main`.

## Segredos necessários (GitHub → Settings → Secrets and variables → Actions)
| Nome | Valor |
|---|---|
| `GMAIL_ADDRESS` | o Gmail de alertas |
| `GMAIL_APP_PASSWORD` | senha de app de 16 letras do Google |

Nunca coloque senhas no código nem no chat.
