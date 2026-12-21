# RF13 — Explorar o acervo

[← Requisitos](README.md)

| Campo | Conteúdo |
|---|---|
| Ator principal | Visitante |
| Objetivo | Navegar pelos repositórios e seus acervos sem login: catálogo, coleções, objetos, mídias e o grafo de relações. |
| Dependências | [RF03](RF03-repositorios.md) a [RF09](RF09-vocabulario.md) |
| Status | Implementado |

## Funcionalidades

| Tela | O que mostra | Rotas usadas |
|---|---|---|
| Início | Repositórios, rede de objetos do repositório e consulta SPARQL com exemplos | `/repositorios/list`, `/fis/list`, `/relation/list`, `/sparql/<repositorio>` |
| Catálogo (Organização e Estrutura) | Coleções do repositório | `/classapi/list` |
| Explorar coleções | Objetos físicos e dimensionais, com busca | `/fis/list`, `/dim/list` |
| Objeto (só leitura) | Dados, outros dados, mídias e relações | `/vocabulario/valores`, `/midias/list`, `/relation/list` |
| Grafo de relações | Atributos e relações do objeto em grafo | `/relation/list` |
| Vocabulário | Perfis e campos | `/vocabulario/` |

## Regras de negócio

| Código | Regra |
|---|---|
| RN13.01 | Toda leitura é pública; editar exige login ([RF01](RF01-acesso.md)). |
| RN13.02 | O objeto pode ser aberto só para leitura (Visualizar); o botão Editar exige login. |
| RN13.03 | As buscas ignoram maiúsculas; a de objetos dimensionais ignora também acentos. |

## Situação da implementação

No front: `IndexPage.vue`, `AbrirEstrutura.vue`, `AbrirColecoes.vue`, `ComponenteGrafoRelacoes.vue` e `VocabularioPage.vue`.
