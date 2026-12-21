import os

import requests
from flask import Blueprint, request, jsonify, current_app
from werkzeug.utils import secure_filename

from ..consultas import get_sparq_repo, slugificar
from ..config_loader import load_config
from ..blueprints.auth import admin_required
from ..fuseki_utils import (
    DATASETS_INTERNOS,
    consultar_endpoint, atualizar_endpoint, sparql_update,
    resposta_fuseki, erro_requisicao,
)
from .sparql_escape import escapar_literal_sparql

repo_app = Blueprint('repo_app', __name__)
NAMESPACE_REPO = "https://guara.ueg.br/fuseki"


def criar_dataset_fuseki(nome_dataset, tipo_dataset='tdb2'):
    """Cria um dataset novo no Fuseki via API administrativa. Usa
    FUSEKI_ADMIN_USER/FUSEKI_ADMIN_PASSWORD (credenciais de admin do
    Fuseki, nunca hardcoded aqui) e o mesmo FUSEKI_BASE_URL usado para
    as demais conexões."""
    fuseki_admin_url = os.getenv('FUSEKI_BASE_URL', 'http://localhost:3030') + '/$/datasets'
    admin_user = os.getenv('FUSEKI_ADMIN_USER')
    admin_password = os.getenv('FUSEKI_ADMIN_PASSWORD')
    return requests.post(
        fuseki_admin_url,
        data={'dbName': nome_dataset, 'dbType': tipo_dataset},
        auth=(admin_user, admin_password)
    )


def seed_classe_acervo(uri_valor):
    """Cria a classe raiz 'Acervo' no dataset recém-criado de um
    repositório - sem ela, /classapi/adicionar_classe fica travado (exige
    'subclassof', ou seja, sempre precisa de uma classe-mãe já existente)
    e /fis/create também (exige 'colecao' apontando pra uma classe)."""
    response = sparql_update(uri_valor, f"""
        PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
        PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
        PREFIX owl: <http://www.w3.org/2002/07/owl#>
        PREFIX : <{uri_valor}#>
        INSERT DATA {{
            :Acervo rdf:type owl:Class ;
                    rdfs:label "Acervo" ;
                    rdfs:comment "Classe geral para o acervo" .
        }}
    """)
    response.raise_for_status()
    return response


def remover_registro_repositorio(repo_uri):
    """Reverte o INSERT do registro do repositório em repositoriosamigos -
    usado quando um passo posterior (criar o dataset) falha, pra não
    deixar um repositório 'fantasma' listado sem dataset por trás."""
    try:
        atualizar_endpoint(load_config().get('repo_update_url'),
                           f"DELETE WHERE {{ <{repo_uri}> ?p ?o }}")
    except requests.exceptions.RequestException:
        pass


def consultar_repositorios(nome=None):
    """Consulta os repositórios cadastrados. Com `nome`, traz só o de
    nome igual (sem diferenciar maiúsculas/minúsculas)."""
    filtro = ''
    if nome:
        filtro = f'FILTER(LCASE(STR(?nome)) = LCASE("{escapar_literal_sparql(nome)}"))'
    sparql_query = get_sparq_repo().replace("%filter%", filtro)
    return consultar_endpoint(load_config().get('repo_query_url'), sparql_query)


def obter_repositorio_por_nome(name):
    """Dados do repositório com esse nome, ou None se não existir."""
    if not name:
        return None
    response = consultar_repositorios(name)
    if response.status_code != 200:
        return None

    bindings = response.json().get("results", {}).get("bindings", [])
    if not bindings:
        return None

    repo = bindings[0]
    valor = lambda campo: repo.get(campo, {}).get("value", "")
    return {
        "nome": valor("nome"),
        "uri": valor("uri"),
        "contato": valor("contato"),
        "descricao": valor("descricao"),
        "responsavel": valor("responsavel"),
    }


@repo_app.route('/list', methods=['GET', 'POST'])
def list():
    """Lista os repositórios. Aceita ?name= para filtrar pelo nome."""
    try:
        return resposta_fuseki(consultar_repositorios(request.args.get('name')))
    except Exception as e:
        return erro_requisicao(e)


@repo_app.route('/create', methods=['POST'])
@admin_required
def create():
    try:
        data = request.get_json()

        # Validar os campos obrigatórios
        required_fields = ['uri', 'nome', 'contato', 'descricao', 'responsavel']
        for field in required_fields:
            if field not in data:
                return jsonify({"error": "Invalid input", "message": f"Expected JSON with '{field}' field"}), 400

        slug = slugificar(data['uri'])
        if slug in DATASETS_INTERNOS:
            return jsonify({"error": "Invalid input",
                            "message": f"'{slug}' é um nome reservado do sistema."}), 400
        uri_valor = f"{NAMESPACE_REPO}/{slug}"
        repo_uri = f"{NAMESPACE_REPO}/repositorios/{slug}"

        nome = escapar_literal_sparql(data['nome'])
        contato = escapar_literal_sparql(data['contato'])
        descricao = escapar_literal_sparql(data['descricao'])
        responsavel = escapar_literal_sparql(data['responsavel'])

        # Passo 1: cadastrar o repositório em repositoriosamigos.
        sparql_query = f"""
            PREFIX rpa:  <{NAMESPACE_REPO}/repositorios#>
            PREFIX rdf:  <http://www.w3.org/1999/02/22-rdf-syntax-ns#>

            INSERT DATA {{
                <{repo_uri}> rdf:type rpa:Repositorio ;
                                rpa:uri "{uri_valor}" ;
                                rpa:nome "{nome}" ;
                                rpa:contato "{contato}" ;
                                rpa:descricao "{descricao}" ;
                                rpa:responsavel "{responsavel}" .
            }}
        """
        response = atualizar_endpoint(load_config().get('repo_update_url'), sparql_query)
        if response.status_code != 200:
            return resposta_fuseki(response)

        # Passo 2: criar o dataset de verdade no Fuseki para o conteúdo
        # deste repositório (o passo 1 só cadastra o nome/descrição).
        dataset_response = criar_dataset_fuseki(slug)
        if dataset_response.status_code not in (200, 201):
            remover_registro_repositorio(repo_uri)
            return jsonify({
                "error": "DatasetCreationFailed",
                "message": f"Repositório não criado: falha ao criar o dataset no Fuseki "
                           f"({dataset_response.status_code}): {dataset_response.text}"
            }), 502

        # Passo 3: semear a classe raiz "Acervo" - sem ela não dá pra
        # criar nenhuma outra classe nem objeto físico nesse repositório.
        try:
            seed_classe_acervo(uri_valor)
        except requests.exceptions.RequestException as e:
            return jsonify({
                "message": "Repositório e dataset criados, mas falhou ao criar a classe "
                           "'Acervo' - crie manualmente antes de adicionar conteúdo.",
                "aviso": str(e),
                "uri": uri_valor,
                "slug": slug
            }), 200

        return jsonify({"message": "Repositório criado com sucesso", "uri": uri_valor, "slug": slug}), 200

    except Exception as e:
        return erro_requisicao(e)


@repo_app.route('/upload_avatar', methods=['POST'])
@admin_required
def upload_avatar():
    try:
        slug_bruto = request.form.get('uri')
        arquivo = request.files.get('avatar')

        if not slug_bruto:
            return jsonify({"error": "Invalid input", "message": "Expected form field 'uri'"}), 400
        if not arquivo or not arquivo.filename:
            return jsonify({"error": "Invalid input", "message": "Expected file field 'avatar'"}), 400

        slug = slugificar(slug_bruto)
        extensao = os.path.splitext(arquivo.filename)[1].lower().lstrip('.')
        allowed_extensions = current_app.config.get('ALLOWED_EXTENSIONS', set())
        if extensao not in allowed_extensions:
            return jsonify({
                "error": "Invalid input",
                "message": f'Extensão "{extensao}" não permitida',
                "extensoes_permitidas": sorted(allowed_extensions)
            }), 400

        upload_folder = current_app.config.get('UPLOAD_FOLDER')
        repo_folder = os.path.join(upload_folder, slug)
        os.makedirs(repo_folder, exist_ok=True)

        nome_arquivo = secure_filename(f"avatar.{extensao}")
        arquivo.save(os.path.join(repo_folder, nome_arquivo))

        avatar_path = f"/uploadapi/midias/{slug}/{nome_arquivo}"
        uri_valor = f"{NAMESPACE_REPO}/{slug}"

        sparql_query = f"""
            PREFIX rpa: <{NAMESPACE_REPO}/repositorios#>
            DELETE {{ ?repo rpa:avatar ?old }}
            INSERT {{ ?repo rpa:avatar "{escapar_literal_sparql(avatar_path)}" }}
            WHERE {{
                ?repo rpa:uri "{escapar_literal_sparql(uri_valor)}" .
                OPTIONAL {{ ?repo rpa:avatar ?old }}
            }}
        """
        return resposta_fuseki(
            atualizar_endpoint(load_config().get('repo_update_url'), sparql_query),
            {"message": "Avatar atualizado com sucesso", "avatar": avatar_path},
        )

    except Exception as e:
        return erro_requisicao(e)
