"""
Endpoint SPARQL público (somente leitura) para terceiros
=========================================================

Expõe consultas SPARQL sobre os datasets dos repositórios cadastrados, sem
token (segue a política do projeto: só rotas que criam/alteram/excluem
exigem login), mas com várias camadas de proteção:

1. Somente leitura, em duas camadas independentes:
   - a consulta é analisada com o parser SPARQL do rdflib usando a
     gramática de *Query* (SELECT/ASK/CONSTRUCT/DESCRIBE). Qualquer UPDATE
     (INSERT, DELETE, LOAD, CLEAR, DROP...) nem chega a ser reconhecido e
     é rejeitado com 400;
   - a consulta é enviada para o serviço ``/<dataset>/query`` do Fuseki,
     que não aceita operações de escrita mesmo que algo passe pela 1a
     camada. Parâmetros extras do cliente (update, default-graph-uri,
     named-graph-uri...) nunca são repassados: a requisição ao Fuseki é
     montada aqui, só com ``query`` e ``timeout``.

2. Sem "injection" / SSRF / vazamento de outros datasets:
   - o dataset vem da URL e precisa ser o slug de um repositório
     cadastrado em ``repositoriosamigos`` ou o ``vocabulario`` (allowlist). ``usuarios`` (que
     guarda hashes de senha) e ``repositoriosamigos`` são sempre negados;
   - ``SERVICE`` (consulta federada: faria o Fuseki abrir conexões HTTP
     para qualquer endereço) e ``FROM`` / ``FROM NAMED`` são rejeitados.

3. Contra consultas pesadas demais:
   - tamanho máximo do texto da consulta;
   - LIMIT obrigatório e com teto: sem LIMIT, um LIMIT padrão é anexado;
     LIMIT/OFFSET acima do teto são rejeitados;
   - timeout de execução repassado ao Fuseki (parâmetro ``timeout``) e
     timeout de leitura no lado do Python;
   - tamanho máximo da resposta (a leitura é abortada ao passar do teto);
   - limite de consultas simultâneas (global) e de requisições por minuto
     por IP.

   IMPORTANTE: o timeout do lado do Python não interrompe a execução no
   Fuseki. Configure também ``arq:queryTimeout`` no servidor Fuseki (ver
   resposta de GET /sparql/) para que consultas abandonadas parem de
   consumir CPU lá.

Todos os limites podem ser ajustados por variáveis de ambiente
``SPARQL_PUBLICO_*`` (ver ``_cfg`` abaixo).

Limitações conhecidas: o rate limit e o semáforo de concorrência ficam em
memória, por processo. Se o app passar a rodar com vários workers
(gunicorn -w N), os limites efetivos ficam multiplicados por N.
"""

import os
import re
import sys
import threading
import time
import hashlib

import requests
from flask import Blueprint, request, jsonify, Response, current_app
from pyparsing import ParseException, ParseResults
from rdflib.plugins.sparql.parser import parseQuery
from rdflib.plugins.sparql.parserutils import CompValue

from ..config_loader import load_config
from ..consultas import get_sparq_repo
from ..limite_requisicoes import LimitePorIP, ip_cliente

sparql_publico_app = Blueprint('sparql_publico_app', __name__)


def _cfg(nome, padrao):
    valor = os.getenv(f'SPARQL_PUBLICO_{nome}')
    if valor is None:
        return padrao
    try:
        return type(padrao)(valor)
    except ValueError:
        return padrao


MAX_QUERY_CHARS = _cfg('MAX_QUERY_CHARS', 10_000)
LIMIT_PADRAO = _cfg('LIMIT_PADRAO', 1_000)
LIMIT_MAXIMO = _cfg('LIMIT_MAXIMO', 10_000)
OFFSET_MAXIMO = _cfg('OFFSET_MAXIMO', 100_000)
TIMEOUT_SEGUNDOS = _cfg('TIMEOUT_SEGUNDOS', 15)
MAX_RESPOSTA_BYTES = _cfg('MAX_RESPOSTA_BYTES', 10 * 1024 * 1024)
MAX_CONCORRENTES = _cfg('MAX_CONCORRENTES', 4)
REQUISICOES_POR_MINUTO = _cfg('REQUISICOES_POR_MINUTO', 30)
# SPARQL_PUBLICO_CONFIAR_X_FORWARDED_FOR: ver app/limite_requisicoes.py.
CACHE_REPOSITORIOS_SEGUNDOS = 300

DATASETS_PROIBIDOS = {'usuarios', 'repositoriosamigos'}
# Datasets públicos que não são repositórios: o vocabulário compartilhado
# (perfis SHACL dos tipos de objeto).
DATASETS_EXTRAS = {'vocabulario'}
_SLUG_VALIDO = re.compile(r'^[A-Za-z0-9_-]{1,100}$')

FORMATOS_RESULTADO = (  # SELECT / ASK
    'application/sparql-results+json',
    'application/sparql-results+xml',
    'text/csv',
    'text/tab-separated-values',
)
FORMATOS_GRAFO = (  # CONSTRUCT / DESCRIBE
    'text/turtle',
    'application/ld+json',
    'application/n-triples',
    'application/rdf+xml',
)


class ConsultaRejeitada(Exception):
    def __init__(self, mensagem, status=400):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.status = status


# ---------------------------------------------------------------------------
# Rate limit / concorrência
# ---------------------------------------------------------------------------

_semaforo = threading.BoundedSemaphore(MAX_CONCORRENTES)
_limite = LimitePorIP(REQUISICOES_POR_MINUTO)


# ---------------------------------------------------------------------------
# Allowlist de datasets
# ---------------------------------------------------------------------------

_cache_repos = {'slugs': None, 'expira': 0.0}
_cache_lock = threading.Lock()


def _slugs_permitidos():
    """Slugs dos repositórios cadastrados (cache de alguns minutos)."""
    with _cache_lock:
        if _cache_repos['slugs'] is not None and time.monotonic() < _cache_repos['expira']:
            return _cache_repos['slugs']

    resposta = requests.post(
        load_config().get('repo_query_url'),
        data={'query': get_sparq_repo().replace('%filter%', '')},
        headers={'Accept': 'application/sparql-results+json'},
        timeout=10,
    )
    resposta.raise_for_status()
    slugs = set()
    for linha in resposta.json().get('results', {}).get('bindings', []):
        uri = linha.get('uri', {}).get('value', '')
        slug = uri.rstrip('/').rsplit('/', 1)[-1]
        if _SLUG_VALIDO.match(slug) and slug not in DATASETS_PROIBIDOS:
            slugs.add(slug)

    slugs |= DATASETS_EXTRAS
    with _cache_lock:
        _cache_repos['slugs'] = slugs
        _cache_repos['expira'] = time.monotonic() + CACHE_REPOSITORIOS_SEGUNDOS
    return slugs


# ---------------------------------------------------------------------------
# Validação da consulta
# ---------------------------------------------------------------------------

def _percorrer(no):
    """Percorre recursivamente a árvore de parse do rdflib."""
    yield no
    if isinstance(no, CompValue):
        for valor in no.values():
            yield from _percorrer(valor)
    elif isinstance(no, (list, tuple, ParseResults)):
        for valor in no:
            yield from _percorrer(valor)


def _inteiro(literal):
    try:
        return int(literal.toPython())
    except Exception:
        raise ConsultaRejeitada('LIMIT/OFFSET precisa ser um número inteiro.')


# O parser do rdflib é recursivo: uma consulta válida com muitas funções
# aninhadas (por exemplo, a cadeia de REPLACE da busca sem acento) passa do
# limite padrão de recursão do Python (1000) e era recusada como inválida.
# A validação roda numa thread com pilha grande e limite de recursão maior.
PROFUNDIDADE_MAXIMA = 5_000  # a busca com as 4 dimensões precisa de ~2000
PILHA_VALIDACAO = 64 * 1024 * 1024
_pilha_lock = threading.Lock()


def validar_consulta(texto):
    """Valida a consulta e devolve (texto_final, tipo). Ver _validar_consulta."""
    resultado = {}

    def validar():
        try:
            resultado['valor'] = _validar_consulta(texto)
        except BaseException as e:  # levado para a thread da requisição
            resultado['erro'] = e

    if sys.getrecursionlimit() < PROFUNDIDADE_MAXIMA:
        sys.setrecursionlimit(PROFUNDIDADE_MAXIMA)
    with _pilha_lock:  # stack_size vale para as threads criadas a seguir
        anterior = threading.stack_size(PILHA_VALIDACAO)
        try:
            thread = threading.Thread(target=validar, name='sparql-validacao')
            thread.start()
        finally:
            threading.stack_size(anterior)
    thread.join()
    if 'erro' in resultado:
        if isinstance(resultado['erro'], RecursionError):
            raise ConsultaRejeitada('Consulta muito complexa.')
        raise resultado['erro']
    return resultado['valor']


def _validar_consulta(texto):
    """Valida a consulta e devolve (texto_final, tipo).

    tipo é 'resultado' (SELECT/ASK) ou 'grafo' (CONSTRUCT/DESCRIBE).
    Levanta ConsultaRejeitada se a consulta não puder ser executada.
    """
    if not texto or not texto.strip():
        raise ConsultaRejeitada("Faltando o parâmetro 'query'.")
    if len(texto) > MAX_QUERY_CHARS:
        raise ConsultaRejeitada(
            f'Consulta muito grande (máximo {MAX_QUERY_CHARS} caracteres).', 413)

    try:
        arvore = parseQuery(texto)
    except ParseException as e:
        raise ConsultaRejeitada(
            'Consulta SPARQL inválida ou não permitida (somente SELECT, ASK, '
            f'CONSTRUCT e DESCRIBE são aceitos): {e}')
    except RecursionError:
        raise
    except Exception:
        raise ConsultaRejeitada('Consulta SPARQL inválida.')

    consulta = arvore[1]
    nome = consulta.name
    if nome not in ('SelectQuery', 'AskQuery', 'ConstructQuery', 'DescribeQuery'):
        raise ConsultaRejeitada('Somente SELECT, ASK, CONSTRUCT e DESCRIBE são aceitos.')

    # O rdflib 7.0 põe um datasetClause vazio em todo ASK: só recusa se houver FROM.
    if 'datasetClause' in consulta and consulta['datasetClause']:
        raise ConsultaRejeitada(
            'FROM / FROM NAMED não são permitidos; use GRAPH <...> { } dentro do WHERE.')

    for no in _percorrer(arvore):
        if isinstance(no, CompValue) and no.name == 'ServiceGraphPattern':
            raise ConsultaRejeitada('SERVICE (consulta federada) não é permitido.')

    tipo = 'resultado' if nome in ('SelectQuery', 'AskQuery') else 'grafo'
    if nome == 'AskQuery':
        return texto, tipo

    limite = offset = None
    if 'limitoffset' in consulta:
        lo = consulta['limitoffset']
        if 'limit' in lo:
            limite = _inteiro(lo['limit'])
        if 'offset' in lo:
            offset = _inteiro(lo['offset'])

    if offset is not None and offset > OFFSET_MAXIMO:
        raise ConsultaRejeitada(f'OFFSET máximo permitido: {OFFSET_MAXIMO}.')

    if limite is None:
        if 'valuesClause' in consulta:
            # O VALUES final vem depois do LIMIT na gramática; anexar LIMIT
            # no fim do texto geraria consulta inválida.
            raise ConsultaRejeitada(
                f'Consultas com VALUES no final precisam de LIMIT explícito '
                f'(máximo {LIMIT_MAXIMO}).')
        # Quebra de linha antes: se a última linha for um comentário (#...),
        # o LIMIT anexado não pode ficar comentado.
        texto = f'{texto}\nLIMIT {LIMIT_PADRAO}'
        # Confere que o resultado continua válido (defesa extra).
        try:
            parseQuery(texto)
        except Exception:
            raise ConsultaRejeitada(
                f'Não foi possível aplicar o LIMIT padrão; informe LIMIT explícito '
                f'(máximo {LIMIT_MAXIMO}).')
    elif limite > LIMIT_MAXIMO:
        raise ConsultaRejeitada(f'LIMIT máximo permitido: {LIMIT_MAXIMO}.')

    return texto, tipo


def _escolher_formato(tipo):
    aceitos = FORMATOS_RESULTADO if tipo == 'resultado' else FORMATOS_GRAFO
    escolhido = request.accept_mimetypes.best_match(aceitos)
    return escolhido or aceitos[0]


def _ler_consulta():
    """Lê a consulta conforme o protocolo SPARQL 1.1 (GET ?query=, POST
    form-urlencoded e POST application/sparql-query)."""
    if 'update' in request.args or 'update' in request.form:
        raise ConsultaRejeitada('Este endpoint é somente leitura.', 403)

    if request.method == 'GET':
        return request.args.get('query', '')

    tipo_conteudo = (request.mimetype or '').lower()
    if tipo_conteudo == 'application/sparql-query':
        if (request.content_length or 0) > MAX_QUERY_CHARS * 4:
            raise ConsultaRejeitada('Consulta muito grande.', 413)
        return request.get_data(as_text=True)
    if tipo_conteudo == 'application/sparql-update':
        raise ConsultaRejeitada('Este endpoint é somente leitura.', 403)
    if tipo_conteudo in ('application/x-www-form-urlencoded', 'multipart/form-data'):
        return request.form.get('query', '')
    raise ConsultaRejeitada(
        'Content-Type não suportado. Use application/sparql-query ou '
        'application/x-www-form-urlencoded.', 415)


def _erro(mensagem, status):
    return jsonify({'error': mensagem}), status


# ---------------------------------------------------------------------------
# Rotas
# ---------------------------------------------------------------------------

@sparql_publico_app.route('/', methods=['GET'])
def info():
    """Descrição do endpoint SPARQL público e dos repositórios disponíveis."""
    try:
        repositorios = sorted(_slugs_permitidos())
    except Exception:
        current_app.logger.exception('sparql_publico: falha ao listar repositórios')
        repositorios = None
    return jsonify({
        'descricao': 'Endpoint SPARQL somente leitura. Use GET ou POST em /sparql/<repositorio>.',
        'repositorios': repositorios,
        'consultas_aceitas': ['SELECT', 'ASK', 'CONSTRUCT', 'DESCRIBE'],
        'nao_permitido': ['UPDATE (INSERT/DELETE/LOAD/...)', 'SERVICE', 'FROM / FROM NAMED'],
        'limites': {
            'max_caracteres_consulta': MAX_QUERY_CHARS,
            'limit_padrao': LIMIT_PADRAO,
            'limit_maximo': LIMIT_MAXIMO,
            'offset_maximo': OFFSET_MAXIMO,
            'timeout_segundos': TIMEOUT_SEGUNDOS,
            'max_bytes_resposta': MAX_RESPOSTA_BYTES,
            'requisicoes_por_minuto': REQUISICOES_POR_MINUTO,
        },
        'formatos': {
            'SELECT/ASK': list(FORMATOS_RESULTADO),
            'CONSTRUCT/DESCRIBE': list(FORMATOS_GRAFO),
        },
    })


@sparql_publico_app.route('/<repositorio>', methods=['GET', 'POST'])
def consultar(repositorio):
    """Executa uma consulta SPARQL somente leitura no repositório."""
    ip = ip_cliente()
    if not _limite.permitir(ip):
        resposta, status = _erro(_limite.mensagem(), 429)
        resposta.headers['Retry-After'] = '60'
        return resposta, status

    if not _SLUG_VALIDO.match(repositorio) or repositorio in DATASETS_PROIBIDOS:
        return _erro('Repositório não encontrado.', 404)
    try:
        permitidos = _slugs_permitidos()
    except Exception:
        current_app.logger.exception('sparql_publico: falha ao listar repositórios')
        return _erro('Serviço temporariamente indisponível.', 503)
    if repositorio not in permitidos:
        return _erro('Repositório não encontrado.', 404)

    try:
        texto, tipo = validar_consulta(_ler_consulta())
    except ConsultaRejeitada as e:
        return _erro(e.mensagem, e.status)

    formato = _escolher_formato(tipo)

    if not _semaforo.acquire(blocking=False):
        resposta, status = _erro('Servidor ocupado; tente novamente em instantes.', 503)
        resposta.headers['Retry-After'] = '5'
        return resposta, status

    inicio = time.monotonic()
    try:
        url = f"{load_config().get('fuseki_url').rstrip('/')}/{repositorio}/query"
        try:
            fuseki = requests.post(
                url,
                data={'query': texto, 'timeout': str(TIMEOUT_SEGUNDOS)},
                headers={'Accept': formato},
                timeout=(5, TIMEOUT_SEGUNDOS + 5),
                stream=True,
            )
        except requests.exceptions.Timeout:
            return _erro(f'A consulta excedeu o tempo máximo de {TIMEOUT_SEGUNDOS}s.', 504)
        except requests.exceptions.RequestException:
            current_app.logger.exception('sparql_publico: falha ao conectar no Fuseki')
            return _erro('Serviço temporariamente indisponível.', 503)

        with fuseki:
            if fuseki.status_code == 503:
                # Fuseki devolve 503 quando a consulta estoura o timeout
                return _erro(f'A consulta excedeu o tempo máximo de {TIMEOUT_SEGUNDOS}s.', 504)
            if fuseki.status_code == 400:
                return _erro('Consulta rejeitada pelo servidor SPARQL: '
                             + fuseki.text[:500], 400)
            if fuseki.status_code != 200:
                current_app.logger.error('sparql_publico: Fuseki respondeu %s: %s',
                                         fuseki.status_code, fuseki.text[:500])
                return _erro('Erro ao executar a consulta.', 502)

            partes, total = [], 0
            try:
                for parte in fuseki.iter_content(chunk_size=64 * 1024):
                    total += len(parte)
                    if total > MAX_RESPOSTA_BYTES:
                        return _erro(
                            f'Resultado maior que o permitido ({MAX_RESPOSTA_BYTES} bytes). '
                            'Use um LIMIT menor ou selecione menos variáveis.', 413)
                    if time.monotonic() - inicio > TIMEOUT_SEGUNDOS + 5:
                        return _erro(f'A consulta excedeu o tempo máximo de {TIMEOUT_SEGUNDOS}s.', 504)
                    partes.append(parte)
            except requests.exceptions.RequestException:
                return _erro(f'A consulta excedeu o tempo máximo de {TIMEOUT_SEGUNDOS}s.', 504)

            tipo_resposta = fuseki.headers.get('Content-Type', formato)
    finally:
        _semaforo.release()
        current_app.logger.info(
            'sparql_publico ip=%s repo=%s query_sha1=%s duracao=%.2fs',
            ip, repositorio, hashlib.sha1(texto.encode('utf-8')).hexdigest()[:12],
            time.monotonic() - inicio)

    resposta = Response(b''.join(partes), status=200, content_type=tipo_resposta)
    resposta.headers['X-Content-Type-Options'] = 'nosniff'
    resposta.headers['Cache-Control'] = 'public, max-age=60'
    return resposta
