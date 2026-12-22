# RF11 — Assistência por IA

[← Requisitos](README.md)

| Campo | Conteúdo |
|---|---|
| Ator principal | Curador; Visitante (busca em linguagem natural) |
| Objetivo | Agilizar o cadastro de lugares e eventos com dados sugeridos por IA, sempre revistos pelo curador, e permitir buscar no acervo com uma pergunta em linguagem natural. |
| Dependências | `GEMINI_API_KEY` configurada (sugestões); Ollama com o modelo `OLLAMA_MODELO` (busca) |
| Status | Implementado |

## Funcionalidades

| Rota | Acesso | Descrição |
|---|---|---|
| `POST /ia/cidades` | login | Campo `cidades`: lista de nomes (até 20). Resposta: `{ cidades: [{ lugar, latitude, longitude, titulo, descricao }] }`. |
| `POST /busca/` | público | Busca em linguagem natural: `{ repository, pergunta }`, ou `{ repository, formulario }` para corrigir o que a IA entendeu sem chamá-la de novo. Resposta descrita abaixo. |
| `POST /ia/eventos` | login | Campo `eventos`: lista de nomes (até 20). Resposta: `{ eventos: [{ evento, titulo, resumo, descricao_historico, local, local_realizacao, atividades_principais, periodo, personagem_ou_santo }] }`. |

### Busca em linguagem natural

A IA só **entende** a pergunta, nunca escreve a resposta. Um modelo pequeno no Ollama (`qwen3.5:4b`, saída JSON travada por esquema, sem raciocínio) preenche o formulário das quatro dimensões; uma única consulta SPARQL genérica, sobre as relações centrais, responde com os próprios registros do acervo.

Formulário (`entendi` na resposta, `formulario` no pedido):

| Campo | Valores | Significado |
|---|---|---|
| `pergunta` | `oque`, `quem`, `onde`, `quando`, `listar` | O que a pessoa quer saber. |
| `oque` | texto ou `null` | Evento, festa, assunto ou objeto citado. |
| `quem` | texto ou `null` | Pessoa ou grupo citado. |
| `onde` | texto ou `null` | Lugar citado. |
| `quando` | texto ou `null` | Data, ano, época ou período citado. |

Resposta:

| Campo | Conteúdo |
|---|---|
| `entendi` | O formulário usado na consulta. |
| `origem` | `ia` (o modelo preencheu), `sem_ia` (Ollama fora do ar: a pergunta inteira vira busca por palavras em `oque`) ou `usuario` (formulário reenviado). |
| `exibir` | `mapa` (pergunta `onde` e alguma resposta com coordenadas), `linha_do_tempo` (pergunta `quando` com respostas) ou `cartoes`. |
| `resumo` | Frase montada sem IA, só com o que o acervo devolveu (ex.: "Encontrei 3 registros. Lugares: Pirenópolis."). |
| `respostas` | Quando a pergunta é `quem`, `onde` ou `quando`: os recursos encontrados nessa dimensão, `{ uri, titulo, inicio, lat, lon, registros: [uri] }`. `inicio` é o `obj:dataInicio` do recurso, quando houver; a linha do tempo ordena por ele e, sem ele, por ano ou mês no título. |
| `registros` | Os registros encontrados, `{ uri, titulo, tipo }`, com `tipo` = `registro`, `evento`, `pessoa`, `lugar` ou `tempo`. |

Exemplo: "onde acontecem as festas do Divino?" vira `{ "pergunta": "onde", "oque": "divino" }`; a resposta lista os lugares ligados por `obj:onde` aos registros sobre o Divino, em mapa.

## Regras de negócio

| Código | Regra |
|---|---|
| RN11.01 | O resultado é sugestão: nada é gravado sem o curador revisar e salvar. |
| RN11.02 | Até 20 itens por requisição; cada item é um texto não vazio. |
| RN11.03 | Sem a chave do Gemini, as rotas respondem 503; erro do Gemini é repassado com o status dele; resposta que não é JSON dá 502. |
| RN11.04 | Na busca, a IA só preenche o formulário; o texto da resposta é montado a partir dos registros encontrados. O que vem do modelo ou do cliente é sempre validado: `pergunta` fora da lista vira `listar`, termos têm até 80 caracteres e termos sem palavra útil viram `null`. |
| RN11.05 | A pergunta tem até 300 caracteres. Sem `repository`, ou sem `pergunta` e sem `formulario`, a resposta é 400. |
| RN11.06 | Se o Ollama não responder (60 s), ou responder algo inválido ou vazio, a busca continua como busca por palavras (`origem: "sem_ia"`). Nela, cada palavra da frase pode estar no título, no resumo, no título do lugar (ou de um lugar que o contém) ou no título do tempo do registro: "festas em junho" acha as festas ligadas ao Tempo "Junho". |
| RN11.07 | Um registro casa com uma dimensão se ele, ou o evento a que está ligado (`obj:oque`), aponta para um recurso cujo título contém cada palavra do termo como palavra inteira, sem diferenciar maiúsculas nem acentos, com o "s" final opcional ("folias" acha "Folia de Reis"; "reis" não acha "Reinaldo"). Em `oque`, o recurso é um evento ou um objeto físico, e o resumo (`dc:abstract`) conta só nos objetos físicos: um evento que apenas cita o termo no resumo não entra, nem leva o lugar ou a data dele para a resposta. |
| RN11.08 | Em `onde`, valem `obj:onde`, `obj:localNascimento` e `obj:localMorte`, e a busca sobe a cadeia "está contido em" (`obj:onde*`): "Goiás" encontra o que está na Cidade de Goiás. |
| RN11.09 | Até 200 linhas de resultado por busca. |
| RN11.11 | Toda busca devolve também os lugares (`lugares`, com coordenadas) e os tempos (`tempos`) dos registros encontrados, deles mesmos ou do evento a que estão ligados. O front mostra os botões Mapa, Linha do tempo e Cartões conforme o que houver, com ou sem IA; `exibir` só diz qual visão abre primeiro. |
| RN11.12 | `POST /busca/visoes` devolve `lugares` e `tempos` de qualquer lista de objetos (até 2000 URIs), sem IA, para o mapa e a linha do tempo de Explorar coleções. Um Lugar aparece como ele mesmo (não pelo lugar maior), e um Tempo também. Limite próprio de 60 requisições por minuto por IP (`VISOES_REQUISICOES_POR_MINUTO`). |
| RN11.10 | Até 30 buscas por minuto por IP (`BUSCA_REQUISICOES_POR_MINUTO`); acima disso, 429 com `Retry-After: 60`. É o mesmo limite do SPARQL público ([RF12](RF12-sparql-publico.md)), com contador próprio (`app/limite_requisicoes.py`). |

## Fluxo

Sugestões (curador):


1. No diálogo de Lugar, o curador abre o mapa e busca a cidade.
2. O sistema pede ao Gemini coordenadas e descrição e as mostra como sugestão.
3. O curador aceita a sugestão, que preenche as coordenadas, e salva.

Busca (visitante):

1. O visitante escreve uma pergunta na tela inicial.
2. O sistema pede ao Ollama o formulário, mostra o que entendeu como etiquetas e consulta o acervo.
3. O resultado aparece em mapa, linha do tempo ou cartões, com link para cada registro.
4. Se o visitante tirar uma etiqueta, o sistema reenvia só o formulário, sem chamar a IA.

## Situação da implementação

Sugestões: `app/blueprints/iaapi.py` (modelo `gemini-3.6-flash`, resposta em JSON). No front: busca de cidades em `services/api.ts`.

Busca: `app/blueprints/buscaia.py` (variáveis `OLLAMA_URL`, padrão `http://ollama:11434`, e `OLLAMA_MODELO`, padrão `qwen3.5:4b`). Ainda falta a tela no front-end.
