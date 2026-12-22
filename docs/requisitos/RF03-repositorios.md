# RF03 — Manter repositórios

[← Requisitos](README.md)

| Campo | Conteúdo |
|---|---|
| Ator principal | Adm (criar, alterar, remover, curadores, avatar); Visitante (listar) |
| Objetivo | Cadastrar um acervo como repositório, com seu próprio dataset no Fuseki. |
| Dependências | — |
| Status | Implementado. Remover tira só o cadastro; os dados no Fuseki ficam. |

## Funcionalidades

| Rota | Acesso | Descrição |
|---|---|---|
| `GET /repositorios/list` | público | Lista os repositórios (nome, URI, contato, descrição, responsável, avatar). `?name=` filtra pelo nome exato, sem diferenciar maiúsculas. |
| `POST /repositorios/create` | `admin` | Cria o repositório. Campos: `uri` (vira o slug), `nome`, `contato`, `descricao`, `responsavel` e, opcional, `licenca` (do conteúdo). Resposta: `{ uri, slug }`. |
| `POST /repositorios/upload_avatar` | `admin` | Formulário com `uri` (slug) e o arquivo `avatar`. |
| `GET /repositorios/admin` | `admin` | Situação de cada repositório: cadastro, se o dataset existe no Fuseki, quantos objetos físicos e dimensionais tem, e os usuários com acesso. Lista também os datasets do Fuseki sem cadastro. |
| `POST /repositorios/update` | `admin` | Altera `nome`, `descricao`, `contato`, `responsavel` e `licenca` (pelo `slug`). O identificador não muda. |
| `POST /repositorios/remove` | `admin` | Tira o repositório do cadastro e o acesso dos usuários a ele. Exige `confirmacao` igual ao nome. Não apaga o dataset. |
| `POST /repositorios/curadores/vincular` | `admin` | Dá a um usuário existente (pelo `email`) acesso ao repositório (`slug`). |
| `POST /repositorios/curadores/desvincular` | `admin` | Tira de um usuário (`usuario`, o slug dele) o acesso ao repositório. A conta continua. |

## Regras de negócio

| Código | Regra |
|---|---|
| RN03.01 | Só o adm cria repositórios e envia o avatar. |
| RN03.02 | O slug vem do campo `uri`, normalizado (minúsculas, sem acento). A URI do repositório é `https://guara.ueg.br/fuseki/<slug>`. |
| RN03.03 | Criar é um processo em três passos: (1) o dataset TDB2 no Fuseki: usa o que já existe ou cria um; (2) cadastrar em `repositoriosamigos`; (3) criar a classe raiz `:Acervo`. Se o dataset existe é descoberto por uma consulta comum (`ASK`), não pela API de administração. |
| RN03.04 | Se o Fuseki não deixar a API criar o dataset (a API de administração costuma aceitar só localhost), nada é cadastrado e a resposta é 409, com o comando para criá-lo no servidor (`comando_servidor`). Criado o dataset, o adm clica em Criar de novo e o repositório é só cadastrado. Outra falha: 502. |
| RN03.05 | Se só a classe `Acervo` falhar, o repositório fica criado e a resposta avisa para criá-la à mão. |
| RN03.06 | O avatar aceita as extensões de imagem e documento permitidas pelo upload e substitui o anterior. |
| RN03.07 | Os nomes `usuarios`, `repositoriosamigos` e `vocabulario` são reservados aos datasets do sistema (400). |
| RN03.08 | Criar com um identificador já cadastrado é recusado (409). Se o dataset já existe no Fuseki sem cadastro, o repositório é só cadastrado, sem criar outro dataset. A lista de datasets sem cadastro depende da API de administração do Fuseki; se ela recusar, `datasets_sem_cadastro` vem `null` (a situação de cada repositório não depende dela). |
| RN03.09 | Alterar não muda o identificador (slug e URI): objetos, relações e acessos continuam valendo. |
| RN03.10 | Remover pede o nome do repositório como confirmação, apaga só o cadastro em `repositoriosamigos` e os vínculos de usuários a ele. O dataset e seus dados ficam no Fuseki; apagá-los é tarefa do servidor. |
| RN03.11 | A licença do conteúdo do repositório (`dcterms:license` no cadastro) é uma das licenças Creative Commons 4.0 ou a CC0 (lista em `LICENCAS`, `app/blueprints/repositorios.py`), ou fica sem informar. Cada acervo escolhe a sua; ela vale para os metadados e as mídias do repositório. O código do Guará é AGPL-3.0, à parte. |

## Fluxo

1. O adm, em Repositórios, clica em "Novo repositório", preenche os dados (a tela mostra o identificador que será gerado) e salva. Se o Fuseki só aceitar administração local, a tela mostra o comando para criar o dataset no servidor; depois disso, o adm salva de novo.
2. O sistema executa os três passos de RN03.03.
3. O adm vincula usuários existentes ou cria curadores ([RF02](RF02-usuarios.md)) em "Curadores" e envia o avatar.
4. Na mesma tela, o adm acompanha a situação de cada repositório (dataset, objetos, curadores), altera os dados ou remove o cadastro.

## Situação da implementação

`app/blueprints/repositorios.py`. Credenciais de administração do Fuseki em `FUSEKI_ADMIN_USER` e `FUSEKI_ADMIN_PASSWORD`.
