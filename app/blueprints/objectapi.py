import uuid

from flask import Blueprint, request, jsonify

from ..consultas import get_sparq_obj, get_prefix
from ..blueprints.auth import escrita_required
from .sparql_escape import escapar_literal_sparql, escapar_id_sparql, validar_uri_sparql
from app.fuseki_utils import (
    sparql_select, sparql_update, resposta_fuseki, erro_requisicao,
    prefixo_repo, termo_recurso,
)
from app.vocabulario import normalizar_tipo_fisico, preparar_valores, operacoes_valores

objectapi_app = Blueprint('objectapi_app', __name__)


def _literal(valor):
    return '"' + escapar_literal_sparql(valor) + '"'


def _tipos_fisicos(data):
    """URIs (na ontologia) dos tipos físicos enviados; aceita os nomes
    antigos do front (ex.: MuseuLogico)."""
    return [normalizar_tipo_fisico(t) for t in (data.get('tipoFisicoAbreviado') or [])]


def _tipos_fisicos_gravados(repo, objeto_uri):
    consulta = f"""{get_prefix()}
        {prefixo_repo(repo)}
        SELECT ?t WHERE {{ {objeto_uri} obj:tipoFisico ?t . }}
    """
    resposta = sparql_select(repo, consulta)
    resposta.raise_for_status()
    tipos = []
    for b in resposta.json().get('results', {}).get('bindings', []):
        try:
            tipos.append(normalizar_tipo_fisico(b['t']['value']))
        except ValueError:
            pass  # valor antigo fora da lista: não tem perfil
    return tipos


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
@escrita_required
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
        tipos = _tipos_fisicos(data)
        tipo_fisico_part = f'obj:tipoFisico {", ".join(f"<{t}>" for t in tipos)}' if tipos else ''
        pares = preparar_valores(data.get('vocabulario'), tipos)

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

        operacoes = [f"""INSERT DATA {{
                :{object_id} rdf:type obj:ObjetoFisico ;
                {parts_joined} .
            }}"""] + operacoes_valores(f':{object_id}', pares)
        sparql_query = f"""{get_prefix()}
            {prefixo_repo(repo)}
            """ + ' ;\n'.join(operacoes)
        return resposta_fuseki(
            sparql_update(repo, sparql_query),
            {"message": "Objeto digital adicionado com sucesso", "id": object_id},
        )

    except Exception as e:
        return erro_requisicao(e)


@objectapi_app.route('/delete', methods=['DELETE'])
@escrita_required
def excluir_objeto():
    """Exclui um objeto (físico ou dimensional): remove as triplas em que
    ele é sujeito e as ligações de outros objetos que apontam para ele."""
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
            }} ;
            DELETE WHERE {{
                ?s ?p {termo_recurso(objeto_id)} .
            }}
        """
        return resposta_fuseki(
            sparql_update(repo, sparql_query),
            {"message": "Objeto excluído com sucesso", "id": objeto_id},
        )

    except Exception as e:
        return erro_requisicao(e)


@objectapi_app.route('/update', methods=['PUT', 'POST'])
@escrita_required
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

        # tipoFisicoAbreviado ausente: mantém os tipos gravados;
        # lista (mesmo vazia): substitui.
        troca_tipos = 'tipoFisicoAbreviado' in data
        tipos = _tipos_fisicos(data) if troca_tipos else None

        pares = []
        if data.get('vocabulario'):
            if tipos is None:
                tipos = _tipos_fisicos_gravados(repo, objeto_uri)
            pares = preparar_valores(data['vocabulario'], tipos)

        apagar_tipo = f'{objeto_uri} obj:tipoFisico ?oldTipo .' if troca_tipos else ''
        onde_tipo = f'OPTIONAL {{ {objeto_uri} obj:tipoFisico ?oldTipo . }}' if troca_tipos else ''
        inserir_tipo = (f'{objeto_uri} obj:tipoFisico {", ".join(f"<{t}>" for t in tipos)} .'
                        if troca_tipos and tipos else '')

        principal = f"""DELETE {{
                {objeto_uri} dc:description ?oldDescription .
                {objeto_uri} dc:abstract ?oldAbstract .
                {objeto_uri} dc:title ?oldTitle .
                {apagar_tipo}
            }}
            INSERT {{
                {objeto_uri} rdf:type obj:ObjetoFisico ;
                    dc:description {_literal(data["descricao"])} ;
                    dc:abstract {_literal(data["resumo"])} ;
                    dc:title {_literal(data["titulo"])} .
                {inserir_tipo}
            }}
            WHERE {{
                OPTIONAL {{ {objeto_uri} dc:description ?oldDescription . }}
                OPTIONAL {{ {objeto_uri} dc:abstract ?oldAbstract . }}
                OPTIONAL {{ {objeto_uri} dc:title ?oldTitle . }}
                {onde_tipo}
            }}"""
        sparql_query = f"""{get_prefix()}
            {prefixo_repo(repo)}
            """ + ' ;\n'.join([principal] + operacoes_valores(objeto_uri, pares))
        return resposta_fuseki(
            sparql_update(repo, sparql_query),
            {"message": "Objeto atualizado com sucesso", "id": object_id},
        )

    except Exception as e:
        return erro_requisicao(e)
