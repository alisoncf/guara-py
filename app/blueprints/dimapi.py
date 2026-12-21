import uuid

from flask import Blueprint, request, jsonify

from ..consultas import get_sparq_all, get_sparq_dim, get_prefix, normalizar_acentos
from ..blueprints.auth import token_required
from .sparql_escape import escapar_literal_sparql, validar_uri_sparql
from app.fuseki_utils import (
    sparql_select, sparql_update, resposta_fuseki, erro_requisicao,
    prefixo_repo, termo_recurso,
)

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


def _coordenadas(texto):
    """'lat, lon' -> (lat, lon). Levanta ValueError se mal formatado."""
    lat, lon = texto.split(',')
    return lat.strip(), lon.strip()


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
@token_required
def create():
    try:
        data = request.get_json()
        required_fields = ['descricao', 'titulo', 'resumo', 'tipo', 'repository']
        for field in required_fields:
            if field not in data:
                return jsonify({"error": "Invalid input", "message": f"Expected JSON with '{field}' field"}), 400

        repo = data['repository']
        tipo = validar_uri_sparql(data['tipo']['uri'])
        object_id = str(uuid.uuid4())

        coord = ''
        if data.get('coordenadas'):
            lat, lon = _coordenadas(data['coordenadas'])
            coord = f'geo:lat {_literal(lat)}; geo:lon {_literal(lon)};'

        tem_relacao_part = f':temRelacao {", ".join(f"<{validar_uri_sparql(r)}>" for r in data["temRelacao"])}' if data.get("temRelacao") else ''
        associated_media_part = f'schema:associatedMedia {", ".join(f"<{validar_uri_sparql(u)}>" for u in data["associatedMedia"])}' if data.get("associatedMedia") else ''

        parts = [
            f'dc:description {_literal(data["descricao"])}',
            f'dc:abstract {_literal(data["resumo"])}',
            f'dc:title {_literal(data["titulo"])}',
            tem_relacao_part,
            associated_media_part,
        ]
        parts_joined = ' ;\n                '.join(p for p in parts if p.strip())

        sparql_query = f"""{get_prefix()}
            {prefixo_repo(repo)}
            INSERT DATA {{
                :{object_id} rdf:type <{tipo}> ;
                rdf:type obj:ObjetoDimensional ;
                {coord}
                obj:dimensao <{tipo}> ;
                {parts_joined} .
            }}
        """
        return resposta_fuseki(
            sparql_update(repo, sparql_query),
            {"message": "Objeto digital adicionado com sucesso", "id": object_id},
        )

    except Exception as e:
        return erro_requisicao(e)


@dimapi_app.route('/update', methods=['PUT', 'POST'])
@token_required
def update():
    try:
        data = request.get_json()
        required_fields = ['descricao', 'titulo', 'resumo', 'id', 'repository', 'tipo']
        for field in required_fields:
            if field not in data:
                return jsonify({"error": "Invalid input", "message": f"Expected JSON with '{field}' field"}), 400

        repo = data['repository']
        object_id = data['id']
        objeto_uri = termo_recurso(object_id)

        delete_block = f"""
            {objeto_uri} dc:description ?oldDescription ;
                dc:title ?oldTitle ;
                dc:abstract ?oldAbstract .
        """
        insert_block = f"""
            {objeto_uri}
                dc:description {_literal(data['descricao'])} ;
                dc:abstract {_literal(data['resumo'])} ;
                dc:title {_literal(data['titulo'])} ;
        """
        where_block = f"""
            OPTIONAL {{ {objeto_uri} dc:description ?oldDescription . }}
            OPTIONAL {{ {objeto_uri} dc:title ?oldTitle . }}
            OPTIONAL {{ {objeto_uri} dc:abstract ?oldAbstract . }}
        """

        if data.get('coordenadas'):
            try:
                lat, lon = _coordenadas(data['coordenadas'])
                # geo:lon (e não geo:long): é o que o create grava e o
                # que a listagem (get_sparq_dim) lê. Versões antigas
                # gravavam geo:long; ele é removido aqui também.
                delete_block += f"""
                    {objeto_uri} geo:lat ?oldLat ; geo:lon ?oldLon ; geo:long ?oldLong .
                """
                insert_block += f"""
                    geo:lat {_literal(lat)} ;
                    geo:lon {_literal(lon)} .
                """
                where_block += f"""
                    OPTIONAL {{ {objeto_uri} geo:lat ?oldLat . }}
                    OPTIONAL {{ {objeto_uri} geo:lon ?oldLon . }}
                    OPTIONAL {{ {objeto_uri} geo:long ?oldLong . }}
                """
            except ValueError:
                pass  # coordenadas mal formatadas: atualiza o resto

        sparql_query = f"""{get_prefix()}
{prefixo_repo(repo)}
DELETE {{ {delete_block} }}
INSERT {{ {insert_block} }}
WHERE {{ {where_block} }}
"""
        return resposta_fuseki(
            sparql_update(repo, sparql_query),
            {"message": "Objeto atualizado com sucesso", "id": object_id},
        )

    except Exception as e:
        return erro_requisicao(e)
