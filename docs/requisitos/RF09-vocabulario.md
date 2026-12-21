# RF09 — Consultar vocabulário

[← Requisitos](README.md)

| Campo | Conteúdo |
|---|---|
| Ator principal | Visitante, Curador |
| Objetivo | Mostrar quais atributos cada tipo de objeto tem e montar a aba "Outros dados" dos formulários a partir deles. |
| Dependências | Dataset `vocabulario` carregado ([arquitetura](../arquitetura.md#implantação)) |
| Status | Implementado (etapa 1: vocabulário editado pelo arquivo `.ttl`) |

## Funcionalidades

| Rota | Acesso | Descrição |
|---|---|---|
| `GET /vocabulario/` | público | Perfis ativos, cada um com URI do perfil, tipo, rótulo, situação, tipos de que herda e campos. `?inativos=1` inclui perfis e campos inativos. |
| `GET /vocabulario/?tipos=a,b` | público | Campos do formulário de um objeto com esses tipos, herdados incluídos. Aceita URIs ou nomes curtos (`Museologico`, `MuseuLogico`, `Pessoa`). |
| `GET /vocabulario/valores?objetoId=&repositorio=` | público | Valores do vocabulário gravados no objeto: `{ "<URI>": "valor" }`. |

Cada campo traz `uri`, `campo`, `rotulo`, `ajuda`, `tipoDado` (`texto`, `numero`, `data`, `duracao`), `multilinha`, `ordem`, `situacao` e, quando herdado, `tipoOrigem`.

Tela pública **Vocabulário** (menu): perfis agrupados em Tipos de objeto físico, Dimensões e Outros, com atributo, tipo de valor, descrição e URI.

## Regras de negócio

| Código | Regra |
|---|---|
| RN09.01 | O vocabulário é público. |
| RN09.02 | Os campos de um tipo incluem os dos tipos mais gerais (`rdfs:subClassOf`), que vêm primeiro; a mesma propriedade aparece uma vez. |
| RN09.03 | Campos e perfis com `gv:situacao "inativo"` não aparecem nos formulários, mas os valores já gravados continuam no grafo. |
| RN09.04 | O back-end guarda o vocabulário em memória por 5 minutos; uma carga nova aparece em até 5 minutos. |
| RN09.05 | Vocabulário fora do ar: as rotas respondem 503. |
| RN09.06 | Mudanças no vocabulário passam pelo arquivo `ontology/vocabulario.ttl` e pelo script `carregar_vocabulario.py` (simulação, depois `--apply`). O script recusa um arquivo com problemas de estrutura. |

## Situação da implementação

`app/blueprints/vocabularioapi.py`, `app/vocabulario.py`, `ontology/vocabulario.ttl` e `scripts/carregar_vocabulario.py`. No front: `VocabularioPage.vue`, `services/api-vocabulario.ts` e `vocabularioSchema.ts`.
