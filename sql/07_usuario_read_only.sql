-- 07_usuario_read_only.sql – usuário somente leitura do agente.
-- Rode UMA vez, depois do primeiro pipeline (o GRANT abaixo precisa da tabela divergencias).
-- A senha entra pela linha de comando e não fica no arquivo:
--   psql -U postgres -d conciliacao -v senha='sua_senha' -f sql/07_usuario_read_only.sql

-- 1. Criação do usuário
CREATE USER read_only WITH LOGIN PASSWORD :'senha';

-- 2. Restrições de segurança e timeout na própria role
ALTER USER read_only SET default_transaction_read_only = on;
ALTER USER read_only SET statement_timeout = '5s';

-- 3. Permissões mínimas de acesso ao banco e schema
GRANT CONNECT ON DATABASE conciliacao TO read_only;
GRANT USAGE ON SCHEMA public TO read_only;

-- 4. Remove qualquer leitura ampla que tenha sido dada antes (protege raw, stg e gabarito)
REVOKE SELECT ON ALL TABLES IN SCHEMA public FROM read_only;
ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE SELECT ON TABLES FROM read_only;

-- 5. Libera SOMENTE o mínimo necessário para as 10 perguntas
-- (Adicione aqui outra view/tabela, como relatorio, apenas se as perguntas exigirem)
GRANT SELECT ON TABLE public.divergencias TO read_only;

-- ---------------------------------------------------------------------
-- TESTES DE VALIDAÇÃO (rode conectado como usuário: read_only)
-- ---------------------------------------------------------------------
-- Deve funcionar:
-- SELECT COUNT(*) FROM public.divergencias;

-- Todos abaixo DEVEM dar erro de permissão (permission denied / read-only):
-- DELETE FROM public.divergencias WHERE 1 = 0;
-- DROP TABLE public.divergencias;
-- INSERT INTO public.divergencias DEFAULT VALUES;
-- SELECT * FROM public.gabarito LIMIT 1;  -- ajuste para o nome real da sua tabela de gabarito