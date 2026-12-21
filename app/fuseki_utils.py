import os
import re
from urllib.parse import urlencode

import requests
from flask import current_app, jsonify

from app.config_loader import load_config
from app.blueprints.sparql_escape import escapar_id_sparql, validar_uri_sparql


BASE_PUBLICA = "https://guara.ueg.br/fuseki"

# Datasets do próprio sistema: nunca são acessados como repositório pelas
# rotas do acervo (usuarios guardou senhas; repositoriosamigos é o cadastro
# dos repositórios; vocabulario é editado pelos scripts).
DATASETS_INTERNOS = frozenset({'usuarios', 'repositoriosamigos', 'vocabulario'})

_SLUG_REPOSITORIO = re.compile(r'[A-Za-z0-9_-]+')


class RepositorioInvalido(ValueError):
    status = 400


def slug_repositorio(repo_uri):
    """Slug de um repositório do acervo (https://guara.ueg.br/fuseki/festas_populares
    -> festas_populares). Levanta RepositorioInvalido para qualquer outra
    coisa: outro endereço, caminho com mais de um trecho ou dataset interno."""
    uri = repo_uri.strip().rstrip('/') if isinstance(repo_uri, str) else ''
    prefixo = BASE_PUBLICA + '/'
    slug = uri[len(prefixo):] if uri.startswith(prefixo) else ''
    if not _SLUG_REPOSITORIO.fullmatch(slug) or slug in DATASETS_INTERNOS:
        raise RepositorioInvalido(
            f"Repositório inválido. Use a URI do repositório ({BASE_PUBLICA}/<nome>).")
    return slug


def resolve_fuseki_endpoint(repo_uri):
    """Converte o URI público/identificador de um repositório (ex.:
    https://guara.ueg.br/fuseki/festas_populares) no endpoint HTTP
    interno real usado para consultar o Fuseki (ex.:
    http://host.docker.internal:3030/fuseki/festas_populares).

    O front-end e os dados gravados usam o URI público como IDENTIDADE
    do repositório (é o que aparece no navegador, o que foi gravado como
    rpa:uri). Mas o backend, rodando dentro de um container Docker, não
    consegue fazer requisições HTTP de volta para esse endereço público
    (nem deveria - agora ele nem é mais acessível de fora). Por isso,
    sempre que for de fato *conectar* no Fuseki, usamos o endpoint
    interno (FUSEKI_BASE_URL), preservando o restante do caminho.

    Só aceita repositórios do acervo (ver slug_repositorio): um endereço
    qualquer, ou um dataset interno, levanta RepositorioInvalido (400).
    """
    internal_base = os.getenv("FUSEKI_BASE_URL", "http://host.docker.internal:3030")
    return internal_base.rstrip('/') + '/' + slug_repositorio(repo_uri)


# ---------------------------------------------------------------------------
# Comunicação com o Fuseki
#
# Toda rota que fala com um repositório usa estes helpers, em vez de repetir
# headers + urlencode + requests.post em cada arquivo.
# ---------------------------------------------------------------------------

_HEADERS = {
    'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
    'Accept': 'application/sparql-results+json,*/*;q=0.9',
    'X-Requested-With': 'XMLHttpRequest',
}


def consultar_endpoint(url, query):
    """Executa uma consulta num endpoint de consulta já resolvido (ex.:
    repo_query_url do config.json)."""
    return requests.post(url, headers=_HEADERS, data=urlencode({'query': query}))


def sparql_select(repo, query):
    """Executa uma consulta (SELECT/ASK/CONSTRUCT) no repositório."""
    return consultar_endpoint(resolve_fuseki_endpoint(repo), query)


def atualizar_endpoint(url, update):
    """Executa um SPARQL UPDATE num endpoint de atualização já resolvido
    (ex.: repo_update_url do config.json)."""
    return requests.post(url, headers=_HEADERS, data=urlencode({'update': update}))


def sparql_update(repo, update):
    """Executa um SPARQL UPDATE (INSERT/DELETE) no repositório."""
    url = resolve_fuseki_endpoint(repo) + '/' + load_config().get('update')
    return atualizar_endpoint(url, update)


def resposta_fuseki(response, sucesso=None):
    """Converte a resposta do Fuseki numa resposta Flask.

    Em caso de sucesso devolve `sucesso` (um dict) ou, se não for
    informado, o JSON retornado pelo Fuseki. Em caso de erro devolve o
    status e o texto do Fuseki.
    """
    if response.status_code == 200:
        return jsonify(sucesso if sucesso is not None else response.json()), 200
    return jsonify({"error": response.status_code, "message": response.text}), response.status_code


def erro_requisicao(e):
    """Resposta padrão para exceções nas rotas que falam com o Fuseki.
    Uma exceção com atributo `status` (ex.: VocabularioIndisponivel, 503)
    usa esse status."""
    status = getattr(e, 'status', None)
    if isinstance(status, int):
        return jsonify({"error": type(e).__name__, "message": str(e)}), status
    if isinstance(e, (KeyError, TypeError, ValueError)):
        return jsonify({"error": type(e).__name__, "message": str(e)}), 400
    return jsonify({"error": type(e).__name__, "message": str(e)}), 500


def prefixo_repo(repo):
    """Declaração `PREFIX : <repo#>`, validando a URI do repositório."""
    if not repo:
        raise ValueError("Informe o repositório ('repository').")
    return f"PREFIX : <{validar_uri_sparql(repo)}#>"


def termo_recurso(id_ou_uri):
    """Sujeito de uma tripla: aceita a URI completa (http...) ou só o id
    local do objeto (vira `:id`)."""
    if isinstance(id_ou_uri, str) and '://' in id_ou_uri:
        return f"<{validar_uri_sparql(id_ou_uri)}>"
    return f":{escapar_id_sparql(id_ou_uri)}"


def listar_midias_objeto(objeto_id, repo):
    """Junta os arquivos da pasta do objeto com as mídias registradas no
    repositório (schema:associatedMedia)."""
    upload_folder = current_app.config.get('UPLOAD_FOLDER')
    objeto_folder = os.path.join(upload_folder, str(objeto_id))

    arquivos = []
    if os.path.isdir(objeto_folder):
        arquivos = os.listdir(objeto_folder)

    sparql_query = f"""{prefixo_repo(repo)}
        SELECT ?a ?s
        WHERE {{
            {termo_recurso(objeto_id)} <http://schema.org/associatedMedia> ?s .
            BIND({termo_recurso(objeto_id)} AS ?a)
        }}
    """
    response = sparql_select(repo, sparql_query)
    if response.status_code != 200:
        return resposta_fuseki(response)
    sparql_result = response.json()

    arquivos_map = {nome: {"nome": nome, "uri": ""} for nome in arquivos}
    for item in sparql_result.get("results", {}).get("bindings", []):
        uri = item["s"]["value"]
        nome_arquivo = uri.split("/")[-1]
        if nome_arquivo in arquivos_map:
            arquivos_map[nome_arquivo]["uri"] = uri
        else:
            arquivos_map[nome_arquivo] = {"nome": nome_arquivo, "uri": uri}

    return jsonify({
        "arquivos_locais": arquivos,
        "arquivos_sparql": sparql_result,
        "arquivos_combinados": list(arquivos_map.values()),
        "path_folder": objeto_folder,
    })