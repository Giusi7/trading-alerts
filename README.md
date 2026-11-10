# Trading Alertas

Sistema pessoal de alertas para **paper trading** (conta demo).
Estilo: Price Action / SMC (zonas de liquidez, suporte/resistência,
rompimento com fechamento de candle 4h, FVG).

> ⚠️ Ferramenta de apoio à decisão. **Não opera sozinha e não garante lucro.**
> Sempre confira o gráfico antes de qualquer entrada.

## Fases
1. ✅ Carteiro de e-mail (`src/mailer.py`, workflow "Enviar e-mail")
2. 🔧 Scanner da estratégia + backtest (`src/strategy.py`, workflow "Backtest")
3. ⏳ Despertador automático (de hora em hora, 06:00–00:30 Suíça)
4. ⏳ Briefing de notícias 08:30 (tarefa agendada do Claude)
5. ⏳ Uso em paper trading e ajustes

## Segredos necessários (GitHub → Settings → Secrets and variables → Actions)
| Nome | Valor |
|---|---|
| `GMAIL_ADDRESS` | o Gmail de alertas |
| `GMAIL_APP_PASSWORD` | senha de app de 16 letras do Google |

Nunca coloque senhas no código nem no chat.
