from flask import Blueprint, request, jsonify

from ..consultas import get_sparq_class
from .auth import escrita_required
from .sparql_escape import escapar_literal_sparql, escapar_id_sparql, validar_uri_sparql
from app.fuseki_utils import (
    sparql_select, sparql_update, resposta_fuseki, erro_requisicao, prefixo_repo,
)

classapi_app = Blueprint('classapi_app', __name__)

_PREFIXOS = """
    PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
    PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
    PREFIX owl: <http://www.w3.org/2002/07/owl#>
"""

_ORDENACOES = {'class', 'label', 'description', 'subclassof'}


def _campos_obrigatorios(data, campos):
    for campo in campos:
        if campo not in data:
            return jsonify({"error": "Invalid input", "message": f"Expected JSON with '{campo}' field"}), 400
    return None


def _id_classe(label):
    return escapar_id_sparql(label.replace(" ", "_"))


@classapi_app.route('/list', methods=['POST', 'GET'])
def list():
    try:
        data = request.get_json()
        erro = _campos_obrigatorios(data, ['keyword', 'repository'])
        if erro:
            return erro
        if not data['repository']:
            return jsonify({"error": 'Invalid input', "message": "Expected JSON with 'repository' "}), 400

        orderby = data.get('orderby', 'class')
        if orderby not in _ORDENACOES:
            return jsonify({"error": "Invalid input",
                            "message": f"'orderby' inválido. Use um de: {', '.join(sorted(_ORDENACOES))}"}), 400

        repo = data['repository']
        sparql_query = get_sparq_class() \
            .replace('%keyword%', escapar_literal_sparql(data['keyword'])) \
            .replace('%orderby%', orderby)
        return resposta_fuseki(sparql_select(repo, sparql_query))

    except Exception as e:
        return erro_requisicao(e)


@classapi_app.route('/adicionar_classe', methods=['POST'])
@escrita_required
def adicionar_classe():
    try:
        data = request.get_json()
        erro = _campos_obrigatorios(data, ['label', 'comment', 'subclassof', 'repository'])
        if erro:
            return erro

        repo = data['repository']
        sparql_query = f"""{_PREFIXOS}
            {prefixo_repo(repo)}
            INSERT DATA {{
                :{_id_classe(data['label'])} rdf:type owl:Class ;
                    rdfs:label "{escapar_literal_sparql(data['label'])}" ;
                    rdfs:comment "{escapar_literal_sparql(data['comment'])}" ;
                    rdfs:subClassOf :{escapar_id_sparql(data['subclassof'])} .
            }}
        """
        return resposta_fuseki(
            sparql_update(repo, sparql_query),
            {"message": "Classe adicionada com sucesso", "id": data['label']},
        )

    except Exception as e:
        return erro_requisicao(e)


@classapi_app.route('/alterar_classe', methods=['POST'])
@escrita_required
def alterar_classe():
    try:
        data = request.get_json()
        erro = _campos_obrigatorios(data, ['label', 'comment', 'subclassof', 'repository'])
        if erro:
            return erro

        repo = data['repository']
        classe = f":{_id_classe(data['label'])}"
        sparql_query = f"""{_PREFIXOS}
            {prefixo_repo(repo)}
            DELETE WHERE {{
                {classe} rdfs:label ?oldLabel ;
                    rdfs:comment ?oldComment ;
                    rdfs:subClassOf ?oldSubclass .
            }};
            INSERT DATA {{
                {classe} rdf:type owl:Class ;
                    rdfs:label "{escapar_literal_sparql(data['label'])}" ;
                    rdfs:comment "{escapar_literal_sparql(data['comment'])}" ;
                    rdfs:subClassOf :{escapar_id_sparql(data['subclassof'])} .
            }}
        """
        return resposta_fuseki(
            sparql_update(repo, sparql_query),
            {"message": "Classe alterada com sucesso", "id": data['label']},
        )

    except Exception as e:
        return erro_requisicao(e)


@classapi_app.route('/excluir_classe', methods=['DELETE', 'POST'])
@escrita_required
def excluir_classe():
    try:
        data = request.get_json()
        erro = _campos_obrigatorios(data, ['label', 'repository'])
        if erro:
            return erro

        repo = data['repository']
        class_uri = validar_uri_sparql(data['label'])
        if verificar_existencia_classe(class_uri, repo):
            return jsonify({"error": "Classe não pode ser excluída",
                            "message": "Existem registros relacionados a essa classe"}), 400

        sparql_query = f"""{_PREFIXOS}
            DELETE WHERE {{
                <{class_uri}> ?p ?o .
            }}
        """
        return resposta_fuseki(
            sparql_update(repo, sparql_query),
            {"message": "Classe excluída com sucesso", "id": data['label']},
        )

    except Exception as e:
        return erro_requisicao(e)


def verificar_existencia_classe(class_uri, repo):
    """True se alguma classe é subclasse de `class_uri`."""
    response = sparql_select(repo, f"""{_PREFIXOS}
        ASK {{ ?s rdfs:subClassOf <{validar_uri_sparql(class_uri)}> . }}
    """)
    if response.status_code != 200:
        raise Exception(f"SPARQL query failed: {response.status_code} {response.text}")
    return response.json()['boolean']
