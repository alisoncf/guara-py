"""Busca em linguagem natural no Guará.

A IA só entende a pergunta: preenche o formulário das quatro dimensões
do Guará (quem, o quê, onde, quando). Quem responde é o acervo, por uma
única consulta SPARQL genérica. O modelo nunca escreve sobre o
patrimônio, então não tem como inventar nada.

Fluxo:
    "onde acontecem as festas do Divino?"
      -> modelo pequeno (Ollama) preenche o formulário:
         {"pergunta": "onde", "oque": "Divino", "quem": null, ...}
      -> consulta genérica sobre obj:oque / obj:quem / obj:onde / obj:quando
      -> resposta = os próprios registros, agrupados pela dimensão pedida,
         com uma indicação de como exibir (mapa, linha do tempo, cartões)
      -> e, para qualquer busca, os lugares e os tempos dos registros
         encontrados, para o front trocar de visão (mapa, linha do tempo)

O front pode mostrar o formulário como etiquetas removíveis e reenviar
só o "formulario" corrigido: aí a IA nem é chamada.

Variáveis de ambiente:
    OLLAMA_URL                    (padrão http://ollama:11434)
    OLLAMA_MODELO                 (padrão qwen3.5:4b)
    BUSCA_REQUISICOES_POR_MINUTO  (padrão 30, por IP; ver app/limite_requisicoes.py)
    VISOES_REQUISICOES_POR_MINUTO (padrão 60, por IP, para /busca/visoes)

Registro em app/__init__.py:
    from app.blueprints.buscaia import buscaia_app
    app.register_blueprint(buscaia_app, url_prefix='/busca')
"""
import json
import os
import re

import requests
from flask import Blueprint, current_app, jsonify, request

from app.consultas import get_prefix, normalizar_acentos, sparql_sem_acento
from app.fuseki_utils import erro_requisicao, slug_repositorio, sparql_select
from app.limite_requisicoes import LimitePorIP, limitar
from app.blueprints.sparql_escape import validar_uri_sparql

buscaia_app = Blueprint('buscaia_app', __name__)

OLLAMA_URL = os.getenv('OLLAMA_URL', 'http://ollama:11434')
OLLAMA_MODELO = os.getenv('OLLAMA_MODELO', 'qwen3.5:4b')
OLLAMA_TIMEOUT = 60
# A rota é pública e cada pergunta ocupa o modelo: mesmo limite por IP do
# SPARQL público, com contador próprio.
_limite = LimitePorIP(int(os.getenv('BUSCA_REQUISICOES_POR_MINUTO', '30')))
# /busca/visoes não usa IA, mas cada troca de visão é uma consulta: limite
# próprio, um pouco mais folgado.
_limite_visoes = LimitePorIP(int(os.getenv('VISOES_REQUISICOES_POR_MINUTO', '60')))

DIMENSOES = ('oque', 'quem', 'onde', 'quando')
PERGUNTAS = DIMENSOES + ('listar',)
MAX_PERGUNTA = 300
MAX_TERMO = 80
LIMITE = 200
LOTE_VISOES = 200
MAX_URIS_VISOES = 2000


# ---------------------------------------------------------------------------
# 1. O formulário
# ---------------------------------------------------------------------------

_TERMO = {'type': ['string', 'null']}
ESQUEMA = {
    'type': 'object',
    'properties': {
        'pergunta': {'type': 'string', 'enum': list(PERGUNTAS)},
        'oque': _TERMO, 'quem': _TERMO, 'onde': _TERMO, 'quando': _TERMO,
    },
    'required': ['pergunta', 'oque', 'quem', 'onde', 'quando'],
}

INSTRUCOES = """Você interpreta perguntas sobre um acervo de patrimônio cultural.
NÃO responda à pergunta. Apenas preencha o formulário JSON:
- pergunta: o que a pessoa quer saber: "onde", "quando", "quem",
  "oque" (qual evento, festa ou assunto) ou "listar" (quer ver os registros).
- oque: evento, festa, assunto ou objeto citado.
- quem: pessoa ou grupo citado.
- onde: lugar citado.
- quando: data, ano, época ou período citado.
Use null para o que não foi citado. Copie os termos como a pessoa escreveu,
sem completar nem corrigir. Tire artigos e palavras genéricas como
"festa", "festas", "filme", "filmes", "registros"."""

EXEMPLOS = [
    ('onde acontecem as festas do divino?',
     {'pergunta': 'onde', 'oque': 'divino', 'quem': None, 'onde': None, 'quando': None}),
    ('quais folias acontecem em Pirenópolis?',
     {'pergunta': 'listar', 'oque': 'folias', 'quem': None, 'onde': 'Pirenópolis', 'quando': None}),
    ('filmes sobre o césio 137 gravados em 1987',
     {'pergunta': 'listar', 'oque': 'césio 137', 'quem': None, 'onde': None, 'quando': '1987'}),
    ('quem organiza a Folia de São João em Lagolândia?',
     {'pergunta': 'quem', 'oque': 'Folia de São João', 'quem': None, 'onde': 'Lagolândia', 'quando': None}),
]


def interpretar(texto):
    """Pergunta em linguagem natural -> (formulário, origem).

    Se o Ollama estiver fora do ar ou responder algo inválido, a busca
    continua funcionando como busca por palavras (origem "sem_ia")."""
    mensagens = [{'role': 'system', 'content': INSTRUCOES}]
    for pergunta, formulario in EXEMPLOS:
        mensagens.append({'role': 'user', 'content': pergunta})
        mensagens.append({'role': 'assistant', 'content': json.dumps(formulario, ensure_ascii=False)})
    mensagens.append({'role': 'user', 'content': texto})

    try:
        r = requests.post(f'{OLLAMA_URL}/api/chat', timeout=OLLAMA_TIMEOUT, json={
            'model': OLLAMA_MODELO,
            'messages': mensagens,
            'format': ESQUEMA,          # saída estruturada: só JSON válido
            'think': False,             # sem raciocínio: rápido em CPU
            'stream': False,
            'options': {'temperature': 0},
        })
        r.raise_for_status()
        formulario = limpar_formulario(json.loads(r.json()['message']['content']))
        if any(formulario[d] for d in DIMENSOES):
            return formulario, 'ia'
    except (requests.RequestException, ValueError, KeyError, TypeError) as e:
        current_app.logger.warning('buscaia: IA indisponível, usando busca simples: %s', e)

    return limpar_formulario({'pergunta': 'listar', 'oque': texto}), 'sem_ia'


def limpar_formulario(dados):
    """Nunca confia no que veio do modelo ou do cliente."""
    if not isinstance(dados, dict):
        dados = {}
    pergunta = dados.get('pergunta')
    formulario = {'pergunta': pergunta if pergunta in PERGUNTAS else 'listar'}
    for dim in DIMENSOES:
        valor = dados.get(dim)
        valor = str(valor).strip()[:MAX_TERMO] if valor is not None else ''
        formulario[dim] = valor if _palavras(valor) else None
    return formulario


# ---------------------------------------------------------------------------
# 2. A consulta genérica
# ---------------------------------------------------------------------------

# Palavras que não ajudam a encontrar nada (servem também para a busca
# sem IA, quando o termo é a frase inteira do usuário).
_VAZIAS = set("""
a o as os um uma uns umas de da do das dos em na no nas nos e ou com sem
por para pra sobre que qual quais quem onde quando como acontece acontecem
aconteceu fica ficam foi foram era eram sao tem ha existe existem
festa festas filme filmes registro registros acervo acervos me mostre
mostrar ver quero lista listar todas todos
""".split())


def _palavras(termo):
    palavras = re.findall(r'\w+', normalizar_acentos(termo or ''))
    return [p for p in palavras if p not in _VAZIAS and (len(p) > 2 or p.isdigit())]


def _casa_termo(var_texto, termo):
    """FILTER que exige cada palavra do termo como palavra inteira do texto,
    sem diferenciar maiúsculas nem acentos. O "s" final é opcional dos dois
    lados: "folias" acha "Folia de Reis" e "cavalhada" acha "Cavalhadas",
    mas "reis" não acha "Reinaldo" nem "Areias"."""
    condicoes = []
    for p in _palavras(termo):
        # Só letras sem acento e dígitos: a palavra entra direto na regex.
        p = re.sub(r'[^a-z0-9]', '', p)
        if not p:
            continue
        if len(p) > 3 and p.endswith('s'):
            p = p[:-1]
        condicoes.append(f'REGEX({var_texto}, "(^|[^a-z0-9]){p}s?([^a-z0-9]|$)")')
    return ' && '.join(condicoes) or 'false'


# Caminho do registro até a dimensão buscada.
# - "o quê": o próprio registro ou o evento ligado a ele (obj:oque?).
# - "onde": o lugar do registro (ou do seu evento, ou o local de
#   nascimento/morte de uma pessoa) e todos os lugares que o contêm, pois
#   obj:onde entre lugares é "está contido em" (docs/modelo-de-dados.md).
#   Assim "em Goiás" também encontra o que está na Cidade de Goiás.
_CAMINHOS = {
    'oque': 'obj:oque?',
    'onde': 'obj:oque?/(obj:onde|obj:localNascimento|obj:localMorte)/obj:onde*',
}


def montar_consulta(formulario, palavras_chave=False):
    """Uma consulta para qualquer acervo do Guará.

    Para cada dimensão preenchida, o registro casa se ele mesmo ou o
    evento a que está ligado (obj:oque) aponta para uma dimensão cujo
    título contém o termo. O caminho `obj:oque?/obj:onde` cobre os dois
    casos: o lugar do próprio registro ou o lugar do evento dele.

    Com `palavras_chave` (busca sem IA, quando o termo é a frase inteira
    do usuário), o "o quê" procura as palavras no título, no resumo e
    nos títulos do lugar (e dos lugares que o contêm) e do tempo do
    registro: "folias junho" acha a folia ligada ao Tempo "Junho".
    """
    blocos = []
    for dim in DIMENSOES:
        termo = formulario.get(dim)
        if not termo:
            continue
        x = f'?x_{dim}'
        caminho = _CAMINHOS.get(dim, f'obj:oque?/obj:{dim}')
        if dim == 'oque' and palavras_chave:
            texto = (f'CONCAT(STR(?t_{dim}), " ", COALESCE(STR(?r_{dim}), ""), " ", '
                     f'COALESCE(STR(?l_{dim}), ""), " ", COALESCE(STR(?q_{dim}), ""))')
            casar = f"""
        {x} dc:title ?t_{dim} ;
            a ?c_{dim} .
        FILTER(?c_{dim} IN (obj:Evento, obj:ObjetoFisico))
        OPTIONAL {{ {x} dc:abstract ?r_{dim} . }}
        OPTIONAL {{ {x} obj:onde/obj:onde* ?lu_{dim} . ?lu_{dim} dc:title ?l_{dim} . }}
        OPTIONAL {{ {x} obj:quando ?qu_{dim} . ?qu_{dim} dc:title ?q_{dim} . }}"""
        elif dim == 'oque':
            # "o quê" é um evento ou um objeto físico: o próprio registro ou
            # o evento ligado a ele. O resumo só conta nos objetos físicos
            # (documentos sobre o assunto). Num evento, um resumo que só
            # cita o termo levaria o lugar ou a data DESSE evento para a
            # resposta; em lugares e pessoas, traria registros fora do
            # assunto.
            texto = f'CONCAT(STR(?t_{dim}), " ", COALESCE(STR(?r_{dim}), ""))'
            casar = f"""
        {x} dc:title ?t_{dim} ;
            a ?c_{dim} .
        FILTER(?c_{dim} IN (obj:Evento, obj:ObjetoFisico))
        OPTIONAL {{ {x} dc:abstract ?r_{dim} . FILTER(?c_{dim} = obj:ObjetoFisico) }}"""
        else:
            texto = f'STR(?t_{dim})'
            casar = f"""
        {x} dc:title ?t_{dim} ."""
        blocos.append(f"""{casar}
        BIND({sparql_sem_acento(texto)} AS ?n_{dim})
        FILTER({_casa_termo(f'?n_{dim}', termo)})
        ?obj {caminho} {x} .""")

    if not blocos:
        return None

    pergunta = formulario['pergunta']
    resposta = ''
    if pergunta in ('quem', 'onde', 'quando'):
        resposta = f"""
        OPTIONAL {{
            ?obj obj:oque?/obj:{pergunta} ?resp .
            ?resp dc:title ?respTitulo .
            OPTIONAL {{ ?resp obj:dataInicio|schema:startDate ?respInicio . }}
            OPTIONAL {{ ?resp wgs84:lat ?latW . ?resp wgs84:long ?lonW . }}
            OPTIONAL {{ ?resp geo:lat ?latG . ?resp geo:lon ?lonG . }}
        }}"""

    return get_prefix() + f"""
    SELECT DISTINCT ?obj ?titulo ?classe ?resp ?respTitulo ?respInicio
        (COALESCE(?latW, ?latG) AS ?lat) (COALESCE(?lonW, ?lonG) AS ?lon)
    WHERE {{
        {''.join(blocos)}
        ?obj a ?classe ;
             dc:title ?titulo .
        FILTER(?classe IN (obj:ObjetoFisico, obj:Evento, obj:Pessoa, obj:Lugar, obj:Tempo))
        {resposta}
    }}
    LIMIT {LIMITE}"""


# ---------------------------------------------------------------------------
# 3. A resposta é o próprio acervo
# ---------------------------------------------------------------------------

_ROTULOS = {'onde': 'Lugares', 'quando': 'Datas e períodos', 'quem': 'Pessoas'}
_TIPOS = {'ObjetoFisico': 'registro', 'Evento': 'evento', 'Pessoa': 'pessoa',
          'Lugar': 'lugar', 'Tempo': 'tempo'}


def montar_resposta(formulario, linhas):
    def valor(linha, chave):
        return linha.get(chave, {}).get('value')

    registros, grupos = {}, {}
    for linha in linhas:
        uri = valor(linha, 'obj')
        registros.setdefault(uri, {
            'uri': uri,
            'titulo': (valor(linha, 'titulo') or '').strip(),
            'tipo': _TIPOS.get((valor(linha, 'classe') or '').split('#')[-1], 'registro'),
        })
        resp = valor(linha, 'resp')
        if resp:
            grupo = grupos.setdefault(resp, {
                'uri': resp,
                'titulo': (valor(linha, 'respTitulo') or '').strip(),
                # Data de início do tempo (ou do lugar/pessoa, se houver):
                # ordena a linha do tempo.
                'inicio': valor(linha, 'respInicio'),
                'lat': _numero(valor(linha, 'lat')),
                'lon': _numero(valor(linha, 'lon')),
                'registros': [],
            })
            if uri not in grupo['registros']:
                grupo['registros'].append(uri)

    pergunta = formulario['pergunta']
    if pergunta == 'onde' and any(g['lat'] is not None for g in grupos.values()):
        exibir = 'mapa'
    elif pergunta == 'quando' and grupos:
        exibir = 'linha_do_tempo'
    else:
        exibir = 'cartoes'

    return {
        'entendi': formulario,
        'exibir': exibir,
        'resumo': _resumo(pergunta, registros, grupos),
        'respostas': sorted(grupos.values(), key=lambda g: g['titulo']),
        'registros': list(registros.values()),
    }


def consulta_visoes(uris):
    """Lugares e tempos dos registros (deles mesmos ou do evento a que
    estão ligados), para o mapa e a linha do tempo de qualquer busca, não
    só das perguntas "onde" e "quando". Um Lugar vai para o mapa como ele
    mesmo (o obj:onde dele é o lugar maior, que só poluiria o mapa); um
    Tempo vai para a linha do tempo como ele mesmo."""
    if not uris:
        return None
    valores = ' '.join(f'<{validar_uri_sparql(u)}>' for u in uris)
    return get_prefix() + f"""
    SELECT DISTINCT ?obj ?dim ?resp ?respTitulo ?respInicio
        (COALESCE(?latW, ?latG) AS ?lat) (COALESCE(?lonW, ?lonG) AS ?lon)
    WHERE {{
        VALUES ?obj {{ {valores} }}
        {{ ?obj obj:oque?/obj:onde ?resp . BIND("onde" AS ?dim)
           FILTER NOT EXISTS {{ ?obj a obj:Lugar }} }}
        UNION
        {{ ?obj obj:oque?/obj:quando ?resp . BIND("quando" AS ?dim)
           FILTER NOT EXISTS {{ ?obj a obj:Tempo }} }}
        UNION
        {{ ?obj a obj:Lugar . BIND(?obj AS ?resp) BIND("onde" AS ?dim) }}
        UNION
        {{ ?obj a obj:Tempo . BIND(?obj AS ?resp) BIND("quando" AS ?dim) }}
        ?resp dc:title ?respTitulo .
        OPTIONAL {{ ?resp obj:dataInicio|schema:startDate ?respInicio . }}
        OPTIONAL {{ ?resp wgs84:lat ?latW . ?resp wgs84:long ?lonW . }}
        OPTIONAL {{ ?resp geo:lat ?latG . ?resp geo:lon ?lonG . }}
    }}"""


def montar_visoes(linhas):
    """{'lugares': [...], 'tempos': [...]}, no mesmo formato de `respostas`."""
    def valor(linha, chave):
        return linha.get(chave, {}).get('value')

    visoes = {'onde': {}, 'quando': {}}
    for linha in linhas:
        grupos = visoes.get(valor(linha, 'dim'))
        resp = valor(linha, 'resp')
        if grupos is None or not resp:
            continue
        grupo = grupos.setdefault(resp, {
            'uri': resp,
            'titulo': (valor(linha, 'respTitulo') or '').strip(),
            'inicio': valor(linha, 'respInicio'),
            'lat': _numero(valor(linha, 'lat')),
            'lon': _numero(valor(linha, 'lon')),
            'registros': [],
        })
        uri = valor(linha, 'obj')
        if uri not in grupo['registros']:
            grupo['registros'].append(uri)
    ordenar = lambda grupos: sorted(grupos.values(), key=lambda g: g['titulo'])
    return {'lugares': ordenar(visoes['onde']), 'tempos': ordenar(visoes['quando'])}


def _resumo(pergunta, registros, grupos):
    """Frase montada sem IA, só com o que o acervo devolveu."""
    n = len(registros)
    if n == 0:
        return 'Não encontrei registros no acervo para esta busca.'
    base = 'Encontrei 1 registro' if n == 1 else f'Encontrei {n} registros'
    if pergunta not in _ROTULOS:
        return base + '.'
    if not grupos:
        return f'{base}, mas nenhum tem "{pergunta}" cadastrado.'
    titulos = sorted({g['titulo'] for g in grupos.values()})
    lista = ', '.join(titulos[:8]) + (f' e mais {len(titulos) - 8}' if len(titulos) > 8 else '')
    return f'{base}. {_ROTULOS[pergunta]}: {lista}.'


def _numero(texto):
    try:
        return float(texto)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Rota
# ---------------------------------------------------------------------------

@buscaia_app.route('/', methods=['POST'])
@limitar(_limite)
def buscar():
    """POST /busca/
    {"repository": "<uri do repositório>", "pergunta": "onde acontecem as festas do divino?"}
    ou, para corrigir o que a IA entendeu (sem chamar a IA de novo):
    {"repository": "...", "formulario": {"pergunta": "onde", "oque": "divino", ...}}
    """
    try:
        dados = request.get_json(silent=True) or {}
        repo = dados.get('repository')
        if not repo:
            return jsonify({'error': 'Invalid input', 'message': "Informe 'repository'"}), 400
        slug_repositorio(repo)  # 400 antes de chamar a IA, se não for do acervo

        if 'formulario' in dados:
            formulario, origem = limpar_formulario(dados['formulario']), 'usuario'
        else:
            texto = str(dados.get('pergunta') or '').strip()[:MAX_PERGUNTA]
            if not texto:
                return jsonify({'error': 'Invalid input', 'message': "Informe 'pergunta'"}), 400
            formulario, origem = interpretar(texto)

        consulta = montar_consulta(formulario, palavras_chave=(origem == 'sem_ia'))
        if consulta is None:
            return jsonify(montar_resposta(formulario, [])
                           | {'origem': origem, 'lugares': [], 'tempos': []})

        r = sparql_select(repo, consulta)
        r.raise_for_status()
        resposta = montar_resposta(formulario, r.json()['results']['bindings'])

        visoes = buscar_visoes(repo, [reg['uri'] for reg in resposta['registros']])
        return jsonify(resposta | visoes | {'origem': origem})

    except Exception as e:
        return erro_requisicao(e)


def buscar_visoes(repo, uris):
    """Lugares e tempos de uma lista de URIs, em lotes (o VALUES de uma
    consulta só não deve crescer sem limite)."""
    linhas = []
    for inicio in range(0, len(uris), LOTE_VISOES):
        consulta = consulta_visoes(uris[inicio:inicio + LOTE_VISOES])
        if consulta:
            r = sparql_select(repo, consulta)
            r.raise_for_status()
            linhas.extend(r.json()['results']['bindings'])
    return montar_visoes(linhas)


@buscaia_app.route('/visoes', methods=['POST'])
@limitar(_limite_visoes)
def visoes():
    """POST /busca/visoes
    {"repository": "<uri do repositório>", "uris": ["<uri>", ...]}
    -> {"lugares": [...], "tempos": [...]}, como na busca, para o mapa e a
    linha do tempo de qualquer lista de objetos (ex.: Explorar coleções).
    Não usa IA.
    """
    try:
        dados = request.get_json(silent=True) or {}
        repo = dados.get('repository')
        uris = dados.get('uris')
        if not repo or not isinstance(uris, list):
            return jsonify({'error': 'Invalid input',
                            'message': "Informe 'repository' e a lista 'uris'"}), 400
        if len(uris) > MAX_URIS_VISOES:
            return jsonify({'error': 'Invalid input',
                            'message': f'No máximo {MAX_URIS_VISOES} URIs por vez'}), 400
        slug_repositorio(repo)
        uris = list(dict.fromkeys(str(u) for u in uris if u))
        for uri in uris:
            validar_uri_sparql(uri)  # ValueError -> 400
        return jsonify(buscar_visoes(repo, uris))

    except Exception as e:
        return erro_requisicao(e)
