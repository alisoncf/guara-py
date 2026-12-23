# RF02 — Manter usuários

[← Requisitos](README.md)

| Campo | Conteúdo |
|---|---|
| Ator principal | Adm |
| Objetivo | Cadastrar curadores, vinculá-los aos repositórios em que vão trabalhar e manter as senhas. |
| Dependências | [RF03](RF03-repositorios.md) |
| Status | Implementado (cadastro, vínculo e senhas; desativação só pelo script) |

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

### Senhas

`POST /acesso/senha`: qualquer usuário logado troca a própria senha (`senha_atual`, `senha_nova`). A resposta traz um token novo.

`POST /acesso/admin/senha`, com permissão `admin`: o adm define uma senha nova para um usuário (`usuario` é o slug, mais `senha_nova`).

Pelo servidor: `docker compose exec app python scripts/usuarios.py ...` lista e mantém usuários.

## Regras de negócio

| Código | Regra |
|---|---|
| RN02.01 | Só o adm cadastra usuários. |
| RN02.02 | Todos os campos são obrigatórios. A senha inicial segue a RN02.06. |
| RN02.03 | Se o e-mail já tem conta, só os repositórios novos são vinculados; senha e permissão da conta não mudam. |
| RN02.04 | O nome do usuário é único. |
| RN02.05 | A senha é gravada só como hash. |
| RN02.06 | Senha nova (cadastro, troca e redefinição): de 10 a 128 caracteres, não só espaços, sem exigir tipos de caractere (NIST SP 800-63B). São recusadas senhas comuns, com muitos caracteres repetidos, ou que contêm o e-mail, o nome de usuário ou "guará" (sem diferença de maiúsculas, acentos e símbolos). Na troca da própria senha, a atual tem de conferir e a nova tem de ser diferente. A regra fica em `app/senhas.py` e é repetida no front. |
| RN02.07 | Trocar ou redefinir a senha encerra as sessões abertas do usuário. Quem troca a própria senha recebe uma sessão nova e continua logado. |
| RN02.08 | Só o adm redefine a senha de outro usuário. O sistema não mostra nem envia a senha: o adm a passa ao usuário, que deve trocá-la ao entrar. |

## Fluxo

1. Na tela Repositórios amigos, o adm abre o cadastro de curador de um repositório.
2. Informa nome, e-mail, senha e permissão.
3. O sistema cria a conta, ou vincula o repositório à conta existente.

Redefinir senha: na lista de curadores de um repositório, o adm clica na chave ao lado do usuário, digita ou gera uma senha nova e a passa ao usuário. Trocar a própria senha: no menu lateral, "Minha senha".

## Situação da implementação

`app/blueprints/acesso.py` (`add_curador`, `alterar_minha_senha`, `redefinir_senha`) e `app/usuarios_db.py` (`criar_usuario`, `vincular_repositorios`). Usuários e sessões ficam no SQLite desde 21/12/2026 ([decisões](../decisoes.md)).
