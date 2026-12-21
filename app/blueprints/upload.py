from flask import Blueprint, request, jsonify, current_app, send_from_directory
import os, uuid, shutil, hashlib
from werkzeug.utils import secure_filename
from .auth import escrita_required
from ..consultas import get_prefix
from .sparql_escape import escapar_literal_sparql
from app.fuseki_utils import sparql_select, sparql_update, prefixo_repo, termo_recurso

uploadapp = Blueprint('uploadapi', __name__)


def _triplas_midia(objeto_id, midias):
    return '\n'.join(
        f'{termo_recurso(objeto_id)} schema:associatedMedia "{escapar_literal_sparql(m)}" .'
        for m in midias
    )


def registrar_midias(repo, objeto_id, midias):
    """Grava schema:associatedMedia do objeto para cada caminho/link."""
    if not midias:
        return None
    return sparql_update(repo, f"""{get_prefix()}
        {prefixo_repo(repo)}
        INSERT DATA {{ {_triplas_midia(objeto_id, midias)} }}""")


def remover_registro_midia(repo, objeto_id, midia):
    return sparql_update(repo, f"""{get_prefix()}
        {prefixo_repo(repo)}
        DELETE DATA {{ {_triplas_midia(objeto_id, [midia])} }}""")


def objeto_no_repositorio(repo, objeto_id):
    """A pasta de mídias é por objeto, não por repositório: só deixa mexer
    nela se o objeto existir no repositório em que o usuário pode gravar."""
    resposta = sparql_select(repo, f"""{prefixo_repo(repo)}
        ASK {{ {termo_recurso(objeto_id)} ?p ?o }}""")
    return resposta.status_code == 200 and resposta.json().get('boolean') is True


def sha256_arquivo(caminho, chunk_size=8192):
    hasher = hashlib.sha256()
    with open(caminho, 'rb') as f:
        for chunk in iter(lambda: f.read(chunk_size), b''):
            hasher.update(chunk)
    return hasher.hexdigest()


def sha256_upload(file_storage, chunk_size=8192):
    hasher = hashlib.sha256()
    file_storage.stream.seek(0)
    for chunk in iter(lambda: file_storage.stream.read(chunk_size), b''):
        hasher.update(chunk)
    file_storage.stream.seek(0)
    return hasher.hexdigest()


@uploadapp.route('/midias/<objeto_id>/<filename>', methods=['GET'])
def get_midia(objeto_id, filename):
    upload_folder = current_app.config.get('UPLOAD_FOLDER')
    objeto_folder = os.path.join(upload_folder, secure_filename(str(objeto_id)))
    safe_filename = secure_filename(filename)

    if not os.path.isfile(os.path.join(objeto_folder, safe_filename)):
        return jsonify({'error': 'Arquivo não encontrado'}), 404

    return send_from_directory(objeto_folder, safe_filename)

@uploadapp.route('/upload', methods=['POST'])
@escrita_required
def upload():
    # Obtém o ID do objeto a partir do formulário
    objeto_id = request.form.get('objetoId')
    repository = request.form.get('repository')
    links = request.form.getlist('links')
    arquivos = request.files.getlist('midias')    
    
    if not objeto_id:
        return jsonify({'error': 'ID do objeto não fornecido'}), 400
    if not objeto_no_repositorio(repository, objeto_id):
        return jsonify({'error': 'Objeto não encontrado nesse repositório'}), 404

    upload_folder = current_app.config.get('UPLOAD_FOLDER')
    objeto_folder = os.path.join(upload_folder, secure_filename(str(objeto_id)))
    os.makedirs(objeto_folder, exist_ok=True)

    # Verifica se arquivos foram enviados e se estão válidos (não vazios)
    arquivos_validos = [file for file in arquivos if file and file.filename.strip() != '']

    # Verifica se há ao menos um link ou ao menos um arquivo válido
    if not arquivos_validos and len(links) == 0:
        return jsonify({'error': 'Nenhuma mídia ou link enviado'}), 400

    # Verifica se todas as extensões são permitidas antes de salvar qualquer arquivo
    allowed_extensions = current_app.config.get('ALLOWED_EXTENSIONS', set())
    for file in arquivos_validos:
        extensao = os.path.splitext(file.filename)[1].lower().lstrip('.')
        if extensao not in allowed_extensions:
            return jsonify({
                'error': f'Extensão "{extensao}" não permitida para o arquivo "{file.filename}"',
                'extensoes_permitidas': sorted(allowed_extensions)
            }), 400

    # Verifica duplicidade de conteúdo dentro do mesmo objeto (ignora a subpasta "excluidos")
    hashes_existentes = {
        sha256_arquivo(os.path.join(objeto_folder, nome))
        for nome in os.listdir(objeto_folder)
        if os.path.isfile(os.path.join(objeto_folder, nome))
    }
    for file in arquivos_validos:
        file_hash = sha256_upload(file)
        if file_hash in hashes_existentes:
            return jsonify({
                'error': f'O arquivo "{file.filename}" é idêntico a um arquivo já existente nesse objeto'
            }), 409
        hashes_existentes.add(file_hash)

    midias = []
    for file in arquivos_validos:
        nome_original, extensao = os.path.splitext(file.filename)
        prefixo = uuid.uuid4().hex[:8]
        filename = secure_filename(f"{prefixo}_{nome_original}{extensao.lower()}")
        file_path = os.path.join(objeto_folder, filename)
        file.save(file_path)
        midias.append(file_path.replace("\\", "/"))

    midias.extend(link.strip() for link in links if link and link.strip())

    response = registrar_midias(repository, objeto_id, midias)
    if response is not None and response.status_code != 200:
        return jsonify({'error': response.status_code, 'message': response.text}), 502

    return jsonify({
        'message': 'Mídias adicionadas!'
    }), 200


@uploadapp.route('/remove', methods=['POST'])
@escrita_required
def remove_file():
    # Obtém o ID do objeto a partir do formulário
    data = request.get_json()
    objeto_id = data['objetoId']
    repository = data['repositorio']
    file_name = secure_filename(data['file'] or '')
    
    if not objeto_id:
        return jsonify({'error': 'ID do objeto não fornecido'}), 400
    if not objeto_no_repositorio(repository, objeto_id):
        return jsonify({'error': 'Objeto não encontrado nesse repositório'}), 404

    upload_folder = current_app.config.get('UPLOAD_FOLDER')
    objeto_folder = os.path.join(upload_folder, secure_filename(str(objeto_id)))
    pasta_excluidos = os.path.join(objeto_folder, "excluidos")
    
    if not os.path.exists(pasta_excluidos):
        os.makedirs(pasta_excluidos)


    destino_path = os.path.join(pasta_excluidos, file_name)

    if file_name:

        file_path = os.path.join(objeto_folder, file_name)
        #os.remove (file_path)
        try:
            shutil.move(file_path, destino_path)
        except:
            ()
        response = remover_registro_midia(repository, objeto_id, file_path.replace("\\", "/"))
        if response.status_code != 200:
            return jsonify({'error': response.status_code, 'message': response.text}), response.status_code

    return jsonify({
        'message': 'Arquivos excluído com sucesso!'
    }), 200