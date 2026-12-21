"""Rotas públicas (somente leitura) do vocabulário.

GET /vocabulario                    perfis ativos, cada um com seus campos
GET /vocabulario?tipos=a,b          campos do formulário de um objeto com
                                    esses tipos, herdados incluídos
GET /vocabulario?inativos=1         inclui perfis e campos inativos
GET /vocabulario/valores?objetoId=&repositorio=
                                    valores do vocabulário gravados no objeto
"""
from flask import Blueprint, request, jsonify

from app.fuseki_utils import sparql_select, erro_requisicao, prefixo_repo, termo_recurso
from app.vocabulario import (
    OBJ, VocabularioIndisponivel, campos_para_tipos, listar_perfis,
    normalizar_tipo_fisico, valores_do_objeto, TIPOS_FISICOS,
)
from .sparql_escape import validar_uri_sparql

vocabularioapi_app = Blueprint('vocabularioapi_app', __name__)

DIMENSOES = {'pessoa': 'Pessoa', 'lugar': 'Lugar', 'tempo': 'Tempo', 'evento': 'Evento'}


def _expandir_tipo(tipo):
    """Aceita a URI completa ou um nome curto ('Museologico', 'MuseuLogico',
    'Pessoa')."""
    if '://' in tipo:
        return validar_uri_sparql(tipo)
    if tipo.lower() in DIMENSOES:
        return str(OBJ[DIMENSOES[tipo.lower()]])
    if tipo.split(':')[-1] in TIPOS_FISICOS:
        return normalizar_tipo_fisico(tipo)
    return str(OBJ[tipo])


def _indisponivel(e):
    return jsonify({"error": "VocabularioIndisponivel", "message": str(e)}), 503


@vocabularioapi_app.route('/', methods=['GET'], strict_slashes=False)
def listar():
    try:
        inativos = request.args.get('inativos', '').lower() in ('1', 'true', 'sim')
        tipos = [t.strip() for t in request.args.get('tipos', '').split(',') if t.strip()]
        if tipos:
            return jsonify({"campos": campos_para_tipos([_expandir_tipo(t) for t in tipos], inativos)})
        return jsonify({"perfis": listar_perfis(inativos)})
    except VocabularioIndisponivel as e:
        return _indisponivel(e)
    except Exception as e:
        return erro_requisicao(e)


@vocabularioapi_app.route('/valores', methods=['GET'])
def valores():
    try:
        objeto_id = request.args.get('objetoId')
        repo = request.args.get('repositorio')
        if not objeto_id or not repo:
            return jsonify({"error": "Invalid input",
                            "message": "Informe 'objetoId' e 'repositorio'."}), 400

        consulta = f"""{prefixo_repo(repo)}
            SELECT ?p ?o WHERE {{
                {termo_recurso(objeto_id)} ?p ?o .
                FILTER(isLiteral(?o))
            }}
        """
        resposta = sparql_select(repo, consulta)
        if resposta.status_code != 200:
            return jsonify({"error": resposta.status_code, "message": resposta.text}), resposta.status_code
        bindings = resposta.json().get('results', {}).get('bindings', [])
        return jsonify({"valores": valores_do_objeto(bindings)})
    except VocabularioIndisponivel as e:
        return _indisponivel(e)
    except Exception as e:
        return erro_requisicao(e)
