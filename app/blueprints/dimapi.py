import uuid

from flask import Blueprint, request, jsonify

from ..consultas import get_sparq_all, get_sparq_dim, get_prefix, normalizar_acentos
from ..blueprints.auth import escrita_required
from .sparql_escape import escapar_literal_sparql, validar_uri_sparql
from app.fuseki_utils import (
    sparql_select, sparql_update, resposta_fuseki, erro_requisicao,
    prefixo_repo, termo_recurso,
)
from app.vocabulario import (
    OBJ, SCHEMA, WGS84, GEOSPARQL, GV, VocabularioInvalido,
    converter_data, converter_numero, literal_tipado,
    preparar_valores, operacoes_valores,
)
from rdflib.namespace import XSD

dimapi_app = Blueprint('dimapi_app', __name__)

DIMENSOES_VALIDAS = {
    'pessoa': 'obj:Pessoa',
    'tempo': 'obj:Tempo',
    'lugar': 'obj:Lugar',
    'evento': 'obj:Evento',
}

FILTRO_POR_TIPO = {
    'quem': 'a obj:Pessoa;',
    'quando': 'a obj:Tempo;',
    'onde': 'a obj:Lugar;',
    'oque': 'a obj:Evento;',
    'fisico': 'a obj:ObjetoFisico;',
}


def _literal(valor):
    return '"' + escapar_literal_sparql(valor) + '"'


# ---------------------------------------------------------------------------
# Dados básicos de cada dimensão
#
# Todos são termos da microontologia (obj:). O lugar maior de um Lugar não
# é dado básico: é a relação central obj:onde, editada em Relações.
#
# Campo do JSON -> (dimensões em que vale, propriedade, tipo de valor).
# "coordenadas" ("lat, lon") é tratado à parte: vira wgs84:lat e
# wgs84:long. Campo ausente no JSON mantém o valor gravado; campo presente
# e vazio apaga.
# ---------------------------------------------------------------------------

CAMPOS_BASICOS = {
    'dataNascimento': ({'Pessoa'}, OBJ.dataNascimento, 'data'),
    'dataMorte': ({'Pessoa'}, OBJ.dataMorte, 'data'),
    'apelido': ({'Pessoa'}, OBJ.alcunha, 'texto'),
    'localNascimento': ({'Pessoa'}, OBJ.localNascimento, 'lugar'),
    'localMorte': ({'Pessoa'}, OBJ.localMorte, 'lugar'),
    'inicio': ({'Tempo', 'Evento'}, OBJ.dataInicio, 'data'),
    'fim': ({'Tempo', 'Evento'}, OBJ.dataFim, 'data'),
    'periodicidade': ({'Evento'}, OBJ.periodicidade, 'periodicidade'),
}
# Termos usados na etapa 1 antes de os dados básicos irem para a
# microontologia. Apagados junto com o termo atual, para não sobrar valor
# antigo em objetos que o script de migração ainda não alcançou.
TERMOS_ANTIGOS = {
    OBJ.localNascimento: [SCHEMA.birthPlace],
    OBJ.localMorte: [SCHEMA.deathPlace],
    OBJ.dataInicio: [SCHEMA.startDate],
    OBJ.dataFim: [SCHEMA.endDate],
    OBJ.periodicidade: [GV.periodicidade],
}
PROPRIEDADES_COORDENADAS = [WGS84.lat, WGS84.long, GEOSPARQL.lat, GEOSPARQL.lon, GEOSPARQL.long]

PERIODICIDADES = ['Única', 'Semanal', 'Mensal', 'Semestral', 'Anual', 'Bienal', 'Irregular']
_PERIODICIDADE_POR_CHAVE = {p.lower(): p for p in PERIODICIDADES}
_PERIODICIDADE_POR_CHAVE['unica'] = 'Única'

DIMENSAO_POR_URI = {str(OBJ[n]): n for n in ('Pessoa', 'Lugar', 'Tempo', 'Evento')}


def _dimensao(tipo):
    """`tipo` do JSON ({tipo, uri}, URI ou nome) -> (nome, URI)."""
    if isinstance(tipo, dict):
        tipo = tipo.get('uri') or tipo.get('tipo') or ''
    tipo = str(tipo or '').strip()
    if tipo in DIMENSAO_POR_URI:
        return DIMENSAO_POR_URI[tipo], tipo
    uri = DIMENSOES_VALIDAS.get(tipo.lower())
    if uri:
        nome = uri.split(':')[-1]
        return nome, str(OBJ[nome])
    raise VocabularioInvalido(
        f"Tipo de dimensão inválido: '{tipo}'. Use Pessoa, Lugar, Tempo ou Evento.")


def _coordenadas(texto):
    """'lat, lon' -> (lat, lon) já validados."""
    partes = texto.split(',')
    if len(partes) != 2:
        raise VocabularioInvalido(
            f"Coordenadas inválidas: '{texto}'. Use 'latitude, longitude' (ex.: -16.68, -49.25).")
    lat = converter_numero(partes[0], -90, 90)
    lon = converter_numero(partes[1], -180, 180)
    return lat, lon


def _confirmar_lugar(repo, valor):
    """URI (ou id) de um Lugar do repositório -> termo SPARQL. Levanta
    VocabularioInvalido se não for um Lugar cadastrado."""
    termo = termo_recurso(valor)
    resposta = sparql_select(repo, f"""{get_prefix()}
        {prefixo_repo(repo)}
        ASK {{ {termo} a obj:Lugar . }}
    """)
    resposta.raise_for_status()
    if not resposta.json().get('boolean'):
        raise VocabularioInvalido(f"'{valor}' não é um Lugar cadastrado neste repositório.")
    return termo


def _termo_basico(repo, tipo_valor, texto):
    if tipo_valor == 'data':
        return literal_tipado(*converter_data(texto))
    if tipo_valor == 'lugar':
        return _confirmar_lugar(repo, texto)
    if tipo_valor == 'periodicidade':
        valor = _PERIODICIDADE_POR_CHAVE.get(texto.lower())
        if not valor:
            raise VocabularioInvalido(
                f"Periodicidade inválida: '{texto}'. Use {', '.join(PERIODICIDADES)}.")
        return _literal(valor)
    return _literal(texto)


def _dados_basicos(data, dimensao, repo):
    """Devolve (propriedades a apagar, triplas a inserir sem o sujeito).

    Propriedades de outras dimensões são sempre apagadas: limpam o que
    sobrou de uma troca de tipo.
    """
    apagar, inserir = [], []
    for campo, (dimensoes, propriedade, tipo_valor) in CAMPOS_BASICOS.items():
        texto = '' if data.get(campo) is None else str(data.get(campo)).strip()
        if dimensao not in dimensoes:
            if texto:
                raise VocabularioInvalido(f"O campo '{campo}' não vale para {dimensao}.")
            apagar.append(propriedade)
            apagar.extend(TERMOS_ANTIGOS.get(propriedade, []))
            continue
        if campo not in data:
            continue
        apagar.append(propriedade)
        apagar.extend(TERMOS_ANTIGOS.get(propriedade, []))
        if texto:
            try:
                inserir.append(f'<{propriedade}> {_termo_basico(repo, tipo_valor, texto)}')
            except VocabularioInvalido as e:
                raise VocabularioInvalido(f'{campo}: {e}')

    texto = str(data.get('coordenadas') or '').strip()
    if dimensao != 'Lugar':
        if texto:
            raise VocabularioInvalido(f"O campo 'coordenadas' não vale para {dimensao}.")
        apagar.extend(PROPRIEDADES_COORDENADAS)
    elif 'coordenadas' in data:
        apagar.extend(PROPRIEDADES_COORDENADAS)
        if texto:
            lat, lon = _coordenadas(texto)
            inserir.append(f'<{WGS84.lat}> {literal_tipado(lat, str(XSD.decimal))}')
            inserir.append(f'<{WGS84.long}> {literal_tipado(lon, str(XSD.decimal))}')
    return apagar, inserir


@dimapi_app.route('/list', methods=['GET', 'POST'])
def list():
    try:
        data = request.get_json()
        if 'keyword' not in data:
            return jsonify({"error": "Invalid input", "message": "Expected JSON with 'keyword' field"}), 400
        if not data.get('repository'):
            return jsonify({"error": 'Invalid input', "message": "Expected JSON with 'repository' "}), 400

        repo = data['repository']
        tipo = data.get('type')
        if tipo:
            dimensoes = DIMENSOES_VALIDAS.get(str.lower(tipo))
            if not dimensoes:
                return jsonify({
                    "error": "Invalid input",
                    "message": f"'type' inválido. Use um de: {', '.join(DIMENSOES_VALIDAS)}"
                }), 400
        else:
            dimensoes = ', '.join(DIMENSOES_VALIDAS.values())

        keyword_normalizado = _literal(normalizar_acentos(data['keyword']))
        sparql_query = prefixo_repo(repo) + ' ' + get_sparq_dim() \
            .replace('%keyword_normalizado%', keyword_normalizado) \
            .replace('%dimensoes%', dimensoes)
        return resposta_fuseki(sparql_select(repo, sparql_query))

    except Exception as e:
        return erro_requisicao(e)


@dimapi_app.route('/listall', methods=['GET', 'POST'])
def list_all():
    try:
        data = request.get_json()
        if not data.get('repository'):
            return jsonify({"error": 'Invalid input', "message": "Expected JSON with 'repository' "}), 400
        if 'type' not in data:
            return jsonify({"error": "Invalid input", "message": "Expected JSON with 'type' field"}), 400

        repo = data['repository']
        sparql_query = prefixo_repo(repo) + ' ' + get_sparq_all() \
            .replace('%keyword%', escapar_literal_sparql(data.get('keyword', ''))) \
            .replace('%tipo%', FILTRO_POR_TIPO.get(data['type'], ''))
        return resposta_fuseki(sparql_select(repo, sparql_query))

    except Exception as e:
        return erro_requisicao(e)


@dimapi_app.route('/create', methods=['POST'])
@escrita_required
def create():
    try:
        data = request.get_json()
        required_fields = ['descricao', 'titulo', 'resumo', 'tipo', 'repository']
        for field in required_fields:
            if field not in data:
                return jsonify({"error": "Invalid input", "message": f"Expected JSON with '{field}' field"}), 400

        repo = data['repository']
        dimensao, tipo = _dimensao(data['tipo'])
        object_id = str(uuid.uuid4())
        sujeito = f':{object_id}'

        _, basicos = _dados_basicos(data, dimensao, repo)
        pares = preparar_valores(data.get('vocabulario'), [tipo])

        tem_relacao_part = f':temRelacao {", ".join(f"<{validar_uri_sparql(r)}>" for r in data["temRelacao"])}' if data.get("temRelacao") else ''
        associated_media_part = f'schema:associatedMedia {", ".join(f"<{validar_uri_sparql(u)}>" for u in data["associatedMedia"])}' if data.get("associatedMedia") else ''

        parts = [
            f'rdf:type <{tipo}>',
            'rdf:type obj:ObjetoDimensional',
            f'obj:dimensao <{tipo}>',
            f'dc:description {_literal(data["descricao"])}',
            f'dc:abstract {_literal(data["resumo"])}',
            f'dc:title {_literal(data["titulo"])}',
            tem_relacao_part,
            associated_media_part,
        ] + basicos
        parts_joined = ' ;\n                '.join(p for p in parts if p.strip())

        operacoes = [f"""INSERT DATA {{
                {sujeito} {parts_joined} .
            }}"""] + operacoes_valores(sujeito, pares)
        sparql_query = f"""{get_prefix()}
            {prefixo_repo(repo)}
            """ + ' ;\n'.join(operacoes)
        return resposta_fuseki(
            sparql_update(repo, sparql_query),
            {"message": "Objeto digital adicionado com sucesso", "id": object_id},
        )

    except Exception as e:
        return erro_requisicao(e)


@dimapi_app.route('/update', methods=['PUT', 'POST'])
@escrita_required
def update():
    """Atualiza título, resumo, descrição, tipo de dimensão, dados básicos
    e valores do vocabulário. Trocar o tipo apaga os dados básicos que não
    valem para o novo tipo."""
    try:
        data = request.get_json()
        required_fields = ['descricao', 'titulo', 'resumo', 'id', 'repository', 'tipo']
        for field in required_fields:
            if field not in data:
                return jsonify({"error": "Invalid input", "message": f"Expected JSON with '{field}' field"}), 400

        repo = data['repository']
        object_id = data['id']
        objeto_uri = termo_recurso(object_id)
        dimensao, tipo = _dimensao(data['tipo'])

        apagar, basicos = _dados_basicos(data, dimensao, repo)
        pares = preparar_valores(data.get('vocabulario'), [tipo])

        principal = f"""DELETE {{
                {objeto_uri} dc:description ?oldDescription .
                {objeto_uri} dc:abstract ?oldAbstract .
                {objeto_uri} dc:title ?oldTitle .
                {objeto_uri} rdf:type ?oldDimensao .
                {objeto_uri} obj:dimensao ?oldDimensaoProp .
            }}
            INSERT {{
                {objeto_uri} dc:description {_literal(data['descricao'])} ;
                    dc:abstract {_literal(data['resumo'])} ;
                    dc:title {_literal(data['titulo'])} ;
                    rdf:type <{tipo}> ;
                    rdf:type obj:ObjetoDimensional ;
                    obj:dimensao <{tipo}> .
            }}
            WHERE {{
                OPTIONAL {{ {objeto_uri} dc:description ?oldDescription . }}
                OPTIONAL {{ {objeto_uri} dc:abstract ?oldAbstract . }}
                OPTIONAL {{ {objeto_uri} dc:title ?oldTitle . }}
                OPTIONAL {{
                    {objeto_uri} rdf:type ?oldDimensao .
                    FILTER(?oldDimensao IN (obj:Pessoa, obj:Lugar, obj:Tempo, obj:Evento))
                }}
                OPTIONAL {{ {objeto_uri} obj:dimensao ?oldDimensaoProp . }}
            }}"""
        operacoes = [principal]
        operacoes += [f'DELETE WHERE {{ {objeto_uri} <{p}> ?valorAntigo . }}' for p in apagar]
        if basicos:
            operacoes.append('INSERT DATA { ' + objeto_uri + ' ' + ' ;\n    '.join(basicos) + ' . }')
        operacoes += operacoes_valores(objeto_uri, pares)

        sparql_query = f"""{get_prefix()}
{prefixo_repo(repo)}
""" + ' ;\n'.join(operacoes)
        return resposta_fuseki(
            sparql_update(repo, sparql_query),
            {"message": "Objeto atualizado com sucesso", "id": object_id},
        )

    except Exception as e:
        return erro_requisicao(e)
