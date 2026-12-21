# RF05 — Manter objetos físicos

[← Requisitos](README.md)

| Campo | Conteúdo |
|---|---|
| Ator principal | Curador |
| Objetivo | Catalogar os objetos do acervo (peças, documentos, livros, gravações) numa coleção, com seus tipos físicos e os outros dados do vocabulário. |
| Dependências | [RF04](RF04-colecoes.md) (coleção), [RF09](RF09-vocabulario.md) (campos de outros dados) |
| Status | Implementado |

## Funcionalidades

| Rota | Acesso | Descrição |
|---|---|---|
| `POST /fis/list` | público | Lista os objetos físicos (`obj`, `titulo`, `resumo`, `descricao`, `colecao`, `tipos`). Campos: `keyword`, `repository`. |
| `POST /fis/create` | login | Cria o objeto. Resposta: `{ id }` (UUID). |
| `PUT /fis/update` | login | Altera o objeto. |
| `DELETE /fis/delete` | login | Exclui o objeto (físico ou dimensional). Campos: `id`, `repository`. |

Campos de criação e alteração:

| Param | Descrição |
|---|---|
| `id` | Só na alteração: UUID ou URI do objeto. |
| `titulo` | Obrigatório e não vazio. |
| `resumo`, `descricao` | Obrigatórios (podem ser vazios). |
| `colecao` | Obrigatório: URI ou id da coleção (vazio na alteração). |
| `tipoFisicoAbreviado` | Lista de tipos físicos: `Bibliotecario`, `Arqueologico`, `Museologico`, `ArquivisticoDocumental`, `ImageticoSonoro` (os nomes antigos, como `MuseuLogico`, também são aceitos). |
| `vocabulario` | Outros dados: `{ "<URI da propriedade>": "valor" }`. |
| `temRelacao`, `associatedMedia` | Só na criação: listas de URIs. |
| `repository` | URI do repositório. |

## Regras de negócio

| Código | Regra |
|---|---|
| RN05.01 | O tipo físico é gravado em `obj:tipoFisico` como URI da ontologia (`obj:Museologico`...). Tipo fora da lista dá 400. |
| RN05.02 | Na alteração, `tipoFisicoAbreviado` presente substitui os tipos (lista vazia apaga); ausente mantém os gravados. |
| RN05.03 | Os outros dados só aceitam campos ativos dos perfis dos tipos do objeto, herdados incluídos (400 para os demais). Chaves sem `://` são ignoradas (front antigo). |
| RN05.04 | Cada campo guarda um valor: salvar substitui o anterior; valor vazio apaga. |
| RN05.05 | Valores validados pelo tipo do campo: datas `AAAA`, `AAAA-MM`, `AAAA-MM-DD`; duração `HH:MM:SS` (gravada como `xsd:duration`); número com ponto; texto até 5000 caracteres. |
| RN05.06 | A coleção não muda na alteração. |
| RN05.07 | Excluir apaga as triplas do objeto e as ligações de outros objetos que apontavam para ele. Os arquivos de mídia ficam na pasta do objeto. |
| RN05.08 | Se o vocabulário estiver fora do ar, gravar com outros dados responde 503 e nada é gravado. |

## Fluxo

1. Em Explorar coleções, o curador abre a coleção e cria um objeto.
2. Preenche título, resumo, descrição e marca os tipos físicos.
3. A aba "Outros dados" mostra os campos dos perfis desses tipos ([RF09](RF09-vocabulario.md)); o curador preenche os que conhece.
4. O sistema valida os valores e grava tudo numa única requisição ao Fuseki.
5. Depois de salvo, o curador liga o objeto a pessoas, eventos, lugares e tempos ([RF07](RF07-relacoes.md)) e envia mídias ([RF08](RF08-midias.md)).

## Situação da implementação

`app/blueprints/objectapi.py` e `app/vocabulario.py` (`normalizar_tipo_fisico`, `preparar_valores`, `operacoes_valores`). No front: `DialogoObjetoFis.vue` e `ComponenteVocabulario.vue`.
