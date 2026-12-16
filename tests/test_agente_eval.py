"""Avaliação do agente com Pydantic Evals (Etapa 3)."""
import os
import sys
import time
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from dotenv import load_dotenv
from pydantic_ai import UsageLimits
from pydantic_evals import Case, Dataset
from pydantic_evals.evaluators import Evaluator, EvaluatorContext, LLMJudge
from sqlalchemy import create_engine

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.agente_conciliacao import BancoDeps, RespostaConciliacao, agente

load_dotenv()

# Guarda o histórico detalhado (SQL, tokens e custo) para a tabela final
registros_execucao: list[dict] = []

@dataclass
class ValidarConciliacao(
    Evaluator[str, RespostaConciliacao, RespostaConciliacao]
):
    def evaluate(
        self, ctx: EvaluatorContext[str, RespostaConciliacao, RespostaConciliacao]
    ) -> dict[str, bool]:
        saida = ctx.output
        esperado = ctx.expected_output
        if not esperado:
            return {}

        resultados: dict[str, bool] = {}

        # 1. Valor monetário com tolerância de R$ 0,01 (quando esperado)
        if esperado.valor_rs is not None:
            if saida.valor_rs is None:
                resultados["valor_rs_correto"] = False
            else:
                diff = abs(Decimal(str(saida.valor_rs)) - Decimal(str(esperado.valor_rs)))
                resultados["valor_rs_correto"] = diff <= Decimal("0.01")

        # 2. Contagem exata (quando esperada)
        if esperado.num_transacoes is not None:
            resultados["num_transacoes_correto"] = (
                saida.num_transacoes == esperado.num_transacoes
            )

        # 3. Confirma que rodou SQL quando deveria rodar
        if esperado.sql_usado is not None:
            resultados["executou_sql"] = bool(saida.sql_usado)

        return resultados


dataset = Dataset(
    name="avaliacao_conciliacao",
    cases=[
        Case(
            name="01_totais_gerais",
            inputs="Qual o valor total de impacto e a quantidade total de divergências?",
            expected_output=RespostaConciliacao(
                resposta_texto="O valor total de impacto é R$ 21.294,81 em 125 divergências.",
                valor_rs=Decimal("21294.81"),
                num_transacoes=125,
                sql_usado="SELECT ...",  # usado apenas para indicar que espera SQL
            ),
        ),
        Case(
            name="02_total_por_provedor",
            inputs="Qual o valor de impacto e a quantidade de divergências por provedor?",
            expected_output=RespostaConciliacao(
                resposta_texto="O valor total de impacto na PagaJá é de R$ 17.146,17 em 43 divergências " \
                "e na LiquidaPay foi R$ 4.148,64 em 82 divergências",
                valor_rs=None,
                num_transacoes=None,
                sql_usado="SELECT ...",
            ),
        ),
        Case(
            name="03_total_por_categoria",
            inputs="Qual o valor de impacto e a quantidade de divergências por categoria?",
            expected_output=RespostaConciliacao(
                resposta_texto="Por categoria: AUSENTE_NO_INTERNO teve 8 casos (R$ 4.704,20); " \
                "DUPLICIDADE teve 10 (R$ 4.693,24); " \
                "LIQUIDACAO_ATRASADA teve 11 (R$ 4.178,43); " \
                "STATUS_DIVERGENTE teve 10 (R$ 3.467,21); " \
                "AUSENTE_NO_EXTRATO teve 12 (R$ 2.545,06); " \
                "ESTORNO_NAO_REGISTRADO teve 7 (R$ 1.308,32); " \
                "VALOR_DIVERGENTE teve 9 (R$ 289,29); " \
                "e TAXA_INCORRETA teve 58 (R$ 109,06).",
                valor_rs=None,
                num_transacoes=None,
                sql_usado="SELECT ..."
            ),
        ),
        Case(
            name="04_categoria_mais_divergente",
            inputs="Qual a categoria com mais divergências em cada um dos provedores?",
            expected_output=RespostaConciliacao(
                resposta_texto="Na LiquidaPay, a categoria com mais divergências foi TAXA_INCORRETA " \
                "(58 casos, R$ 109,06). Na PagaJá, foi DUPLICIDADE (10 casos, R$ 4.693,24).",
                valor_rs=None,
                num_transacoes=None,
                sql_usado="SELECT ..."
            ),
        ),
        Case(
            name="05_impacto_por_data",
            inputs="Qual o valor de impacto e a quantidade de divergências na segunda quinzena de outubro (de 16/10 a 31/10/2026)?",
            expected_output=RespostaConciliacao(
                resposta_texto="Na segunda quinzena de outubro (16/10 a 31/10/2026), foram encontradas 70 divergências, " \
                "somando R$ 11.783,51 de impacto.",
                valor_rs=Decimal("11783.51"),
                num_transacoes=70,
                sql_usado="SELECT ..."
            ),
        ),
        Case(
            name="06_duplicidade_taxa_incorreta",
            inputs="Quantos casos de duplicidade ocorreram na LiquidaPay e quantas taxas incorretas ocorreram na PagaJá?",
            expected_output=RespostaConciliacao(
                resposta_texto="Não foram encontrados casos: ocorreram 0 duplicidades na LiquidaPay e 0 taxas incorretas na PagaJá.",
                valor_rs=None,
                num_transacoes=0,
                sql_usado="SELECT ..."
            ),
        ),
        Case(
            name="07_estorno_nao_registrado",
            inputs="Quantos casos de estorno não registrado foram encontrados?",
            expected_output=RespostaConciliacao(
                resposta_texto="Foram encontrados 7 casos de estorno não registrado (somando R$ 1.308,32 de impacto).",
                valor_rs=None,
                num_transacoes=7,
                sql_usado="SELECT ..."
            ),
        ),
        Case(
            name="08_total_por_taxa_incorreta",
            inputs="Qual o valor total de taxas incorretas por provedor?",
            expected_output=RespostaConciliacao(
                resposta_texto="Apenas a LiquidaPay teve taxas incorretas, totalizando R$ 109,06 em 58 divergências (a PagaJá teve 0).",
                valor_rs=Decimal("109.06"),
                num_transacoes=None,
                sql_usado="SELECT ..."
            ),
        ),
        Case(
            name="09_dia_mais_divergente",
            inputs="Qual foi o dia com maior quantidade de divergências?",
            expected_output=RespostaConciliacao(
                resposta_texto="O dia com maior quantidade de divergências foi 2026-10-15, com 20 ocorrências (R$ 144,12 de impacto).",
                valor_rs=None,
                num_transacoes=20,
                sql_usado="SELECT ..."
            ),
        ),
        Case(
            name="10_maior_prejuízo",
            inputs="Qual provedor deu mais prejuízo financeiro no bolso?", # Linguagem coloquial
            expected_output=RespostaConciliacao(
                resposta_texto="O provedor com maior impacto financeiro foi a PagaJá, com R$ 17.146,17 em 43 divergências.",
                valor_rs=Decimal("17146.17"),
                num_transacoes=None,
                sql_usado="SELECT ..."
            ),
        ),
    ],
    evaluators=[
        ValidarConciliacao(),
        LLMJudge(
            model="google:gemini-3.5-flash-lite",
            rubric=(
                "Compare 'output.resposta_texto' com 'expected_output.resposta_texto'. "
                "Os números principais, categorias e provedores batem com o esperado, "
                "mesmo que a redação seja diferente?"
            ),
            include_input=True,
            include_expected_output=True,
        ),
    ],
)


if __name__ == "__main__":
    url = (
        f"postgresql+psycopg2://{os.getenv('SQL_USER')}:{os.getenv('SQL_PASSWORD')}"
        f"@{os.getenv('SQL_HOST', 'localhost')}:{os.getenv('SQL_PORT', '5432')}"
        f"/{os.getenv('SQL_DB')}"
    )
    engine = create_engine(url)
    deps = BancoDeps(engine=engine)

    def perguntar_ao_agente(pergunta: str) -> RespostaConciliacao:
        deps.ultimo_sql = None
        try:
            resposta = agente.run_sync(
                pergunta,
                deps=deps,
                usage_limits=UsageLimits(request_limit=8, tool_calls_limit=5),
            )
            resposta.output.sql_usado = deps.ultimo_sql
        except Exception as e:
            registros_execucao.append(
                {
                    "pergunta": pergunta,
                    "valor_rs": None,
                    "num_transacoes": None,
                    "sql_usado": None,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "custo_usd": 0.0,
                }
            )
            time.sleep(6)
            return RespostaConciliacao(resposta_texto=f"Erro API: {e}")

        uso = resposta.usage
        registros_execucao.append(
            {
                "pergunta": pergunta,
                "valor_rs": resposta.output.valor_rs,
                "num_transacoes": resposta.output.num_transacoes,
                "sql_usado": resposta.output.sql_usado,
                "input_tokens": uso.input_tokens,
                "output_tokens": uso.output_tokens,
                "custo_usd": float(uso.cost or 0),
            }
        )
        time.sleep(6)  # evita bater no rate limit do Free Tier
        return resposta.output

    report = dataset.evaluate_sync(perguntar_ao_agente, max_concurrency=1)
    report.print(include_input=True, include_output=False)

    print("\n=== Auditoria SQL e Tokens ===")
    custo_total = sum(r["custo_usd"] for r in registros_execucao)
    for i, r in enumerate(registros_execucao, start=1):
        print(
            f"{i:02d}. in={r['input_tokens']} out={r['output_tokens']} "
            f"custo=${r['custo_usd']:.6f} | SQL: {r['sql_usado']}"
        )
    print(f"Custo total da rodada: ${custo_total:.6f}")