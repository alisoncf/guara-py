# RF12 — Consultar dados abertos

[← Requisitos](README.md)

| Campo | Conteúdo |
|---|---|
| Ator principal | Consumidor de dados abertos |
| Objetivo | Permitir que qualquer pessoa ou sistema consulte os acervos e o vocabulário em SPARQL, sem login e sem risco para os dados. |
| Dependências | [RF03](RF03-repositorios.md) |
| Status | Implementado |

## Funcionalidades

| Rota | Acesso | Descrição |
|---|---|---|
| `GET /sparql/` | público | Instruções, datasets disponíveis e limites em vigor. |
| `GET` ou `POST /sparql/<repositorio>` | público | Executa a consulta (`query`) no dataset do repositório (slug) ou no `vocabulario`. Formato da resposta pelo cabeçalho `Accept`. |

## Regras de negócio

| Código | Regra |
|---|---|
| RN12.01 | Somente leitura: SELECT, ASK, CONSTRUCT e DESCRIBE. Qualquer update é recusado (400), e a consulta vai sempre ao serviço `/query` do Fuseki. |
| RN12.02 | Só datasets de repositórios cadastrados e o `vocabulario`. `usuarios` e `repositoriosamigos` são sempre negados (404). |
| RN12.03 | `SERVICE`, `FROM` e `FROM NAMED` são recusados. |
| RN12.04 | Limites (ajustáveis por `SPARQL_PUBLICO_*`): tamanho da consulta (10 000 caracteres), `LIMIT` padrão (1 000) anexado quando ausente e teto de `LIMIT`/`OFFSET`, tempo de execução, tamanho da resposta, consultas simultâneas e requisições por minuto por IP. |
| RN12.05 | CORS aberto a qualquer origem, sem credenciais. |
| RN12.06 | Consultas válidas com muitas funções aninhadas (por exemplo, a busca sem acento, com dezenas de `REPLACE`) são aceitas: a validação roda com pilha e limite de recursão maiores. Aninhamento além disso dá 400 "Consulta muito complexa". |

## Situação da implementação

`app/blueprints/sparql_publico.py`. No front: componente `ConsultaSparql.vue`, com consultas de exemplo.
