from flask import Blueprint, request, jsonify

from .sparql_escape import escapar_literal_sparql, validar_uri_sparql
from ..consultas import get_prefix
from ..blueprints.auth import escrita_required
from app.fuseki_utils import (
    sparql_select, sparql_update, resposta_fuseki, erro_requisicao,
    prefixo_repo, termo_recurso,
)

relationapi_app = Blueprint('relationapi_app', __name__)

ONDE = 'http://guara.ueg.br/ontologias/v1/objetos#onde'


def _conferir_lugar_maior(repo, objeto, termo_valor):
    """obj:onde entre dois lugares quer dizer "está contido em". Recusa
    (ValueError -> 400) um lugar dentro de si mesmo ou um ciclo: o lugar
    maior não pode estar contido, direta ou indiretamente, no lugar menor."""
    resposta = sparql_select(repo, f"""{get_prefix()}
        {prefixo_repo(repo)}
        SELECT ?mesmo ?ciclo WHERE {{
            {objeto} a obj:Lugar . {termo_valor} a obj:Lugar .
            BIND({objeto} = {termo_valor} AS ?mesmo)
            BIND(EXISTS {{ {termo_valor} obj:onde* {objeto} }} AS ?ciclo)
        }}""")
    resposta.raise_for_status()
    linhas = resposta.json()['results']['bindings']
    if not linhas:
        return  # não são dois lugares: onde comum
    if linhas[0]['ciclo']['value'] == 'true':
        if linhas[0]['mesmo']['value'] == 'true':
            raise ValueError('Um lugar não pode estar contido em si mesmo.')
        raise ValueError('Esse lugar já está contido no lugar atual: a ligação formaria um ciclo.')


def _campos_obrigatorios(data, campos):
    for campo in campos:
        if campo not in data:
            return jsonify({"error": "Invalid input", "message": f"Expected JSON with '{campo}' field"}), 400
    return None


@relationapi_app.route('/list', methods=['GET', 'POST'])
def list():
    """Lista as relações diretas e inversas de um objeto."""
    try:
        data = request.get_json()
        erro = _campos_obrigatorios(data, ['keyword', 'repository', 'id'])
        if erro:
            return erro
        if not data['repository']:
            return jsonify({"error": 'Invalid input', "message": "Expected JSON with 'repository' "}), 400

        repo = data['repository']
        objeto = termo_recurso(data['id'])

        sparql_query = get_prefix() + f"""
            SELECT ?id ?propriedade ?valor ?direcao
                (IF(isURI(?valor), "URI", "Literal") AS ?tipo_recurso)
                ?titulo
                ?tipoDimensao
                (STRAFTER(STR(?valor), "#") AS ?objAssociado)
            WHERE {{
                {{
                    # Relações diretas
                    ?id ?propriedade ?valor .
                    FILTER(?id = {objeto})
                    BIND("direta" AS ?direcao)
                }}
                UNION
                {{
                    # Relações inversas
                    ?valor ?propriedade ?id .
                    FILTER(?id = {objeto})
                    BIND("inversa" AS ?direcao)
                }}
                OPTIONAL {{
                    ?valor dc:title ?titulo .
                    FILTER(isURI(?valor))
                }}
                OPTIONAL {{
                    ?valor obj:dimensao ?tipoDimensao .
                }}
            }}
        """
        # termo_recurso pode gerar ":id", então o prefixo do repositório
        # precisa estar declarado.
        sparql_query = prefixo_repo(repo) + '\n' + sparql_query
        return resposta_fuseki(sparql_select(repo, sparql_query))

    except Exception as e:
        return erro_requisicao(e)


@relationapi_app.route('/add', methods=['POST'])
@escrita_required
def add():
    """Adiciona a tripla (objeto, propriedade, valor)."""
    try:
        data = request.get_json()
        erro = _campos_obrigatorios(data, ['id', 'propriedade', 'valor', 'repository', 'tipo_recurso'])
        if erro:
            return erro

        repo = data['repository']
        objeto = termo_recurso(data['id'])
        propriedade = validar_uri_sparql(data['propriedade'])
        valor = data['valor'] + data.get('complemento', '')

        if str.lower(data['tipo_recurso']) == 'uri':
            termo_valor = f"<{validar_uri_sparql(valor)}>"
        else:
            termo_valor = f'"{escapar_literal_sparql(valor)}"'

        if propriedade == ONDE and termo_valor.startswith('<'):
            _conferir_lugar_maior(repo, objeto, termo_valor)

        sparql_query = f"""{get_prefix()}
            {prefixo_repo(repo)}
            INSERT DATA {{
                {objeto} <{propriedade}> {termo_valor} .
            }}"""
        return resposta_fuseki(
            sparql_update(repo, sparql_query),
            {"message": "Relação adicionada com sucesso", "id": data['id']},
        )

    except Exception as e:
        return erro_requisicao(e)


@relationapi_app.route('/remove', methods=['POST', 'DELETE'])
@escrita_required
def remove():
    """Remove a relação (objeto, propriedade, valor) enviada pelo front.

    Funciona para valor URI ou literal (compara pelo texto) e para as duas
    direções que /list mostra: objeto -> valor e valor -> objeto.
    """
    try:
        data = request.get_json()
        erro = _campos_obrigatorios(data, ['id', 'propriedade', 'valor', 'repository'])
        if erro:
            return erro

        repo = data['repository']
        objeto = termo_recurso(data['id'])
        propriedade = validar_uri_sparql(data['propriedade'])
        valor = f'"{escapar_literal_sparql(data["valor"])}"'

        sparql_query = f"""{get_prefix()}
            {prefixo_repo(repo)}
            DELETE {{ ?s <{propriedade}> ?o }}
            WHERE {{
                {{
                    BIND({objeto} AS ?s)
                    ?s <{propriedade}> ?o .
                    FILTER(STR(?o) = {valor})
                }}
                UNION
                {{
                    BIND({objeto} AS ?o)
                    ?s <{propriedade}> ?o .
                    FILTER(STR(?s) = {valor})
                }}
            }}"""
        return resposta_fuseki(
            sparql_update(repo, sparql_query),
            {"message": "Relação removida com sucesso", "id": data['id']},
        )

    except Exception as e:
        return erro_requisicao(e)
