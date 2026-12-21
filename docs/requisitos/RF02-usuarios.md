# RF02 — Manter usuários

[← Requisitos](README.md)

| Campo | Conteúdo |
|---|---|
| Ator principal | Adm |
| Objetivo | Cadastrar curadores e vinculá-los aos repositórios em que vão trabalhar. |
| Dependências | [RF03](RF03-repositorios.md) |
| Status | Implementado (cadastro e vínculo; alteração e desativação só pelo script) |

## Funcionalidade

`POST /acesso/add_user` — permissão `admin`.

| Param | Descrição |
|---|---|
| `username` | Nome do usuário. Vira também o slug. |
| `email` | E-mail; identifica a conta. |
| `password` | Senha inicial. |
| `permissao` | `curador` ou `admin`. |
| `repo` | Slug do repositório, ou vários separados por vírgula, ou lista. |

Respostas: 201 (criado), 200 (e-mail já existia: repositórios vinculados), 409 (nome já usado por outra conta), 400 (campo faltando).

Pelo servidor: `docker compose exec app python scripts/usuarios.py ...` lista e mantém usuários.

## Regras de negócio

| Código | Regra |
|---|---|
| RN02.01 | Só o adm cadastra usuários. |
| RN02.02 | Todos os campos são obrigatórios. |
| RN02.03 | Se o e-mail já tem conta, só os repositórios novos são vinculados; senha e permissão da conta não mudam. |
| RN02.04 | O nome do usuário é único. |
| RN02.05 | A senha é gravada só como hash. |

## Fluxo

1. Na tela Repositórios amigos, o adm abre o cadastro de curador de um repositório.
2. Informa nome, e-mail, senha e permissão.
3. O sistema cria a conta, ou vincula o repositório à conta existente.

## Situação da implementação

`app/blueprints/acesso.py` (`add_curador`) e `app/usuarios_db.py` (`criar_usuario`, `vincular_repositorios`). Usuários e sessões ficam no SQLite desde 21/12/2026 ([decisões](../decisoes.md)).
