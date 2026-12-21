"""Funções comuns aos scripts que leem e alteram os datasets do Fuseki."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
load_dotenv()

from app.config_loader import load_config
from app.consultas import get_sparq_repo
from app.fuseki_utils import (
    consultar_endpoint, atualizar_endpoint, resolve_fuseki_endpoint,
)


def listar_repositorios():
    """[(nome, uri)] dos repositórios cadastrados em repositoriosamigos."""
    url = load_config()['repo_query_url']
    resposta = consultar_endpoint(url, get_sparq_repo().replace('%filter%', ''))
    if resposta.status_code != 200:
        raise SystemExit(f'Não foi possível listar os repositórios em {url} '
                         f'(Fuseki respondeu {resposta.status_code}). Confira FUSEKI_BASE_URL.')
    repositorios = []
    for b in resposta.json()['results']['bindings']:
        repositorios.append((b.get('nome', {}).get('value', ''), b['uri']['value']))
    return sorted(set(repositorios), key=lambda r: r[1])


def consultar(repo_uri, consulta):
    """SELECT/ASK no dataset do repositório; devolve os bindings (ou o
    booleano, para ASK)."""
    url = resolve_fuseki_endpoint(repo_uri)
    resposta = consultar_endpoint(url, consulta)
    if resposta.status_code in (404, 405):
        # O Fuseki responde assim quando o dataset não existe.
        raise RuntimeError(f'o dataset {url} não existe no Fuseki')
    resposta.raise_for_status()
    dados = resposta.json()
    if 'boolean' in dados:
        return dados['boolean']
    return dados['results']['bindings']


def atualizar(repo_uri, update):
    url = resolve_fuseki_endpoint(repo_uri) + '/' + load_config().get('update')
    resposta = atualizar_endpoint(url, update)
    resposta.raise_for_status()


def escolher_repositorios(filtro):
    """Todos os repositórios, ou só o informado em --repo (URI ou slug)."""
    repositorios = listar_repositorios()
    if not filtro:
        return repositorios
    escolhidos = [r for r in repositorios
                  if r[1] == filtro or r[1].rstrip('/').rsplit('/', 1)[-1] == filtro]
    if not escolhidos:
        raise SystemExit(f'Repositório não encontrado: {filtro}')
    return escolhidos
