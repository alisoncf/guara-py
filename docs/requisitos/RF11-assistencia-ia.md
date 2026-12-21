# RF11 — Assistência por IA

[← Requisitos](README.md)

| Campo | Conteúdo |
|---|---|
| Ator principal | Curador |
| Objetivo | Agilizar o cadastro de lugares e eventos com dados sugeridos por IA, sempre revistos pelo curador. |
| Dependências | `GEMINI_API_KEY` configurada |
| Status | Implementado |

## Funcionalidades

| Rota | Acesso | Descrição |
|---|---|---|
| `POST /ia/cidades` | login | Campo `cidades`: lista de nomes (até 20). Resposta: `{ cidades: [{ lugar, latitude, longitude, titulo, descricao }] }`. |
| `POST /ia/eventos` | login | Campo `eventos`: lista de nomes (até 20). Resposta: `{ eventos: [{ evento, titulo, resumo, descricao_historico, local, local_realizacao, atividades_principais, periodo, personagem_ou_santo }] }`. |

## Regras de negócio

| Código | Regra |
|---|---|
| RN11.01 | O resultado é sugestão: nada é gravado sem o curador revisar e salvar. |
| RN11.02 | Até 20 itens por requisição; cada item é um texto não vazio. |
| RN11.03 | Sem a chave do Gemini, as rotas respondem 503; erro do Gemini é repassado com o status dele; resposta que não é JSON dá 502. |

## Fluxo

1. No diálogo de Lugar, o curador abre o mapa e busca a cidade.
2. O sistema pede ao Gemini coordenadas e descrição e as mostra como sugestão.
3. O curador aceita a sugestão, que preenche as coordenadas, e salva.

## Situação da implementação

`app/blueprints/iaapi.py` (modelo `gemini-3.6-flash`, resposta em JSON). No front: busca de cidades em `services/api.ts`.
