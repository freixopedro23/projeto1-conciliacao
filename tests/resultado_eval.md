# Resultado da avaliação do agente

Avaliação de 17/12/2026, feita depois das correções do guardrail (LIMIT na consulta principal, no máximo 100) e do avaliador.

| Item | Valor |
| --- | --- |
| Modelo | `google:gemini-3.5-flash-lite` (nível gratuito da API do Gemini) |
| Biblioteca | pydantic-ai 2.81.0, Pydantic Evals, Python 3.14 |
| Perguntas | 10, com gabarito em `gabarito/gabarito_agente.md` |
| Rodadas | 2, com o mesmo script: `python tests/test_agente_eval.py` |

**Regra do placar:**
- Uma pergunta só conta como acerto quando **todas** as conferências dela passam.
- As conferências são: valor com tolerância de R$ 0,01, contagem exata, SQL executado e os números ou termos obrigatórios no texto.
- Erro temporário da API (429 ou 5xx) é tentado de novo depois de 15, 30 e 60 segundos. Se continuar falhando, a pergunta fica fora do placar e aparece como falha de API.
- Qualquer outro erro conta como erro do agente.

## Resumo

| Rodada | Respondidas | Acertos | Falhas de API (503) | Custo da rodada | Custo médio por pergunta |
| --- | --- | --- | --- | --- | --- |
| 1 | 8 | **8/8** | 2 (casos 06 e 07) | US$ 0,007747 | US$ 0,000968 |
| 2 | 9 | **9/9** | 1 (caso 06) | US$ 0,008784 | US$ 0,000976 |
| **Total** | **17** | **17/17** | **3 de 20** | US$ 0,016531 | **US$ 0,000972** |

Nas duas rodadas, nenhuma resposta saiu errada. As 3 falhas foram do serviço do Gemini, que devolveu `503 UNAVAILABLE` ("This model is currently experiencing high demand") mesmo depois das novas tentativas. O custo é estimado pelo preço do plano pago. No nível gratuito usado aqui, foi zero.

## Rodada 1

| Caso | Pergunta | Conferências | Tokens (entrada / saída) | Custo (US$) |
| --- | --- | --- | --- | --- |
| 01 | Qual o valor total de impacto e a quantidade total de divergências? | ✔✔✔ | 1.176 / 170 | 0,000778 |
| 02 | Qual o valor de impacto e a quantidade de divergências por provedor? | ✔✔ | 1.217 / 240 | 0,000965 |
| 03 | Qual o valor de impacto e a quantidade de divergências por categoria? | ✔✔ | 1.354 / 430 | 0,001481 |
| 04 | Qual a categoria com mais divergências em cada um dos provedores? | ✔✔✔ | 1.250 / 296 | 0,001115 |
| 05 | Qual o valor de impacto e a quantidade de divergências na segunda quinzena de outubro (de 16/10 a 31/10/2026)? | ✔✔✔ | 1.257 / 263 | 0,001035 |
| 06 | Quantos casos de duplicidade ocorreram na LiquidaPay e quantas taxas incorretas ocorreram na PagaJá? | falha de API (503) | — | — |
| 07 | Quantos casos de estorno não registrado foram encontrados? | falha de API (503) | — | — |
| 08 | Qual o valor total de taxas incorretas por provedor? | ✔✔ | 1.178 / 187 | 0,000821 |
| 09 | Qual foi o dia com maior quantidade de divergências? | ✔✔✔ | 1.162 / 143 | 0,000706 |
| 10 | Qual provedor deu mais prejuízo financeiro no bolso? | ✔✔✔ | 1.187 / 196 | 0,000846 |

## Rodada 2

| Caso | Pergunta | Conferências | Tokens (entrada / saída) | Custo (US$) |
| --- | --- | --- | --- | --- |
| 01 | Qual o valor total de impacto e a quantidade total de divergências? | ✔✔✔ | 1.177 / 170 | 0,000778 |
| 02 | Qual o valor de impacto e a quantidade de divergências por provedor? | ✔✔ | 1.223 / 239 | 0,000964 |
| 03 | Qual o valor de impacto e a quantidade de divergências por categoria? | ✔✔ | 1.343 / 418 | 0,001448 |
| 04 | Qual a categoria com mais divergências em cada um dos provedores? | ✔✔✔ | 1.231 / 263 | 0,001027 |
| 05 | Qual o valor de impacto e a quantidade de divergências na segunda quinzena de outubro (de 16/10 a 31/10/2026)? | ✔✔✔ | 1.257 / 268 | 0,001047 |
| 06 | Quantos casos de duplicidade ocorreram na LiquidaPay e quantas taxas incorretas ocorreram na PagaJá? | falha de API (503) | — | — |
| 07 | Quantos casos de estorno não registrado foram encontrados? | ✔✔ | 1.852 / 210 | 0,001081 |
| 08 | Qual o valor total de taxas incorretas por provedor? | ✔✔ | 1.185 / 193 | 0,000838 |
| 09 | Qual foi o dia com maior quantidade de divergências? | ✔✔✔ | 1.174 / 161 | 0,000755 |
| 10 | Qual provedor deu mais prejuízo financeiro no bolso? | ✔✔✔ | 1.187 / 196 | 0,000846 |

## SQL gerado pelo agente (rodada 2)

O `sql_usado` é a última consulta que a ferramenta executou de fato, e não o que o modelo diz ter rodado.

| Caso | SQL |
| --- | --- |
| 01 | `SELECT COUNT(*) AS qtd_divergencias, SUM(ABS(impacto_rs)) AS valor_total_impacto FROM divergencias LIMIT 100;` |
| 02 | `SELECT provedor, COUNT(*) AS quantidade_divergencias, SUM(ABS(impacto_rs)) AS valor_impacto_rs FROM divergencias GROUP BY provedor ORDER BY valor_impacto_rs DESC LIMIT 100` |
| 03 | `SELECT categoria, COUNT(*) AS quantidade, SUM(ABS(impacto_rs)) AS valor_impacto FROM divergencias GROUP BY categoria ORDER BY valor_impacto DESC LIMIT 100;` |
| 04 | `WITH ranked AS (SELECT provedor, categoria, COUNT(*) AS qtd, ROW_NUMBER() OVER (PARTITION BY provedor ORDER BY COUNT(*) DESC) AS rn FROM divergencias GROUP BY provedor, categoria) SELECT provedor, categoria, qtd FROM ranked WHERE rn = 1 LIMIT 100;` |
| 05 | `SELECT COUNT(*) AS quantidade_divergencias, SUM(ABS(impacto_rs)) AS valor_impacto FROM divergencias WHERE data_referencia >= '2026-10-16' AND data_referencia <= '2026-10-31' LIMIT 100` |
| 07 | `SELECT SUM(ABS(impacto_rs)) AS valor_total FROM divergencias WHERE categoria = 'ESTORNO_NAO_REGISTRADO' LIMIT 100` |
| 08 | `SELECT provedor, SUM(ABS(impacto_rs)) AS total_taxas_incorretas FROM divergencias WHERE categoria = 'TAXA_INCORRETA' GROUP BY provedor LIMIT 100` |
| 09 | `SELECT data_referencia, COUNT(*) AS quantidade_divergencias FROM divergencias GROUP BY data_referencia ORDER BY quantidade_divergencias DESC LIMIT 1;` |
| 10 | `SELECT provedor, SUM(ABS(impacto_rs)) AS total_impacto FROM divergencias GROUP BY provedor ORDER BY total_impacto DESC LIMIT 100` |

Na rodada 1, o SQL foi o mesmo, só com outros nomes de colunas.

## Observações

- **Todas as consultas obedeceram às regras:** `LIMIT` na consulta principal, `SUM(ABS(impacto_rs))` para o impacto e agregação no SQL, e não contando as linhas devolvidas.
- **Caso 04:** o agente escreveu sozinho uma CTE com `ROW_NUMBER() OVER (PARTITION BY ...)` para achar a categoria líder de cada provedor.
- **Caso 07 da rodada 2:** o `sql_usado` só tem a soma, mas a contagem (7) está certa. O agente rodou duas consultas (1.852 tokens de entrada, contra cerca de 1.200 de uma pergunta com uma consulta só), e só a última fica registrada. É um limite conhecido.
- **Tempo de resposta:** algumas perguntas levaram de 2 a 4 minutos porque estavam esperando para tentar de novo depois de um 503. Sem espera, uma pergunta leva de 7 a 15 segundos, como nos casos 01, 05, 09 e 10 da rodada 2.
