import uuid

from flask import Blueprint, request, jsonify

from ..consultas import get_sparq_obj, get_prefix
from ..blueprints.auth import token_required
from .sparql_escape import escapar_literal_sparql, escapar_id_sparql, validar_uri_sparql
from app.fuseki_utils import (
    sparql_select, sparql_update, resposta_fuseki, erro_requisicao,
    prefixo_repo, termo_recurso,
)

objectapi_app = Blueprint('objectapi_app', __name__)


def _literal(valor):
    return '"' + escapar_literal_sparql(valor) + '"'


@objectapi_app.route('/list', methods=['POST', 'GET'])
def list():
    try:
        data = request.get_json()
        if 'keyword' not in data:
            return jsonify({"error": "Invalid input", "message": "Expected JSON with 'keyword' field"}), 400
        if not data.get('repository'):
            return jsonify({"error": 'Invalid input', "message": "Expected JSON with 'repository' "}), 400

        repo = data['repository']
        keyword = escapar_literal_sparql(data['keyword'])
        sparql_query = prefixo_repo(repo) + ' ' + get_sparq_obj().replace('%keyword%', keyword)
        return resposta_fuseki(sparql_select(repo, sparql_query))

    except Exception as e:
        return erro_requisicao(e)


@objectapi_app.route('/create', methods=['POST'])
@token_required
def create():
    try:
        data = request.get_json()
        required_fields = ['descricao', 'titulo', 'resumo', 'colecao', 'repository']
        for field in required_fields:
            if field not in data:
                return jsonify({"error": "Invalid input", "message": f"Expected JSON with '{field}' field"}), 400
        if data['titulo'] == '':
            return jsonify({"error": "Invalid input", "message": "Informe um nome/título"}), 400

        repo = data['repository']
        object_id = str(uuid.uuid4())
        colecao = escapar_id_sparql(data['colecao'].split('#')[-1]) if data['colecao'] else ''

        tem_relacao_part = f':temRelacao {", ".join(f"<{validar_uri_sparql(r)}>" for r in data["temRelacao"])}' if data.get("temRelacao") else ''
        associated_media_part = f'schema:associatedMedia {", ".join(f"<{validar_uri_sparql(u)}>" for u in data["associatedMedia"])}' if data.get("associatedMedia") else ''
        colecao_part = f'obj:colecao :{colecao}' if colecao else ''
        tipo_fisico_part = f'obj:tipoFisico {", ".join(f":{escapar_id_sparql(t)}" for t in data["tipoFisicoAbreviado"])}' if data.get("tipoFisicoAbreviado") else ''

        parts = [
            f'dc:description {_literal(data["descricao"])}',
            f'dc:abstract {_literal(data["resumo"])}',
            f'dc:title {_literal(data["titulo"])}',
            colecao_part,
            tem_relacao_part,
            associated_media_part,
            tipo_fisico_part,
        ]
        parts_joined = ' ;\n                '.join(p for p in parts if p.strip())

        sparql_query = f"""{get_prefix()}
            {prefixo_repo(repo)}
            INSERT DATA {{
                :{object_id} rdf:type obj:ObjetoFisico ;
                {parts_joined} .
            }}
        """
        return resposta_fuseki(
            sparql_update(repo, sparql_query),
            {"message": "Objeto digital adicionado com sucesso", "id": object_id},
        )

    except Exception as e:
        return erro_requisicao(e)


@objectapi_app.route('/delete', methods=['DELETE'])
@token_required
def excluir_objeto():
    """Exclui um objeto (físico ou dimensional): remove todas as triplas
    em que ele é sujeito."""
    try:
        data = request.get_json()
        if "id" not in data or "repository" not in data:
            return jsonify({"error": "Invalid input", "message": "Expected JSON with 'id' and 'repository' fields"}), 400

        repo = data["repository"]
        objeto_id = data["id"]
        sparql_query = f"""{get_prefix()}
            {prefixo_repo(repo)}
            DELETE WHERE {{
                {termo_recurso(objeto_id)} ?p ?o .
            }}
        """
        return resposta_fuseki(
            sparql_update(repo, sparql_query),
            {"message": "Objeto excluído com sucesso", "id": objeto_id},
        )

    except Exception as e:
        return erro_requisicao(e)


@objectapi_app.route('/update', methods=['PUT', 'POST'])
@token_required
def update():
    try:
        data = request.get_json()
        required_fields = ['id', 'descricao', 'titulo', 'resumo', 'colecao', 'repository']
        for field in required_fields:
            if field not in data:
                return jsonify({"error": "Invalid input", "message": f"Expected JSON with '{field}' field"}), 400

        repo = data['repository']
        object_id = data["id"]
        objeto_uri = termo_recurso(object_id)

        if not data.get("tipoFisicoAbreviado"):
            return jsonify({"message": "Nenhuma alteração enviada"}), 400

        tipo_fisico_part = 'obj:tipoFisico ' + ", ".join(
            f"obj:{escapar_id_sparql(tipo)}" for tipo in data["tipoFisicoAbreviado"])

        sparql_query = f"""{get_prefix()}
            {prefixo_repo(repo)}
            DELETE {{
                {objeto_uri} dc:description ?oldDescription;
                    dc:abstract ?oldAbstract;
                    dc:title ?oldTitle;
                    obj:tipoFisico ?oldTipo.
            }}
            INSERT {{
                {objeto_uri} rdf:type obj:ObjetoFisico ;
                    dc:description {_literal(data["descricao"])};
                    dc:abstract {_literal(data["resumo"])};
                    dc:title {_literal(data["titulo"])};
                    {tipo_fisico_part} .
            }}
            WHERE {{
                {objeto_uri} dc:description ?oldDescription;
                    dc:abstract ?oldAbstract;
                    dc:title ?oldTitle;
                    obj:tipoFisico ?oldTipo.
            }}
        """
        return resposta_fuseki(
            sparql_update(repo, sparql_query),
            {"message": "Objeto atualizado com sucesso", "id": object_id},
        )

    except Exception as e:
        return erro_requisicao(e)
