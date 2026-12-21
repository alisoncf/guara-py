# Guará — repositório semântico de acervos

O Guará é uma plataforma para catalogar acervos de museus, arquivos e pequenos espaços de memória como dados ligados (RDF). Cada repositório guarda seus objetos num grafo próprio no Apache Jena Fuseki, descritos por microontologias simples e abertos à consulta pública em SPARQL.

Este repositório (`guara-py`) é o back-end em Python (Flask). O front-end (Quasar/Vue) fica em `guara-front-end`.

> **Princípio:** as relações centrais do Guará — **quem**, **o quê**, **onde** e **quando** — e a essência simples das microontologias permanecem. Antes de criar uma propriedade ou trazer um termo de outra ontologia, verifica-se se uma relação central já expressa o mesmo sentido (ver [decisões](decisoes.md)).

## Mapa conceitual

```mermaid
flowchart LR
    repo[Repositório] --> colecao[Coleção]
    colecao --> fisico[Objeto físico]
    fisico -- quem --> pessoa[Pessoa]
    fisico -- "o quê" --> evento[Evento]
    fisico -- onde --> lugar[Lugar]
    fisico -- quando --> tempo[Tempo]
    evento -- onde --> lugar
    lugar -- "onde (está contido em)" --> lugar
    fisico --> midia[Mídias]
    fisico -. "outros dados" .-> vocab[Vocabulário]
```

## Índice

| Documento | Conteúdo |
|---|---|
| [Arquitetura e integrações](arquitetura.md) | Stack, datasets do Fuseki, autenticação, implantação, Swagger |
| [Atores e perfis](atores-e-perfis.md) | Atores, perfis de acesso e casos de uso |
| [Modelo de dados](modelo-de-dados.md) | Microontologia, relações centrais, dados básicos e vocabulário |
| [Decisões](decisoes.md) | Decisões registradas e pendências |
| [Requisitos](requisitos/README.md) | Painel dos requisitos RF01–RF13 e especificação de cada um |
| [API (OpenAPI)](openapi.yaml) | Especificação das rotas, servida pelo Swagger em `/apidocs/` (só no desenvolvimento) |

## Como manter esta documentação

- A especificação vive junto com o código: toda mudança de regra, propriedade ou rota atualiza o arquivo correspondente no mesmo commit, inclusive o [openapi.yaml](openapi.yaml).
- Cada requisito detalhado tem seu arquivo em `requisitos/`, no mesmo modelo: objetivo, funcionalidades, regras de negócio, fluxos e situação da implementação.
- Decisões novas entram em [decisoes.md](decisoes.md), com data.
- Para circular a documentação, gere um Word ou PDF com `pandoc`, por exemplo:
  `pandoc docs/README.md docs/requisitos/RF05-objetos-fisicos.md -o objetos.docx`

## Histórico

| Data | Autor | Descrição |
|---|---|---|
| 21/12/2026 | Alison (com apoio do Claude) | Criação da documentação em markdown e da especificação OpenAPI |
| 21/12/2026 | Alison (com apoio do Claude) | Escrita só nos repositórios do usuário; datasets internos bloqueados (RN01.06, RN01.07, RN03.07, RN08.06) |
| 21/12/2026 | Alison (com apoio do Claude) | Swagger só no desenvolvimento; busca em linguagem natural (RF11, RN11.04–RN11.10); limite de requisições compartilhado; validação do SPARQL público (RN12.06); decisões e pendências registradas |
