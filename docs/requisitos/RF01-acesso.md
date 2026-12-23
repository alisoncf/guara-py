# RF01 — Acessar o sistema

[← Requisitos](README.md)

| Campo | Conteúdo |
|---|---|
| Ator principal | Curador / Adm |
| Objetivo | Entrar num repositório para catalogar, e sair. |
| Dependências | [RF02](RF02-usuarios.md) (usuário cadastrado e vinculado), [RF03](RF03-repositorios.md) (repositório) |
| Status | Implementado |

## Funcionalidade

`POST /acesso/login` — público.

| Param | Descrição |
|---|---|
| `email` | E-mail do usuário. |
| `password` | Senha. |
| `name` | Nome do repositório escolhido na tela de login. |
| `repository` | URI do repositório (`https://guara.ueg.br/fuseki/<slug>`). Opcional: sem ela, o slug vem do nome. |

Resposta 200: `{ user, email, permissao, token, validade, repositorio, repositorio_conectado }`. `repositorio` lista, separados por vírgula, os slugs a que o usuário tem acesso; `repositorio_conectado` traz nome, URI, contato, descrição e responsável do repositório escolhido.

## Regras de negócio

| Código | Regra |
|---|---|
| RN01.01 | O usuário só entra num repositório a que está vinculado. |
| RN01.02 | E-mail inexistente, senha errada ou repositório não vinculado dão a mesma resposta (401, "Usuário ou senha inválidos para esse repositório"), sem dizer qual falhou. |
| RN01.03 | A sessão vale 24 horas. As rotas de escrita exigem `Authorization: Bearer <token>`: sem token, 401; token inválido ou vencido, 403. |
| RN01.04 | Leitura não exige login. |
| RN01.05 | Sair limpa a sessão no navegador. O token continua válido no servidor até vencer. |
| RN01.06 | Nas rotas de escrita, o repositório da requisição precisa ser um dos vinculados ao curador (403 "Você não tem permissão para alterar esse repositório"). O adm grava em qualquer repositório do acervo. |
| RN01.07 | Todas as rotas do acervo, inclusive as de leitura, só aceitam a URI de um repositório do acervo (`https://guara.ueg.br/fuseki/<nome>`). Outro endereço, ou um dataset interno (`usuarios`, `repositoriosamigos`, `vocabulario`), dá 400. |
| RN01.08 | Contra força bruta: depois de 5 senhas erradas para o mesmo e-mail em 15 minutos, o e-mail fica bloqueado por 15 minutos (429, com `Retry-After`), inclusive para a senha certa. E-mail inexistente conta igual, para não revelar quais existem. Entrar zera as falhas. Com o IP do cliente confiável (`SPARQL_PUBLICO_CONFIAR_X_FORWARDED_FOR=1`), 30 falhas do mesmo IP em qualquer conta também bloqueiam. A conferência da senha atual na troca de senha (RF02) segue o mesmo limite, por usuário. |

## Fluxo

1. O usuário escolhe o repositório e informa e-mail e senha.
2. O sistema confere o vínculo e a senha (hash Werkzeug no SQLite) e cria a sessão.
3. O front guarda o token e o repositório conectado e libera as telas de edição.

## Situação da implementação

`app/blueprints/acesso.py` (`login`), `app/tentativas_login.py` (limite de tentativas), `app/usuarios_db.py` (`buscar_por_email`, `criar_sessao`, `validar_token`) e os decoradores `token_required` e `admin_required` em `app/blueprints/auth.py`.
