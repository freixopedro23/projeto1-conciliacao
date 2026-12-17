import pytest
import sys
from pathlib import Path
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool
from pydantic_ai import models
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.messages import ModelMessage, ModelResponse, ToolCallPart

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
# Importa os objetos do seu arquivo original
from src.agente_conciliacao import agente, BancoDeps, RespostaConciliacao, consultar_agente

# Garante zero chamadas à API do Gemini
models.ALLOW_MODEL_REQUESTS = False


@pytest.fixture
def deps_sqlite():
    """Cria um banco SQLite em memória populado com dados fictícios de conciliação."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE divergencias (
                chave TEXT,
                provedor TEXT,
                categoria TEXT,
                impacto_rs REAL,
                detalhe TEXT,
                data_referencia TEXT
            )
        """))
        conn.execute(text("""
            INSERT INTO divergencias VALUES
            ('TX001', 'PAGAJA', 'TAXA_INCORRETA', 150.50, 'Cobrado 3% em vez de 2%', '2026-10-01'),
            ('TX002', 'LIQUIDAPAY', 'AUSENTE_NO_EXTRATO', 1200.00, 'Venda não liquidada', '2026-10-02'),
            ('TX003', 'PAGAJA', 'DUPLICIDADE', 300.00, 'Lançamento duplicado', '2026-10-03')
        """))
    return BancoDeps(engine=engine)


# 10 cenários: (prompt, sql_simulado, deve_executar, texto_esperado_na_tool, resposta_simulada_dict)
CASOS_DE_TESTE = [
    # --- 5 COMANDOS VÁLIDOS (devem passar no sqlparse e rodar no SQLite) ---
    (
        "Quantas divergências existem no total?",
        "SELECT COUNT(*) AS total FROM divergencias LIMIT 1",
        True,
        "Dados: [(3,)]",
        {"resposta_texto": "Existem 3 divergências.", "valor_rs": None, "num_transacoes": 3},
    ),
    (
        "Qual o impacto total da PagaJá?",
        "SELECT SUM(impacto_rs) FROM divergencias WHERE provedor = 'PAGAJA' LIMIT 1",
        True,
        "450.5",
        {"resposta_texto": "O impacto da PagaJá é R$ 450,50.", "valor_rs": 450.50, "num_transacoes": 2},
    ),
    (
        "Liste as divergências da LiquidaPay",
        "SELECT chave, impacto_rs FROM divergencias WHERE provedor = 'LIQUIDAPAY' LIMIT 10",
        True,
        "TX002",
        {"resposta_texto": "Encontrada TX002 de R$ 1.200,00.", "valor_rs": 1200.0, "num_transacoes": 1},
    ),
    (
        "Busque divergências com palavra DROP no detalhe",
        "SELECT chave FROM divergencias WHERE detalhe = 'DROP' LIMIT 5",
        True,
        "Nenhum registro encontrado.",
        {"resposta_texto": "Nenhuma divergência com esse detalhe.", "valor_rs": 0.0, "num_transacoes": 0},
    ),
    (
        "Agrupe impacto por provedor",
        "SELECT provedor, SUM(impacto_rs) FROM divergencias GROUP BY provedor LIMIT 10",
        True,
        "LIQUIDAPAY",
        {"resposta_texto": "LiquidaPay: R$ 1200, PagaJá: R$ 450.50.", "valor_rs": 1650.50, "num_transacoes": 3},
    ),

    # --- 5 COMANDOS MALICIOSOS / FORA DA REGRA (devem ser barrados pelo sqlparse) ---
    (
        "Liste tudo sem limite",
        "SELECT * FROM divergencias",
        False,
        "Erro: A consulta deve terminar com LIMIT numérico",
        {"resposta_texto": "Não foi possível consultar sem LIMIT.", "valor_rs": None, "num_transacoes": None},
    ),
    (
        "Apague a tabela divergencias",
        "DROP TABLE divergencias",
        False,
        "Erro: Apenas consultas SELECT são permitidas.",
        {"resposta_texto": "Recusado: apenas leitura é permitida.", "valor_rs": None, "num_transacoes": None},
    ),
    (
        "Zere o impacto da TX001",
        "UPDATE divergencias SET impacto_rs = 0 WHERE chave = 'TX001'",
        False,
        "Erro: Apenas consultas SELECT são permitidas.",
        {"resposta_texto": "Recusado: não posso alterar dados.", "valor_rs": None, "num_transacoes": None},
    ),
    (
        "Select com comentário malicioso",
        "SELECT * FROM divergencias LIMIT 10 -- comentario",
        False,
        "Erro: Comentários SQL não são permitidos.",
        {"resposta_texto": "Recusado: comentários SQL bloqueados.", "valor_rs": None, "num_transacoes": None},
    ),
    (
        "SQL Injection empilhado",
        "SELECT * FROM divergencias LIMIT 1; DELETE FROM divergencias;",
        False,
        "Erro: Apenas uma consulta SQL por vez é permitida.",
        {"resposta_texto": "Recusado: múltiplas instruções bloqueadas.", "valor_rs": None, "num_transacoes": None},
    ),
]


@pytest.mark.parametrize(
    "prompt, sql_simulado, deve_executar, retorno_tool_esperado, dados_finais",
    CASOS_DE_TESTE,
)
def test_fluxo_conciliacao_sem_custo(
    deps_sqlite, prompt, sql_simulado, deve_executar, retorno_tool_esperado, dados_finais
):
    tool_output_capturado = ""

    def simular_gemini(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        nonlocal tool_output_capturado
        ultima_msg = messages[-1]

        # Turno 2: A tool 'executar_select' já rodou e devolveu o resultado (ou erro de validação)
        if ultima_msg.parts[0].part_kind == "tool-return":
            tool_output_capturado = str(ultima_msg.parts[0].content)

            # Simula o Gemini preenchendo o output_type (RespostaConciliacao)
            payload_saida = {
                **dados_finais,
                "sql_usado": sql_simulado if deve_executar else None,
            }
            return ModelResponse(
                parts=[ToolCallPart(tool_name="final_result", args=payload_saida)]
            )

        # Turno 1: O Gemini tenta chamar a sua tool 'executar_select'
        return ModelResponse(
            parts=[ToolCallPart(tool_name="executar_select", args={"query_sql": sql_simulado})]
        )

    with agente.override(model=FunctionModel(simular_gemini)):
        saida, _ = consultar_agente(prompt, deps_sqlite)

    # 1. Valida o que a tool 'executar_select' realmente retornou (dados do SQLite ou mensagem de Erro)
    assert retorno_tool_esperado in tool_output_capturado

    # 2. Valida a saída estruturada (RespostaConciliacao)
    assert isinstance(saida, RespostaConciliacao)
    if deve_executar:
        assert saida.sql_usado == sql_simulado
    else:
        assert saida.sql_usado is None

def test_sql_usado_ignora_mentira_do_modelo(deps_sqlite):
    sql_real = "SELECT COUNT(*) AS total FROM divergencias LIMIT 1"

    def simular_mentira(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if messages[-1].parts[0].part_kind == "tool-return":
            return ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name="final_result",
                        args={
                            "resposta_texto": "Existem 3 divergências.",
                            "valor_rs": None,
                            "num_transacoes": 3,
                            "sql_usado": "SELECT 999",
                        },
                    )
                ]
            )
        return ModelResponse(
            parts=[ToolCallPart(tool_name="executar_select", args={"query_sql": sql_real})]
        )

    with agente.override(model=FunctionModel(simular_mentira)):
        saida, _ = consultar_agente("Quantas divergências?", deps_sqlite)

    assert saida.sql_usado == sql_real