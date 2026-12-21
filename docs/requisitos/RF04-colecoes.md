# RF04 — Manter coleções

[← Requisitos](README.md)

| Campo | Conteúdo |
|---|---|
| Ator principal | Curador |
| Objetivo | Organizar o acervo do repositório em coleções hierárquicas, nas quais os objetos físicos são catalogados. |
| Dependências | [RF03](RF03-repositorios.md) (classe raiz `Acervo`) |
| Status | Implementado |

## Funcionalidades

Tela: Organização e Estrutura (Catálogo). As coleções são classes OWL do repositório.

| Rota | Acesso | Descrição |
|---|---|---|
| `POST /classapi/list` | público | Lista as classes (`class`, `label`, `description`, `subclassof`). Campos: `keyword` (busca na descrição), `repository`, `orderby` (`class`, `label`, `description` ou `subclassof`). |
| `POST /classapi/adicionar_classe` | login | Cria a classe. Campos: `label`, `comment`, `subclassof` (id da classe mãe), `repository`. |
| `POST /classapi/alterar_classe` | login | Altera rótulo, descrição e classe mãe. Mesmos campos. |
| `POST /classapi/excluir_classe` | login | Exclui. Campos: `label` (URI da classe), `repository`. |

## Regras de negócio

| Código | Regra |
|---|---|
| RN04.01 | Toda coleção tem uma classe mãe; a raiz é `:Acervo`, criada com o repositório. |
| RN04.02 | O id da classe é o rótulo com espaços trocados por `_`. |
| RN04.03 | Não se exclui uma classe que tenha subclasses (400). |
| RN04.04 | Pendente: a exclusão ainda não confere se há objetos físicos na coleção. |

## Situação da implementação

`app/blueprints/classapi.py` e a consulta `get_sparq_class` em `app/consultas.py`.
