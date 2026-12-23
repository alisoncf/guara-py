# Arquitetura e integrações

[← Visão geral](README.md)

## Stack

| Camada | Tecnologia | Observação |
|---|---|---|
| Front-end | Quasar (Vue 3, Pinia), servido por Nginx | Repositório `guara-front-end`. O Nginx repassa `/api/*` ao back-end, removendo o prefixo. |
| Back-end | Python 3.11, Flask, blueprints por assunto | Este repositório. Sobe com `python -m app.main` no container `guara-api`. |
| Dados do acervo | Apache Jena Fuseki (SPARQL 1.1) | Um dataset por repositório, mais `repositoriosamigos` e `vocabulario`. |
| Usuários e sessões | SQLite (`dados/guara.db`, ou `GUARA_DB_PATH`) | Fora do grafo. Senhas com hash (Werkzeug). |
| Mídias | Sistema de arquivos (`/var/www/imagens`) | Uma pasta por objeto; o grafo guarda o caminho em `schema:associatedMedia`. |
| Recomendação | BERTimbau (embeddings) | Carregado uma vez por processo, na primeira chamada. |
| Assistência por IA | Google Gemini | Opcional: sem `GEMINI_API_KEY`, as rotas de IA respondem 503. |
| Busca em linguagem natural | Ollama (`qwen3.5:4b`) | Container `guara-ollama`, sem porta publicada: só o back-end o acessa. Uma pergunta por vez, modelo na memória por 30 min, até 6 CPUs e 12 GB. Fora do ar, a busca vira busca por palavras. |
| Documentação da API | Flasgger (Swagger UI) + [openapi.yaml](openapi.yaml) | `/apidocs/` (em produção, `https://guara.ueg.br/api/apidocs/`). |

## Datasets do Fuseki

| Dataset | Conteúdo | Leitura | Escrita |
|---|---|---|---|
| `repositoriosamigos` | Cadastro dos repositórios (nome, URI, contato, descrição, responsável, avatar, licença do conteúdo) | API (`/repositorios/list`) | Adm (`/repositorios/create`, `/update`, `/remove`) |
| `<slug do repositório>` | Coleções, objetos físicos e dimensionais, relações, mídias e valores do vocabulário | Pública (API e SPARQL público) | Usuário logado |
| `vocabulario` | Perfis SHACL dos tipos de objeto ([modelo de dados](modelo-de-dados.md#vocabulário)) | Pública | Script `carregar_vocabulario.py` |

A URI de um repositório é `https://guara.ueg.br/fuseki/<slug>`, e os objetos dele são `https://guara.ueg.br/fuseki/<slug>#<uuid>`. O endereço de conexão com o Fuseki (`FUSEKI_BASE_URL`) é outro e depende do ambiente; `resolve_fuseki_endpoint` faz a tradução.

## Autenticação

- Login em `POST /acesso/login` com e-mail, senha e o repositório escolhido. O usuário precisa estar vinculado a esse repositório.
- O login devolve um token de sessão válido por 24 horas. As rotas de escrita exigem `Authorization: Bearer <token>`.
- Leitura é pública: só rotas que criam, alteram ou excluem exigem login.
- Rotas de administração (criar repositório, enviar avatar, cadastrar usuário) exigem permissão `admin`.

## Configuração (variáveis de ambiente)

| Variável | Uso |
|---|---|
| `FUSEKI_BASE_URL` | Endereço HTTP do Fuseki visto pelo back-end (em produção, `http://host.docker.internal:3030/fuseki`). |
| `FUSEKI_ADMIN_USER`, `FUSEKI_ADMIN_PASSWORD` | Criação de datasets (novo repositório, vocabulário). |
| `GEMINI_API_KEY` | Assistência por IA (RF11). |
| `SPARQL_PUBLICO_*` | Limites do endpoint SPARQL público (RF12). |
| `SPARQL_PUBLICO_CONFIAR_X_FORWARDED_FOR` | `1` faz o limite por IP (SPARQL público, busca e login) usar o IP de `X-Forwarded-For`. Ligue só atrás do Nginx; sem isso, todo o tráfego que vem pelo Nginx conta como um IP só. |
| `PROXIES_CONFIAVEIS` | Quantos proxies acrescentam IP ao `X-Forwarded-For` antes da API (padrão 1). Em produção, `2`: Apache do host (HTTPS) e Nginx do front. Vale o IP nessa posição a partir do fim. |
| `OLLAMA_URL`, `OLLAMA_MODELO` | Busca em linguagem natural (RF11). Padrões: `http://ollama:11434` e `qwen3.5:4b`. |
| `BUSCA_REQUISICOES_POR_MINUTO` | Limite por IP da busca em linguagem natural (padrão 30). |
| `LOGIN_MAX_FALHAS`, `LOGIN_JANELA_MINUTOS`, `LOGIN_BLOQUEIO_MINUTOS` | Limite de senhas erradas por e-mail (padrão: 5 falhas em 15 minutos bloqueiam por 15 minutos). |
| `LOGIN_MAX_FALHAS_POR_IP` | Falhas de login por IP, em qualquer conta (padrão 30). Só vale com `SPARQL_PUBLICO_CONFIAR_X_FORWARDED_FOR=1`. |
| `VISOES_REQUISICOES_POR_MINUTO` | Limite por IP de `/busca/visoes` (mapa e linha do tempo de uma lista de objetos; padrão 60). |
| `FLASK_ENV` | `development` desliga o TLS próprio do Flask e liga o Swagger. |
| `SWAGGER_ATIVO` | `1` liga e `0` desliga o Swagger, qualquer que seja o `FLASK_ENV`. |

## Implantação

- Push na `master` dispara o GitHub Actions: gera a imagem `ghcr.io/alisoncf/guara-py`, envia ao servidor por SSH e recria o container.
- O front-end tem o seu próprio fluxo, igual, no repositório `guara-front-end`.
- Mudanças no vocabulário ou migrações de dados rodam no servidor depois do deploy, sempre primeiro sem `--apply` (simulação):

| Script | Para quê |
|---|---|
| `scripts/carregar_vocabulario.py` | Confere `ontology/vocabulario.ttl` e grava no dataset `vocabulario` (cria o dataset se faltar). |
| `scripts/migrar_tipos_fisicos.py` | Nomes antigos de tipo físico → URIs da ontologia. |
| `scripts/migrar_coordenadas.py` | `geo:lat`/`geo:lon` → `wgs84:lat`/`wgs84:long` decimais. |
| `scripts/migrar_dados_basicos.py` | Termos do schema.org e `gv:periodicidade` → termos da microontologia. |
| `scripts/usuarios.py` | Listar e manter usuários no SQLite. |
| `scripts/importar_planilha.py` | Importa uma planilha (.xlsx) de eventos para um repositório, pelo mapa de colunas em `scripts/mapas/`. Gera um relatório CSV; não duplica nem sobrescreve. A planilha fica em `dados/importar/`, fora do git. |

Exemplo: `docker exec guara-api python scripts/carregar_vocabulario.py` e, conferida a saída, o mesmo com `--apply`.

### Ollama

O serviço `ollama` está no `docker-compose.yml` deste repositório (desenvolvimento). O compose de produção fica no servidor e recebe o mesmo serviço à mão, na mesma rede do `guara-api` (`guara-net`), e `OLLAMA_URL: http://ollama:11434` no `environment` do `app`:

```yaml
  ollama:
    image: ollama/ollama:latest
    container_name: guara-ollama
    volumes:
      - ollama-modelos:/root/.ollama
    environment:
      OLLAMA_NUM_PARALLEL: "1"
      OLLAMA_KEEP_ALIVE: 30m
    deploy:
      resources:
        limits:
          cpus: "6"
          memory: 12g
    networks:
      - guara-net
    restart: unless-stopped

volumes:
  ollama-modelos:
```

Na primeira vez, depois de `docker compose up -d`, baixe o modelo (fica no volume): `docker compose exec ollama ollama pull qwen3.5:4b`.

## Swagger

A especificação da API está em [openapi.yaml](openapi.yaml) (OpenAPI 3.0) e é servida pelo Flasgger, só no desenvolvimento (`FLASK_ENV=development`). Em produção fica desligada, porque o *Execute* gravaria nos dados reais; `SWAGGER_ATIVO=1` liga.

- `/apidocs/` — Swagger UI. Para testar rotas de escrita, faça login, copie o `token` e use **Authorize**.
- `/apispec_1.json` — a especificação em JSON.

Se for ligado em produção, o Swagger funciona em `/api/apidocs/` porque o Nginx envia `X-Forwarded-Prefix: /api` e o Flask aplica `ProxyFix`.
No Swagger UI, escolha o servidor `/api` em produção e `/` ao rodar o back-end direto.

Ao mudar uma rota, atualize o `openapi.yaml` no mesmo commit. A especificação é lida inteira do arquivo (sem docstrings nas rotas).
