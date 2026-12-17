"""Avaliação determinística do agente com Pydantic Evals (Etapa 3)."""
import os
import re
import sys
import time
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from dotenv import load_dotenv
from pydantic_ai import UsageLimits
from pydantic_ai.exceptions import ModelHTTPError
from pydantic_evals import Case, Dataset
from pydantic_evals.evaluators import Evaluator, EvaluatorContext
from sqlalchemy import create_engine

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.agente_conciliacao import BancoDeps, RespostaConciliacao, agente, consultar_agente

load_dotenv()

MODELO_AVALIACAO = "google:gemini-3.5-flash-lite"
registros_execucao: list[dict] = []


RE_DATA = re.compile(r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}/\d{1,2}(?:/\d{4})?\b")
RE_NUMERO = re.compile(r"\d[\d.,]*\d|\d")


def _leituras_possiveis(numero: str) -> set[Decimal]:
    """Lê o número nos dois formatos: PT-BR (17.146,17) e cru/inglês (17146.17 ou 17,146.17)."""
    leituras = set()
    for convertido in (
        numero.replace(".", "").replace(",", "."),  # PT-BR
        numero.replace(",", ""),                     # cru ou inglês
    ):
        try:
            leituras.add(Decimal(convertido))
        except ArithmeticError:
            pass
    return leituras


def _contem_valor_exato(texto_modelo: str, esperado: str) -> bool:
    """True se algum número do texto, lido em PT-BR ou em formato cru, for igual ao esperado.

    As datas saem antes da busca para não virarem números (ex.: o 10 de 2026-10-15).
    Compara como número, então 4.704,2 e 4704.20 batem com 4704.20.
    """
    alvo = Decimal(esperado)
    sem_datas = RE_DATA.sub(" ", texto_modelo)
    return any(
        alvo in _leituras_possiveis(numero) for numero in RE_NUMERO.findall(sem_datas)
    )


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

        if esperado.valor_rs is not None:
            if saida.valor_rs is None:
                resultados["valor_rs_correto"] = False
            else:
                diff = abs(Decimal(str(saida.valor_rs)) - Decimal(str(esperado.valor_rs)))
                resultados["valor_rs_correto"] = diff <= Decimal("0.01")

        if esperado.num_transacoes is not None:
            resultados["num_transacoes_correto"] = (
                saida.num_transacoes == esperado.num_transacoes
            )

        if esperado.sql_usado is not None:
            resultados["executou_sql"] = bool(saida.sql_usado)

        meta = ctx.metadata or {}

        # Números exatos no texto (com normalização só no texto do modelo e sem falsos positivos)
        numeros = meta.get("numeros_texto", [])
        if numeros:
            resultados["numeros_no_texto"] = all(
                _contem_valor_exato(saida.resposta_texto, n) for n in numeros
            )

        # Termos obrigatórios (todos precisam aparecer)
        termos = meta.get("termos_texto", [])
        if termos:
            texto_upper = saida.resposta_texto.upper()
            resultados["termos_no_texto"] = all(
                t.upper() in texto_upper for t in termos
            )

        # Alternativas aceitas (basta uma aparecer, ex.: formatos de data ou acento)
        qualquer = meta.get("qualquer_texto", [])
        if qualquer:
            texto_lower = saida.resposta_texto.lower()
            resultados["formato_aceito_no_texto"] = any(
                q.lower() in texto_lower for q in qualquer
            )

        return resultados


dataset = Dataset(
    name="avaliacao_conciliacao",
    cases=[
        Case(
            name="01_totais_gerais",
            inputs="Qual o valor total de impacto e a quantidade total de divergências?",
            expected_output=RespostaConciliacao(
                resposta_texto="",
                valor_rs=Decimal("21294.81"),
                num_transacoes=125,
                sql_usado="SELECT ...",
            ),
        ),
        Case(
            name="02_total_por_provedor",
            inputs="Qual o valor de impacto e a quantidade de divergências por provedor?",
            expected_output=RespostaConciliacao(
                resposta_texto="",
                valor_rs=None,
                num_transacoes=None,
                sql_usado="SELECT ...",
            ),
            metadata={"numeros_texto": ["17146.17", "43", "4148.64", "82"]},
        ),
        Case(
            name="03_total_por_categoria",
            inputs="Qual o valor de impacto e a quantidade de divergências por categoria?",
            expected_output=RespostaConciliacao(
                resposta_texto="",
                valor_rs=None,
                num_transacoes=None,
                sql_usado="SELECT ...",
            ),
            metadata={
                "numeros_texto": [
                    "4704.20", "4693.24", "4178.43", "3467.21",
                    "2545.06", "1308.32", "289.29", "109.06",
                ]
            },
        ),
        Case(
            name="04_categoria_mais_divergente",
            inputs="Qual a categoria com mais divergências em cada um dos provedores?",
            expected_output=RespostaConciliacao(
                resposta_texto="",
                valor_rs=None,
                num_transacoes=None,
                sql_usado="SELECT ...",
            ),
            metadata={
                "termos_texto": ["TAXA_INCORRETA", "DUPLICIDADE"],
                "numeros_texto": ["58", "10"],
            },
        ),
        Case(
            name="05_impacto_por_data",
            inputs="Qual o valor de impacto e a quantidade de divergências na segunda quinzena de outubro (de 16/10 a 31/10/2026)?",
            expected_output=RespostaConciliacao(
                resposta_texto="",
                valor_rs=Decimal("11783.51"),
                num_transacoes=70,
                sql_usado="SELECT ...",
            ),
        ),
        Case(
            name="06_duplicidade_taxa_incorreta",
            inputs="Quantos casos de duplicidade ocorreram na LiquidaPay e quantas taxas incorretas ocorreram na PagaJá?",
            expected_output=RespostaConciliacao(
                resposta_texto="",
                valor_rs=None,
                num_transacoes=0,
                sql_usado="SELECT ...",
            ),
        ),
        Case(
            name="07_estorno_nao_registrado",
            inputs="Quantos casos de estorno não registrado foram encontrados?",
            expected_output=RespostaConciliacao(
                resposta_texto="",
                valor_rs=None,
                num_transacoes=7,
                sql_usado="SELECT ...",
            ),
        ),
        Case(
            name="08_total_por_taxa_incorreta",
            inputs="Qual o valor total de taxas incorretas por provedor?",
            expected_output=RespostaConciliacao(
                resposta_texto="",
                valor_rs=Decimal("109.06"),
                num_transacoes=None,
                sql_usado="SELECT ...",
            ),
        ),
        Case(
            name="09_dia_mais_divergente",
            inputs="Qual foi o dia com maior quantidade de divergências?",
            expected_output=RespostaConciliacao(
                resposta_texto="",
                valor_rs=None,
                num_transacoes=20,
                sql_usado="SELECT ...",
            ),
            metadata={"qualquer_texto": ["2026-10-15", "15/10", "15 de outubro"]},
        ),
        Case(
            name="10_maior_prejuizo",
            inputs="Qual provedor deu mais prejuízo financeiro no bolso?",
            expected_output=RespostaConciliacao(
                resposta_texto="",
                valor_rs=Decimal("17146.17"),
                num_transacoes=None,
                sql_usado="SELECT ...",
            ),
            metadata={"qualquer_texto": ["PAGAJA", "PagaJá", "Pagajá"]},
        ),
    ],
    evaluators=[ValidarConciliacao()],
)


if __name__ == "__main__":
    url = (
        f"postgresql+psycopg2://{os.getenv('SQL_USER')}:{os.getenv('SQL_PASSWORD')}"
        f"@{os.getenv('SQL_HOST', 'localhost')}:{os.getenv('SQL_PORT', '5432')}"
        f"/{os.getenv('SQL_DB')}"
    )
    engine = create_engine(url)
    deps = BancoDeps(engine=engine)

    ESPERAS_API = (15, 30, 60)  # segundos antes de cada nova tentativa
    STATUS_TEMPORARIOS = {429, 500, 502, 503, 504}

    def registrar(pergunta, saida=None, uso=None, erro=None, tipo_erro=None):
        registros_execucao.append(
            {
                "pergunta": pergunta,
                "valor_rs": saida.valor_rs if saida else None,
                "num_transacoes": saida.num_transacoes if saida else None,
                "sql_usado": saida.sql_usado if saida else None,
                "input_tokens": uso.input_tokens if uso else 0,
                "output_tokens": uso.output_tokens if uso else 0,
                "custo_usd": float(uso.cost or 0) if uso else 0.0,
                "erro": erro,
                "tipo_erro": tipo_erro,  # None, "API" ou "AGENTE"
            }
        )

    def perguntar_ao_agente(pergunta: str) -> RespostaConciliacao:
        """Erro temporário da API (429/5xx) tenta de novo e fica fora do placar.

        Qualquer outro erro (ex.: UsageLimitExceeded, saída fora do schema) é falha
        do agente: não tenta de novo e conta como erro no placar.
        """
        for tentativa in range(len(ESPERAS_API) + 1):
            try:
                saida, uso = consultar_agente(
                    pergunta,
                    deps,
                    usage_limits=UsageLimits(request_limit=8, tool_calls_limit=5),
                )
            except ModelHTTPError as e:
                if e.status_code in STATUS_TEMPORARIOS and tentativa < len(ESPERAS_API):
                    time.sleep(ESPERAS_API[tentativa])
                    continue
                registrar(pergunta, erro=str(e), tipo_erro="API")
                time.sleep(5)
                return RespostaConciliacao(resposta_texto=f"ERRO_API: {e}")
            except Exception as e:
                registrar(pergunta, erro=f"{type(e).__name__}: {e}", tipo_erro="AGENTE")
                time.sleep(5)
                return RespostaConciliacao(resposta_texto=f"ERRO_AGENTE: {type(e).__name__}: {e}")

            registrar(pergunta, saida=saida, uso=uso)
            time.sleep(5)
            return saida

    with agente.override(model=MODELO_AVALIACAO):
        report = dataset.evaluate_sync(perguntar_ao_agente, max_concurrency=1)

    report.print(include_input=True, include_output=False)

    falhas_api = sum(1 for r in registros_execucao if r["tipo_erro"] == "API")
    respondidas = len(report.cases) - falhas_api
    acertos = sum(
        1
        for c in report.cases
        if c.assertions
        and all(a.value is True for a in c.assertions.values())
        and not c.output.resposta_texto.startswith("ERRO_API:")
    )
    print(
        f"\nPlacar ({MODELO_AVALIACAO}): {acertos}/{respondidas} respondidas "
        f"({falhas_api} falha(s) de API)"
    )

    print("\n=== Detalhe das Falhas ===")
    houve_falha = False
    for c in report.cases:
        passou = (
            c.assertions
            and all(a.value is True for a in c.assertions.values())
            and not c.output.resposta_texto.startswith("ERRO_API:")
        )
        if not passou:
            houve_falha = True
            print(f"- {c.name}: {c.output.resposta_texto}")
    if not houve_falha:
        print("Nenhuma falha!")

    print("\n=== Auditoria SQL e Tokens ===")
    custo_total = sum(r["custo_usd"] for r in registros_execucao)
    for i, r in enumerate(registros_execucao, start=1):
        extra = f" | ERRO_{r['tipo_erro']}: {r['erro']}" if r["erro"] else f" | SQL: {r['sql_usado']}"
        print(
            f"{i:02d}. in={r['input_tokens']} out={r['output_tokens']} "
            f"custo=${r['custo_usd']:.6f}{extra}"
        )
    print(f"Custo total da rodada: ${custo_total:.6f}")
    if respondidas > 0:
        print(f"Custo médio por pergunta respondida: ${custo_total / respondidas:.6f}")