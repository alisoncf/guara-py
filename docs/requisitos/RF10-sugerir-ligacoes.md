# RF10 — Sugerir ligações

[← Requisitos](README.md)

| Campo | Conteúdo |
|---|---|
| Ator principal | Curador |
| Objetivo | Sugerir com quais pessoas, eventos, lugares e tempos já cadastrados um objeto deve ser ligado, pela semelhança de sentido entre os textos. |
| Dependências | [RF06](RF06-objetos-dimensionais.md) (acervo dimensional), [RF07](RF07-relacoes.md) (gravar a ligação) |
| Status | Implementado |

## Funcionalidade

`POST /recomendacao/sugerir` — login.

| Param | Descrição |
|---|---|
| `titulo`, `descricao` | Texto do objeto. Obrigatórios. |
| `repository` | URI do repositório. Obrigatório. |
| `id` | Opcional: o próprio objeto, excluído das sugestões. |
| `top_k_por_dimensao` | Quantas sugestões por dimensão (padrão 3). |
| `limiar` | Opcional: similaridade mínima. Sem ele, não há corte. |

Resposta: `{ sugestoes: [{ dimensao, propriedade, uri_recurso, id_associado, titulo_recurso, similaridade }] }`, ou lista vazia com `aviso`.

## Regras de negócio

| Código | Regra |
|---|---|
| RN10.01 | As sugestões são só sugestões: a ligação só existe depois que o curador confirma ([RF07](RF07-relacoes.md)). |
| RN10.02 | Cada sugestão já vem com a relação central da dimensão (`obj:quem`, `obj:oque`, `obj:onde`, `obj:quando`). |
| RN10.03 | O objeto nunca é sugerido para si mesmo. |
| RN10.04 | O modelo BERTimbau é carregado uma vez por processo, na primeira chamada (a primeira resposta demora mais). |

## Situação da implementação

`app/blueprints/recomendacao_app.py` e `app/recomendacao_semantica.py`.
