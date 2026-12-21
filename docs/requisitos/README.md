# Requisitos

[← Visão geral](../README.md)

Painel dos requisitos funcionais. Ao detalhar um requisito, crie o arquivo `RFxx-nome.md` a partir do [modelo](#modelo-de-arquivo) e ponha o link na tabela. As rotas de cada requisito estão também no [openapi.yaml](../openapi.yaml).

Status: **implementado**, **em desenvolvimento**, **especificado** (detalhado, sem código), **a detalhar**.

| Id | Nome | Descrição | Atores | Status |
|---|---|---|---|---|
| [RF01](RF01-acesso.md) | Acessar o sistema | Entrar num repositório com e-mail e senha e sair. | Curador, Adm | implementado |
| [RF02](RF02-usuarios.md) | Manter usuários | Cadastrar curadores e vinculá-los a repositórios. | Adm | implementado |
| [RF03](RF03-repositorios.md) | Manter repositórios | Listar, criar (com o dataset no Fuseki) e enviar o avatar do repositório. | Adm; Visitante (listar) | implementado |
| [RF04](RF04-colecoes.md) | Manter coleções | Organizar o acervo em coleções (classes abaixo de Acervo). | Curador | implementado |
| [RF05](RF05-objetos-fisicos.md) | Manter objetos físicos | Cadastrar, alterar, listar e excluir objetos físicos, com tipos físicos e outros dados do vocabulário. | Curador | implementado |
| [RF06](RF06-objetos-dimensionais.md) | Manter objetos dimensionais | Pessoas, lugares, tempos e eventos, com seus dados básicos. | Curador | implementado |
| [RF07](RF07-relacoes.md) | Manter relações | Ligar objetos pelas relações centrais (quem, o quê, onde, quando), inclusive o lugar maior. | Curador | implementado |
| [RF08](RF08-midias.md) | Manter mídias | Enviar arquivos e links de um objeto, listar e retirar. | Curador; Visitante (ver) | implementado |
| [RF09](RF09-vocabulario.md) | Consultar vocabulário | Perfis e campos de cada tipo de objeto; página pública Vocabulário. | Visitante, Curador | implementado |
| [RF10](RF10-sugerir-ligacoes.md) | Sugerir ligações | Sugestões de quem/o quê/onde/quando por similaridade semântica (BERTimbau). | Curador | implementado |
| [RF11](RF11-assistencia-ia.md) | Assistência por IA | Dados sugeridos de cidades (coordenadas, descrição) e de eventos (Gemini); busca em linguagem natural (Ollama). | Curador, Visitante | em desenvolvimento |
| [RF12](RF12-sparql-publico.md) | Consultar dados abertos | Endpoint SPARQL público, somente leitura, com limites. | Consumidor de dados abertos | implementado |
| [RF13](RF13-explorar-acervo.md) | Explorar o acervo | Navegar por repositórios, catálogo, coleções, objetos e grafo de relações sem login. | Visitante | implementado |
| RF20 | Atributos criados por curadores | Curadores criam campos do vocabulário, com níveis de curadoria e governança (etapas 2 e 3 do vocabulário). | Curador, Adm | a detalhar |
| RF21 | Catálogo de ontologias externas | Reaproveitar termos de outras ontologias por um catálogo curado (etapa 4). | Curador, Adm | a detalhar |
| RF22 | Subtipos de objetos dimensionais | Por exemplo, Festa popular como subtipo de Evento, com perfil próprio. | Curador | a detalhar |
| RF23 | Datas aproximadas | "Década de 1930", "c. 1932", como intervalo com marca de aproximada. | Curador | a detalhar |

## Modelo de arquivo

```markdown
# RFxx — Nome

[← Requisitos](README.md)

| Campo | Conteúdo |
|---|---|
| Ator principal | |
| Objetivo | |
| Dependências | |
| Status | |

## Funcionalidades
## Regras de negócio
## Fluxos
## Situação da implementação
```
