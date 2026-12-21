# RF06 — Manter objetos dimensionais

[← Requisitos](README.md)

| Campo | Conteúdo |
|---|---|
| Ator principal | Curador |
| Objetivo | Cadastrar as pessoas, lugares, tempos e eventos aos quais os objetos do acervo se ligam, com seus dados básicos. |
| Dependências | — |
| Status | Implementado |

## Funcionalidades

| Rota | Acesso | Descrição |
|---|---|---|
| `POST /dim/list` | público | Lista objetos dimensionais com os dados básicos. Campos: `keyword` (busca sem acento em título, resumo, descrição e URI), `repository`, `type` (`pessoa`, `lugar`, `tempo`, `evento`; opcional). |
| `POST /dim/listall` | público | Lista objetos de um tipo de relação. Campos: `repository`, `type` (`quem`, `quando`, `onde`, `oque`, `fisico`), `keyword`. |
| `POST /dim/create` | login | Cria. Resposta: `{ id }`. |
| `PUT /dim/update` | login | Altera, inclusive a dimensão. |
| `DELETE /fis/delete` | login | Exclui (a mesma rota dos objetos físicos). |

Campos de criação e alteração: `titulo`, `resumo`, `descricao`, `tipo` (URI, nome curto ou `{ tipo, uri }`), `repository`, `id` (só na alteração), `vocabulario` e os dados básicos:

| Dimensão | Campo | Propriedade | Valor |
|---|---|---|---|
| Pessoa | `apelido` | `obj:alcunha` | texto |
| Pessoa | `dataNascimento`, `dataMorte` | `obj:dataNascimento`, `obj:dataMorte` | data |
| Pessoa | `localNascimento`, `localMorte` | `obj:localNascimento`, `obj:localMorte` | URI de um Lugar do repositório |
| Lugar | `coordenadas` | `wgs84:lat`, `wgs84:long` | `"lat, lon"` decimais, com ponto |
| Tempo, Evento | `inicio`, `fim` | `obj:dataInicio`, `obj:dataFim` | data |
| Evento | `periodicidade` | `obj:periodicidade` | Única, Semanal, Mensal, Semestral, Anual, Bienal, Irregular |

`/dim/list` devolve também `lat`, `lon`, `localNascimentoTitulo`, `localMorteTitulo` e `lugarMaior` (títulos dos lugares que contêm o lugar, separados por `; `).

## Regras de negócio

| Código | Regra |
|---|---|
| RN06.01 | Datas aceitam `AAAA`, `AAAA-MM` ou `AAAA-MM-DD` e são gravadas com o tipo XSD correspondente. |
| RN06.02 | Latitude entre -90 e 90, longitude entre -180 e 180; vírgula decimal é recusada. |
| RN06.03 | Local de nascimento e de morte precisam ser Lugares cadastrados no repositório (400). |
| RN06.04 | Campo de outra dimensão com valor dá 400. Campo ausente mantém o valor gravado; presente e vazio apaga. |
| RN06.05 | Trocar a dimensão troca `rdf:type` e `obj:dimensao` e apaga os dados básicos da dimensão anterior. As relações centrais (`obj:onde` etc.) não são tocadas. |
| RN06.06 | Periodicidade é opcional; eventos que não se repetem deixam vazio ou marcam Única. A comparação ignora maiúsculas e aceita "unica" sem acento. |
| RN06.07 | O lugar maior não é dado básico: é a relação `obj:onde` entre lugares, editada em Relações ([RF07](RF07-relacoes.md)). O diálogo de Lugar só o mostra. |
| RN06.08 | Ao salvar, valores antigos gravados com `schema:` ou `gv:periodicidade` são trocados pelos termos `obj:`. |

## Fluxo

1. O curador cria o objeto dimensional e escolhe a dimensão.
2. A aba de dados básicos mostra só os campos da dimensão; o mapa ajuda a achar as coordenadas ([RF11](RF11-assistencia-ia.md)).
3. O sistema valida e grava.
4. Pelos botões laterais, o curador abre as relações por dimensão — por exemplo, Relações de Lugar para indicar o lugar maior.

## Situação da implementação

`app/blueprints/dimapi.py` (`CAMPOS_BASICOS`, `_dados_basicos`) e `get_sparq_dim` em `app/consultas.py`. No front: `DialogoObjetoDim.vue`.
