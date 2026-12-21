# RF07 — Manter relações

[← Requisitos](README.md)

| Campo | Conteúdo |
|---|---|
| Ator principal | Curador |
| Objetivo | Ligar os objetos pelas relações centrais do Guará — quem, o quê, onde, quando — e ver essas ligações em lista e em grafo. |
| Dependências | [RF05](RF05-objetos-fisicos.md), [RF06](RF06-objetos-dimensionais.md); [RF10](RF10-sugerir-ligacoes.md) (sugestões) |
| Status | Implementado |

## Funcionalidades

| Rota | Acesso | Descrição |
|---|---|---|
| `POST /relation/list` | público | Relações diretas e inversas de um objeto, com título e dimensão do outro lado. Campos: `id`, `repository`, `keyword`. |
| `POST /relation/add` | login | Grava a tripla. Campos: `id` (sujeito), `propriedade` (URI), `valor`, `tipo_recurso` (`uri` ou `literal`), `complemento` (opcional, anexado ao valor), `repository`. |
| `POST /relation/remove` | login | Remove a tripla nas duas direções. Campos: `id`, `propriedade`, `valor`, `repository`. |

| Relação | Liga a | Pergunta |
|---|---|---|
| `obj:quem` | Pessoa | Quem? |
| `obj:oque` | Evento | O quê? |
| `obj:onde` | Lugar | Onde? (entre lugares: está contido em) |
| `obj:quando` | Tempo | Quando? |

## Regras de negócio

| Código | Regra |
|---|---|
| RN07.01 | As quatro relações centrais valem para qualquer objeto, físico ou dimensional (ex.: um Evento `obj:onde` um Lugar). |
| RN07.02 | Entre dois lugares, `obj:onde` significa "está contido em" e monta a cadeia de lugares maiores. |
| RN07.03 | Um lugar não pode estar contido em si mesmo, nem num lugar que ele já contém, direta ou indiretamente (400, "a ligação formaria um ciclo"). |
| RN07.04 | A lista mostra também as ligações que chegam ao objeto (direção inversa). |
| RN07.05 | Remover apaga a relação qualquer que seja a direção em que foi mostrada. |

## Fluxo

1. Com o objeto salvo, o curador abre Gerenciar Relações (ou um botão de dimensão, que já filtra o tipo).
2. Escolhe a relação e busca o objeto dimensional; pode usar as sugestões semânticas ([RF10](RF10-sugerir-ligacoes.md)).
3. O sistema grava a tripla e atualiza a lista e o grafo de relações.

## Situação da implementação

`app/blueprints/relationapi.py` (`_conferir_lugar_maior` faz a checagem de RN07.03). No front: `ComponenteRelacao.vue`, `ComponenteAddRelacao.vue` e `ComponenteGrafoRelacoes.vue`.
