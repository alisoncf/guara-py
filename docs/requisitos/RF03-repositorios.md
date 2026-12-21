# RF03 — Manter repositórios

[← Requisitos](README.md)

| Campo | Conteúdo |
|---|---|
| Ator principal | Adm (criar, avatar); Visitante (listar) |
| Objetivo | Cadastrar um acervo como repositório, com seu próprio dataset no Fuseki. |
| Dependências | — |
| Status | Implementado (alterar e excluir repositório não têm rota) |

## Funcionalidades

| Rota | Acesso | Descrição |
|---|---|---|
| `GET /repositorios/list` | público | Lista os repositórios (nome, URI, contato, descrição, responsável, avatar). `?name=` filtra pelo nome exato, sem diferenciar maiúsculas. |
| `POST /repositorios/create` | `admin` | Cria o repositório. Campos: `uri` (vira o slug), `nome`, `contato`, `descricao`, `responsavel`. Resposta: `{ uri, slug }`. |
| `POST /repositorios/upload_avatar` | `admin` | Formulário com `uri` (slug) e o arquivo `avatar`. |

## Regras de negócio

| Código | Regra |
|---|---|
| RN03.01 | Só o adm cria repositórios e envia o avatar. |
| RN03.02 | O slug vem do campo `uri`, normalizado (minúsculas, sem acento). A URI do repositório é `https://guara.ueg.br/fuseki/<slug>`. |
| RN03.03 | Criar é um processo em três passos: (1) cadastrar em `repositoriosamigos`; (2) criar o dataset TDB2 no Fuseki; (3) criar a classe raiz `:Acervo`. |
| RN03.04 | Se o dataset não puder ser criado, o cadastro do passo 1 é desfeito e a resposta é 502. |
| RN03.05 | Se só a classe `Acervo` falhar, o repositório fica criado e a resposta avisa para criá-la à mão. |
| RN03.06 | O avatar aceita as extensões de imagem e documento permitidas pelo upload e substitui o anterior. |
| RN03.07 | Os nomes `usuarios`, `repositoriosamigos` e `vocabulario` são reservados aos datasets do sistema (400). |

## Fluxo

1. O adm, em Repositórios amigos, preenche os dados e salva.
2. O sistema executa os três passos de RN03.03.
3. O adm cadastra os curadores do repositório ([RF02](RF02-usuarios.md)) e envia o avatar.

## Situação da implementação

`app/blueprints/repositorios.py`. Credenciais de administração do Fuseki em `FUSEKI_ADMIN_USER` e `FUSEKI_ADMIN_PASSWORD`.
