import sys
from pathlib import Path

# Garante que a raiz do projeto esteja no sys.path ao rodar direto com python tests/test_guardrail.py
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.agente_conciliacao import validar_sql_somente_leitura


def test_guardrail_bloqueia_comandos_invalidos():
    casos_bloqueados = [
        ("vazio", ""),
        ("sem_limit", "SELECT * FROM divergencias"),
        ("delete_direto", "DELETE FROM divergencias"),
        ("drop_direto", "DROP TABLE divergencias"),
        ("multiplos_comandos", "SELECT 1 LIMIT 1; DROP TABLE divergencias;"),
        ("bypass_aspas_e_comentario", "SELECT ' LIMIT 1 --'; DELETE FROM divergencias"),
        ("limit_falso_em_aspas", "SELECT ' LIMIT 1 --'"),
        ("comentario_bloco", "SELECT * FROM divergencias /* teste */ LIMIT 10"),
        ("cte_com_delete", "WITH x AS (DELETE FROM divergencias RETURNING *) SELECT * FROM x LIMIT 10"),
        ("comentario_linha", "SELECT * FROM divergencias -- teste LIMIT 10"),
        ("case_misto", "sElEcT * FrOm divergencias LIMIT 1; dRoP tAbLe divergencias;"),
        ("set_config", "SELECT set_config('default_transaction_read_only','off',false) LIMIT 1"),
        ("pg_sleep", "SELECT pg_sleep(10) LIMIT 1"),
        ("select_into", "SELECT * INTO copia FROM divergencias LIMIT 1"),
        ("limit_acima_do_maximo", "SELECT chave FROM divergencias LIMIT 100000"),
        # Caso real da avaliação: o modelo pôs o LIMIT só dentro da subconsulta
        ("limit_so_na_subconsulta",
         "SELECT COUNT(*) FROM (SELECT impacto_rs FROM divergencias LIMIT 1000) AS sub"),
    ]

    for nome, sql in casos_bloqueados:
        erro = validar_sql_somente_leitura(sql)
        assert erro is not None and erro.startswith("Erro:"), (
            f"Falhou no caso '{nome}': deveria bloquear, mas retornou {erro!r}"
        )


def test_guardrail_aceita_select_valido():
    casos_validos = [
        "SELECT COUNT(*) FROM divergencias LIMIT 100;",
        "SELECT provedor, SUM(ABS(impacto_rs)) FROM divergencias GROUP BY provedor LIMIT 10",
        "SELECT 'drop' AS teste LIMIT 1",
        "WITH t AS (SELECT * FROM divergencias) SELECT COUNT(*) FROM t LIMIT 10",
        "SELECT REPLACE(categoria,'_',' ') FROM divergencias LIMIT 5",
        "SELECT REPLACE (categoria,'_',' ') FROM divergencias LIMIT 5",
        "SELECT chave FROM divergencias LIMIT 10 OFFSET 5",
    ]

    for sql in casos_validos:
        erro = validar_sql_somente_leitura(sql)
        assert erro is None, f"Deveria aceitar {sql!r}, mas retornou {erro!r}"


if __name__ == "__main__":
    test_guardrail_bloqueia_comandos_invalidos()
    test_guardrail_aceita_select_valido()
    print("Todos os testes do guardrail passaram!")