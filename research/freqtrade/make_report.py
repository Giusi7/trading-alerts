"""Monta results/research_freqtrade.md e .json a partir dos resultados.
Uso: python make_report.py <outdir> <results_dir>"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

NAMES = {
    "s001": "Strategy001 (EMA20×EMA50 + Heikin-Ashi)", "s002": "Strategy002 (RSI+estocástico+Bollinger+martelo)",
    "s003": "Strategy003 (RSI+Fisher+MFI+EMAs)", "s004": "Strategy004 (ADX/CCI/estocásticos)",
    "hlhb": "hlhb (RSI50+EMA5/10+ADX)", "supertrend": "Supertrend ×3", "bandtastic": "Bandtastic (Bollinger 1σ)",
    "trendobv": "TrendFollowing (EMA20+OBV)", "volsys": "VolatilitySystem (salto > 2 ATR)",
    "turtle55": "Turtle 55 dias", "macd200": "MACD + EMA200", "rsirev": "RSI reversão (>30, acima EMA200)",
    "squeeze": "Squeeze (Bollinger/Keltner)",
}
GATE_TXT = {"media_pos_total_e_anos": "média>0 total e 2 anos", "n_grande": "n grande",
            "melhor_que_donchian": "melhor que o Donchian", "ic_corrigido_acima_de_zero": "IC corrigido > 0",
            "custo_duro_pos": "custo 0,30% > 0", "controle_aleatorio": "controle aleatório"}


def f(x, p=2):
    return "–" if x is None else f"{x:+.{p}f}R"


def main() -> None:
    out, res = Path(sys.argv[1]), Path(sys.argv[2])
    an = json.loads((out / "analysis.json").read_text())
    sa = json.loads((out / "sanity.json").read_text())
    bias = json.loads((out / "bias.json").read_text())
    grid = an["grid"]
    bench = an["benchmark"]
    b_both = bench["modo_freqtrade_entrada_abre_seguinte|both"]
    b_long = bench["modo_freqtrade_entrada_abre_seguinte|long"]
    b_short = bench["modo_freqtrade_entrada_abre_seguinte|short"]
    uni = an["universo"]

    # conferência Freqtrade × numpy no lado COMPRA, por estratégia
    ftc = {}
    for k, v in grid.items():
        name, var = k.split("|")
        p = out / f"ft_{name}_{var}.csv"
        if not p.exists():
            continue
        t = pd.read_csv(p)
        if t.empty:
            continue
        r = (t["r0"] - common.COST_BASE * t["cost_frac"]).to_numpy()
        ftc[k] = {"n_ft": int(len(t)), "avg_ft": float(r.mean()), "n_np": v["compra"]["c15"]["n"], "avg_np": v["compra"]["c15"]["avg"]}

    md = []
    A = md.append
    A("# Pesquisa com Freqtrade — cripto 4h (laboratório de backtest)")
    A("")
    A(f"Dados: Yahoo 1h → 4h (mesma função do projeto), {an['n_assets']} criptos da Kraken (as 62 do WATCHLIST que existem lá), "
      f"2024-12 → 2026-11. 1º ano = treino, 2º ano = prova (divisão em {an['split'][:10]}). Custos de ida e volta 0,15 % (projeto) e 0,30 % (duro). "
      "1 trade por vez por moeda.")
    A("")
    A("> **Só pesquisa em histórico. Não é garantia de lucro.** Nada daqui foi para o scanner, o WATCHLIST, o risco ou os workflows. "
      "Não foi rodado bot, dry-run contínuo nem nenhuma operação.")
    A("")
    A("## Resumo")
    A("")
    A(f"- **Sanidade:** o Donchian do projeto foi reproduzido. Código do projeto nos meus dados (64 criptos): **{sa['projeto_64moedas|todos']['n']} trades, "
      f"acerto {sa['projeto_64moedas|todos']['win']:.0f}%, média {f(sa['projeto_64moedas|todos']['avg'],3)}** (1º ano {f(sa['projeto_64moedas|todos']['avg1'])}, 2º ano {f(sa['projeto_64moedas|todos']['avg2'])}); "
      "o JSON do projeto diz n=2306, 39%, +0.11R (janela de dados 11 dias diferente). O Freqtrade só entra com **compra**; nesse lado ele bate com o meu simulador numpy "
      f"em **{sa['freqtrade_vs_np']['em_comum']} de {sa['freqtrade_vs_np']['trades_ft']}** trades, com o mesmo R em {sa['freqtrade_vs_np']['r_identico_pct']:.1f}% deles.")
    A(f"- **Descoberta importante (não veio do Freqtrade):** o +0,10R do Donchian vem **todo do lado VENDA** ({sa['projeto_64moedas|venda']['n']} trades, {f(sa['projeto_64moedas|venda']['avg'])}). "
      f"O lado COMPRA dá **{f(sa['projeto_64moedas|compra']['avg'])}** ({sa['projeto_64moedas|compra']['n']} trades; 1º ano {f(sa['projeto_64moedas|compra']['avg1'])}, 2º ano {f(sa['projeto_64moedas|compra']['avg2'])}). "
      f"Contexto: neste período {uni['moedas_que_cairam']} das {uni['total']} criptos caíram (mediana {uni['queda_mediana_pct']:.0f}%; BTC {uni['btc_pct']:.0f}%). Vender rompimentos para baixo funcionou num mercado que só caiu — um único regime.")
    ci = b_both["ci"]
    A(f"- **A vantagem do Donchian é menos firme do que parecia:** no modo Freqtrade (62 moedas, entrada no abrir seguinte) a média é {f(b_both['c15']['avg'],3)} (n={b_both['c15']['n']}), "
      f"mas o IC 95% sorteando **meses inteiros** é [{ci[0]:+.2f}; {ci[1]:+.2f}]R — **inclui zero** (chance de média ≤ 0: {ci[2]*100:.0f}%). "
      f"Contra entradas aleatórias a favor do diário (mesma moldura) ele ganha: placebo {f(an['placebo_donchian']['mean'],3)}, chance de igualar {an['placebo_donchian']['p']*100:.1f}%. "
      "Ou seja: tem algo além de 'stop curto + tendência', mas pequeno, e 2 anos de um regime só não separam vantagem de sorte.")
    A(f"- **Viés de futuro:** o `lookahead-analysis` do Freqtrade (20 sinais) e o `recursive-analysis` **não acharam viés** no Donchian em versão Freqtrade; "
      f"um teste independente no código do projeto (recalcular com dados cortados, {bias['teste_independente_no_codigo_do_projeto']['candles_conferidos']} candles) deu "
      f"{bias['teste_independente_no_codigo_do_projeto']['diferencas']} diferenças. O +0,10R **não depende de enxergar o futuro**.")
    n_apr = an["n_aprovadas"]
    best = sorted(grid.items(), key=lambda kv: -(kv[1]["combinado"]["c15"]["avg"] or -9))
    A(f"- **Estratégias públicas/clássicas:** **{n_apr} de 26 aprovadas** (13 estratégias × 2 variantes, nada otimizado). "
      "Nenhuma passa no intervalo de confiança corrigido pelos 26 testes. As que mais se aproximam (s004 com diário, Turtle 55d, RSI reversão) "
      "têm IC largo, amostra pequena ou são do mesmo tipo do Donchian — ficam como **candidatas a observar**, não aprovadas.")
    A("- **Freqtrade:** **descartar o Freqtrade** como ferramenta do projeto. Ele reproduziu o que o projeto já calcula e confirmou ausência de viés (útil, mas replicável em 20 linhas), "
      "não vende a descoberto aqui (e o jeito de contornar, o 'espelho' 1/preço, **superestima** a venda: "
      f"{f(sa['freqtrade_espelho|venda']['avg'])} contra {f(sa['np_modo_freqtrade|venda']['avg'])} da venda de verdade), e é muito mais lento (minutos a dezenas de minutos por estratégia, contra segundos no simulador). "
      "Nenhuma decisão mudou por causa dele; as informações úteis (lado venda, IC por meses, regime) vieram do próprio simulador.")
    A("")
    A("## 1. Sanidade: reproduzir o Donchian")
    A("")
    A("| Fonte | Trades | Acerto | Média | 1º ano | 2º ano |")
    A("|---|---|---|---|---|---|")

    def row(label, d):
        A(f"| {label} | {d['n']} | {d['win']:.0f}% | {f(d['avg'],3)} | {f(d['avg1'],3)} | {f(d['avg2'],3)} |")

    A("| JSON do projeto (citado pelo gerente, dados até 18/11) | 2306 | 39% | +0.110R | – | – |")
    row("Código do projeto nos meus dados, 64 criptos — compra+venda", sa["projeto_64moedas|todos"])
    row("&nbsp;&nbsp;só compra", sa["projeto_64moedas|compra"])
    row("&nbsp;&nbsp;só venda", sa["projeto_64moedas|venda"])
    row("Código do projeto, só as 62 da Kraken — compra+venda", sa["projeto_62moedas|todos"])
    row("Simulador numpy, regra do projeto (entrada no fechamento), 62 — compra+venda", sa["np_regra_projeto|todos"])
    row("&nbsp;&nbsp;só compra", sa["np_regra_projeto|compra"])
    row("&nbsp;&nbsp;só venda", sa["np_regra_projeto|venda"])
    row("Simulador numpy, modo Freqtrade (entrada no abrir seguinte), 62 — compra+venda", sa["np_modo_freqtrade|todos"])
    row("&nbsp;&nbsp;só compra", sa["np_modo_freqtrade|compra"])
    row("&nbsp;&nbsp;só venda", sa["np_modo_freqtrade|venda"])
    row("**Freqtrade, só compra**", sa["freqtrade|compra"])
    row("Freqtrade com o 'espelho' (preço invertido) — venda aproximada ⚠ enviesada", sa["freqtrade_espelho|venda"])
    A("")
    fv = sa["freqtrade_vs_np"]
    A("Como ler e diferenças com franqueza:")
    A(f"- O simulador numpy na regra do projeto bate com o código do projeto ({sa['np_regra_projeto|todos']['n']} × {sa['projeto_62moedas|todos']['n']} trades; {f(sa['np_regra_projeto|todos']['avg'],3)} × {f(sa['projeto_62moedas|todos']['avg'],3)}): as poucas diferenças vêm de detalhes de ordem do 'um trade por vez'.")
    A(f"- Freqtrade × numpy (mesmas regras, lado compra): {fv['em_comum']} trades em comum de {fv['trades_ft']} (Freqtrade) e {fv['trades_np']} (numpy); R idêntico (±0,002) em {fv['r_identico_pct']:.1f}%. "
      "As exceções são casos raros: um candle em que stop e alvo caem juntos (o Freqtrade pegou o alvo, o projeto conta perda) e saídas por tempo (o Freqtrade sai na abertura do candle seguinte, o projeto no fechamento do último).")
    A("- Entrada: o projeto entra no **fechamento do candle do sinal**, o Freqtrade no **abrir do candle seguinte**. Em cripto 24h dá quase o mesmo preço; o efeito na média do livro completo é pequeno "
      f"({f(sa['np_regra_projeto|todos']['avg'],3)} contra {f(sa['np_modo_freqtrade|todos']['avg'],3)}).")
    A("- Custos: Freqtrade rodou com fee 0 e o custo (0,15 % / 0,30 % de ida e volta sobre o preço de entrada, dividido pelo risco) foi descontado depois, como no projeto — a diferença só seria sensível se o stop mudasse com o custo, o que não ocorre.")
    A("- **Limitação central:** o Freqtrade com a Kraken (a única exchange liberada aqui) não vende a descoberto. Como o edge do Donchian está na venda, ele só consegue reproduzir a COMPRA (n=695, "
      f"{f(sa['freqtrade|compra']['avg'],3)}; 1º ano {f(sa['freqtrade|compra']['avg1'],3)}, 2º ano {f(sa['freqtrade|compra']['avg2'],3)}), que é o lado **sem** vantagem. "
      "O 'espelho' (rodar a compra no preço 1/p) não serve: converte o alvo e o stop de forma assimétrica e dá +0,26R para uma venda que vale +0,15R. "
      "Por isso o lado VENDA e o livro combinado foram calculados com o simulador numpy, **que foi validado contra o Freqtrade** no lado compra.")
    A("")
    A("## 2. Detector de viés de futuro")
    A("")
    A("| Teste | Resultado |")
    A("|---|---|")
    la = bias["freqtrade_lookahead_analysis"]
    A(f"| Freqtrade `lookahead-analysis` (Donchian compra+diário; {la['pares']}; {la['janela']}) | **sem viés**: {la['sinais_conferidos']} sinais conferidos, 0 de entrada, 0 de saída, 0 indicadores |")
    ra = bias["freqtrade_recursive_analysis"]
    A(f"| Freqtrade `recursive-analysis` ({ra['pares']}; aquecimento {ra['startup_candles']}) | **sem viés**: só o ATR muda ({', '.join(ra['atr_variacao_pct'])}), sinais e tendência diária não |")
    bi = bias["teste_independente_no_codigo_do_projeto"]
    A(f"| Teste independente no código do projeto (`models.donchian_idea` com dados cortados em cada candle) | **{bi['diferencas']} diferenças** em {bi['candles_conferidos']} candles de 10 moedas |")
    A("")
    A("Ressalva: o `lookahead-analysis` testa a versão Freqtrade (a mesma regra, reescrita); o teste independente cobre o código real do projeto. O diário usa só dias fechados com defasagem de 2 dias (conservador).")
    A("")
    A("## 3. Estratégias públicas e clássicas (pré-registro commitado antes dos resultados)")
    A("")
    A("**Testes: 13 estratégias × 2 variantes (A = sinal puro, B = só a favor do diário) = 26 combinações; nenhuma otimizada, parâmetros dos arquivos originais; moldura de saída igual para todas (stop 2 ATR, alvo 2R, 90 candles).** "
      "Cada uma avaliada em compra+venda (a venda = as mesmas regras no preço invertido, diário 'down'), como o Donchian do projeto. O Freqtrade rodou o lado compra de "+str(len(ftc))+"/26; o resto (e a venda) é o numpy validado.")
    A("")
    A("Regras de aprovação (todas): média > 0 no total e nos 2 anos (custo 0,15 %), n ≥ 300 (≥ 100 por ano), média > Donchian do mesmo framework "
      f"({f(b_both['c15']['avg'],3)}), IC por blocos de mês com nível 99,8 % (Bonferroni 26) acima de zero, custo 0,30 % > 0, e controle aleatório p ≤ 0,0019.")
    A("")
    A(f"Referência — **Donchian compra+venda no mesmo framework**: n={b_both['c15']['n']}, {f(b_both['c15']['avg'],3)}, 1º ano {f(b_both['c15']['avg1'],3)}, 2º ano {f(b_both['c15']['avg2'],3)}, custo 0,30 %: {f(b_both['c30']['avg'],3)}, "
      f"IC 95% [{ci[0]:+.2f}; {ci[1]:+.2f}]R. Lado compra {f(b_long['c15']['avg'],3)} (n={b_long['c15']['n']}), lado venda {f(b_short['c15']['avg'],3)} (n={b_short['c15']['n']}).")
    A("")
    A("| Estratégia | Var. | Trades | Acerto | Média | 1º ano | 2º ano | Custo 0,30% | IC 95% | IC 99,8% (corrigido) | Compra / Venda | Reprovada em |")
    A("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for k, v in sorted(grid.items(), key=lambda kv: -(kv[1]["combinado"]["c15"]["avg"] or -9)):
        name, var = k.split("|")
        c, c3 = v["combinado"]["c15"], v["combinado"]["c30"]
        i95, i99 = v["combinado"]["ci95"], v["combinado"]["ci_level"]
        fails = [GATE_TXT[g] for g, ok in v["gates"].items() if not ok]
        w = f"{c['win']:.0f}%" if c["win"] is not None else "–"
        ci95 = "–" if i95[0] is None else f"[{i95[0]:+.2f}; {i95[1]:+.2f}]"
        ci99 = "–" if i99[0] is None else f"[{i99[0]:+.2f}; {i99[1]:+.2f}]"
        A(f"| {NAMES[name]} | {'diário' if var == 'daily' else 'puro'} | {c['n']} | {w} | {f(c['avg'],3)} | {f(c['avg1'],2)} | {f(c['avg2'],2)} | {f(c3['avg'],2)} | {ci95} | {ci99} | "
          f"{f(v['compra']['c15']['avg'],2)} / {f(v['venda']['c15']['avg'],2)} | {', '.join(fails) or '**nenhuma**'} |")
    A("")
    A("Leituras:")
    A("- **Nenhuma** aprovada. A maioria nem tem média positiva nos dois anos.")
    n_sv = sum((v["venda"]["c15"]["avg"] or -9) > (v["compra"]["c15"]["avg"] or -9) for v in grid.values())
    A(f"- Em **{n_sv} das {len(grid)}** combinações o lado venda é melhor que o lado compra — o mesmo padrão do Donchian, provável consequência do regime (mercado que só caiu).")
    A("- Candidatas a observar (passam em tudo, menos no IC corrigido): "
      + "; ".join(f"**{NAMES[k.split('|')[0]]}** ({'diário' if k.endswith('daily') else 'puro'}): n={v['combinado']['c15']['n']}, {f(v['combinado']['c15']['avg'],2)}, IC 95% [{v['combinado']['ci95'][0]:+.2f}; {v['combinado']['ci95'][1]:+.2f}]"
                  + (", controle aleatório p" + ("<0,0005" if v['placebo']['p'] == 0 else f"={v['placebo']['p']:.3f}") if 'placebo' in v else "")
                  for k, v in grid.items() if all(ok for g, ok in v['gates'].items() if g != 'ic_corrigido_acima_de_zero')) + ".")
    A("  Com 26 testes é de se esperar que alguns passem a régua não-corrigida só por sorte; o s004 em particular tem n=319 (a régua é 300) e 79 % de vendas. **Não incluir.**")
    A("")
    A("### Conferência Freqtrade × numpy no lado compra")
    A("")
    A("| Estratégia / variante | Freqtrade: trades / média | numpy: trades / média |")
    A("|---|---|---|")
    for k, v in ftc.items():
        name, var = k.split("|")
        A(f"| {NAMES[name]} ({'diário' if var == 'daily' else 'puro'}) | {v['n_ft']} / {f(v['avg_ft'],3)} | {v['n_np']} / {f(v['avg_np'],3)} |")
    miss = [k for k in grid if k not in ftc]
    if miss:
        A("")
        A("Não terminaram no Freqtrade (backtest lento demais com muitos trades): " + ", ".join(miss) + " — para essas só vale o numpy.")
    A("")
    A("## 4. Controle aleatório")
    A("")
    pdn = an["placebo_donchian"]
    A(f"Entradas em candles sorteados (a favor do diário, lado conforme a proporção do livro, mesmo nº de trades por moeda, 2 000 sorteios, mesma moldura). Donchian: placebo médio {f(pdn['mean'],3)} (faixa 5–95%: {f(pdn['p05'],2)} a {f(pdn['p95'],2)}), chance de igualar o Donchian {pdn['p']*100:.1f}%. "
      "O placebo ser levemente positivo mostra que a moldura (stop 2 ATR / alvo 2R) a favor da tendência não é neutra num mercado em queda.")
    A("")
    A("## 5. Hyperopt")
    A("")
    A("Não usado. É o caminho mais fácil de se enganar: com milhares de combinações de parâmetros em 2 anos de um só regime, o melhor resultado é quase sempre ajuste ao passado. Só valeria com walk-forward pré-registrado e contando cada combinação como teste múltiplo.")
    A("")
    A("## 6. Ressalvas honestas")
    A("")
    A("- Dados gratuitos do Yahoo (sem bid/ask, sem profundidade); o custo (0,15 % / 0,30 %) é suposição, e em altcoins pequenas o spread real e o slippage podem ser piores.")
    A("- **Um só regime**: 2 anos em que 56 de 62 criptos caíram. Toda vantagem de venda pode desaparecer (ou virar prejuízo) num mercado de alta.")
    A("- A Kraken lista as moedas, mas as vendas a descoberto simuladas pressupõem futuros/margem (funding e liquidação não foram modelados).")
    A("- Os trades de um mesmo mês são correlacionados (cripto se move em bloco): o IC por blocos de mês é bem mais largo que o ingênuo — e é o honesto.")
    A("- 62 moedas; THETA e IOTA do projeto não existem na Kraken (Freqtrade), por isso os números do Freqtrade/numpy usam 62.")
    A("- O pré-registro foi commitado antes dos resultados; uma **emenda** (livro compra+venda) foi commitada depois de olhar só o Donchian e **depois de iniciar** (mas antes de abrir) a rodada das 26 estratégias — ver `research/freqtrade/PREREGISTRO.md`.")
    A("- Resultados de 'qualidade de dados' (buracos, candles planos, extremos) no JSON: nenhum duplicado; no máximo 8 buracos curtos por moeda; "
      f"{sum(x['extremos_8atr'] for x in an['qualidade'])} candles > 8 ATR em {an['n_assets']} moedas (movimentos reais de cripto, não erro de dado).")
    A("")
    A("## 7. Recomendação")
    A("")
    A("- **Estratégias novas: não incluir nenhuma.** Nada passou; nada é melhor do que o Donchian de forma estatisticamente distinguível.")
    A("- **Freqtrade: descartar.** Não adiciona ao `requirements.txt`; os scripts ficam em `research/freqtrade/` só como registro reproduzível.")
    A("- **Decisão que o gerente pode querer tomar (informação, não mudança):** nos números do próprio projeto o Donchian de **COMPRA** tem média negativa "
      f"({f(sa['projeto_64moedas|compra']['avg'])}, 1º ano {f(sa['projeto_64moedas|compra']['avg1'])}, 2º ano {f(sa['projeto_64moedas|compra']['avg2'])}); "
      "o que sustenta o modelo é a VENDA. Vale decidir se os alertas de compra do Donchian continuam, e se a nota de confiança deve separar os dois lados. "
      "E lembrar que o IC por meses do conjunto inclui zero.")
    A("")
    A("## Como reproduzir")
    A("")
    A("```")
    A("python -m venv .venv && .venv/bin/pip install freqtrade requests pandas numpy")
    A("# (o TA-Lib já vem como wheel no pip; se o certificado do proxy falhar, acrescente o CA ao certifi do venv)")
    A("U=ft/user_data; D=$U/data/kraken")
    A(".venv/bin/python research/freqtrade/prepare_data.py $U            # baixa 1h do Yahoo → 4h/1d feather")
    A(".venv/bin/python research/freqtrade/fix_tiny_prices.py $D          # SHIB/BONK ×1e6")
    A(".venv/bin/python research/freqtrade/make_mirror.py $D $U/data_inv/kraken   # só para mostrar o viés do espelho")
    A(".venv/bin/python research/freqtrade/make_config.py $D ft/config.json")
    A(".venv/bin/python research/freqtrade/reference_project.py $D out    # Donchian do projeto")
    A("FT_BIN=.venv/bin/freqtrade .venv/bin/python research/freqtrade/run_grid.py ft out 3   # Freqtrade, 26 backtests")
    A(".venv/bin/python research/freqtrade/analysis.py $D out out/analysis.json")
    A(".venv/bin/python research/freqtrade/sanity.py $D out out/sanity.json")
    A("research/freqtrade/run_bias.sh ft .venv/bin/freqtrade ; .venv/bin/python research/freqtrade/bias_project.py $D")
    A(".venv/bin/python research/freqtrade/make_report.py out results")
    A("```")
    A("O Freqtrade usa a exchange `kraken` só para ter mercados; o config é dry-run, sem chaves. O `ccxt` do Freqtrade precisa confiar no CA do proxy do ambiente.")
    (res / "research_freqtrade.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    (res / "research_freqtrade.json").write_text(json.dumps({"analise": an, "sanidade": sa, "vies": bias, "freqtrade_vs_numpy_compra": ftc},
                                                           indent=1, ensure_ascii=False), encoding="utf-8")
    print("ok", len(md), "linhas")


if __name__ == "__main__":
    main()
