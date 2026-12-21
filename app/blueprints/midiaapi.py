from flask import Blueprint, request, jsonify

from app.fuseki_utils import listar_midias_objeto, erro_requisicao

midiaapi_app = Blueprint('midiaapi_app', __name__)


@midiaapi_app.route('/list', methods=['GET'])
def listar_arquivos():
    objeto_id = request.args.get('objetoId')
    repo = request.args.get('repositorio')

    if not objeto_id:
        return jsonify({"error": "Invalid input", "message": "Expected 'objetoId' parameter"}), 400
    if not repo:
        return jsonify({"error": "Invalid input", "message": "Expected 'repositorio' parameter"}), 400

    try:
        return listar_midias_objeto(objeto_id, repo)
    except Exception as e:
        return erro_requisicao(e)
