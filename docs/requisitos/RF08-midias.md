# RF08 — Manter mídias

[← Requisitos](README.md)

| Campo | Conteúdo |
|---|---|
| Ator principal | Curador; Visitante (ver) |
| Objetivo | Anexar fotos, vídeos, áudios, documentos e links aos objetos. |
| Dependências | [RF05](RF05-objetos-fisicos.md), [RF06](RF06-objetos-dimensionais.md) |
| Status | Implementado |

## Funcionalidades

| Rota | Acesso | Descrição |
|---|---|---|
| `GET /midias/list?objetoId=&repositorio=` | público | Junta os arquivos da pasta do objeto com as mídias registradas no grafo. |
| `GET /uploadapi/midias/<objeto_id>/<arquivo>` | público | Baixa o arquivo. |
| `POST /uploadapi/upload` | login | Formulário: `objetoId`, `repository`, `midias` (arquivos, vários) e `links` (vários). |
| `POST /uploadapi/remove` | login | JSON: `objetoId`, `repositorio`, `file`. |

## Regras de negócio

| Código | Regra |
|---|---|
| RN08.01 | Extensões aceitas: jpg, jpeg, png, gif, webp, mp4, mov, avi, webm, mp3, wav, ogg, pdf, doc, docx, odt, xls, xlsx, ppt, pptx, csv. Uma extensão fora da lista recusa o envio inteiro (400). |
| RN08.02 | Tamanho máximo da requisição: 16 MB no back-end (25 MB no Nginx). |
| RN08.03 | Arquivo idêntico (mesmo SHA-256) a outro já existente no objeto é recusado (409). |
| RN08.04 | O arquivo é salvo como `<prefixo aleatório>_<nome original>` na pasta do objeto; o caminho ou o link entra no grafo em `schema:associatedMedia`. |
| RN08.05 | Retirar move o arquivo para a subpasta `excluidos` (não apaga) e remove o registro do grafo. |
| RN08.06 | Enviar e retirar só valem para um objeto que existe no repositório informado (404 "Objeto não encontrado nesse repositório"), porque a pasta de mídias é por objeto, não por repositório. |

## Situação da implementação

`app/blueprints/upload.py`, `app/blueprints/midiaapi.py` e `listar_midias_objeto` em `app/fuseki_utils.py`. No front: `ComponenteMidia.vue`.
