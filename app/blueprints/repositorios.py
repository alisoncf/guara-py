import os
import re
from urllib.parse import urlparse

import requests
from flask import Blueprint, request, jsonify, current_app
from werkzeug.utils import secure_filename

from ..consultas import get_prefix, get_sparq_repo, slugificar
from ..config_loader import load_config
from app import usuarios_db
from ..blueprints.auth import admin_required
from ..fuseki_utils import (
    DATASETS_INTERNOS,
    consultar_endpoint, atualizar_endpoint, sparql_select, sparql_update,
    resposta_fuseki, erro_requisicao,
)
from .sparql_escape import escapar_literal_sparql

repo_app = Blueprint('repo_app', __name__)
NAMESPACE_REPO = "https://guara.ueg.br/fuseki"

# Licenças aceitas para o conteúdo de um repositório (dcterms:license no
# cadastro). Cada acervo escolhe a sua; o código do Guará é AGPL-3.0.
LICENCAS = {
    'https://creativecommons.org/publicdomain/zero/1.0/': 'CC0 1.0 (domínio público)',
    'https://creativecommons.org/licenses/by/4.0/': 'CC BY 4.0',
    'https://creativecommons.org/licenses/by-sa/4.0/': 'CC BY-SA 4.0',
    'https://creativecommons.org/licenses/by-nc/4.0/': 'CC BY-NC 4.0',
    'https://creativecommons.org/licenses/by-nc-sa/4.0/': 'CC BY-NC-SA 4.0',
    'https://creativecommons.org/licenses/by-nd/4.0/': 'CC BY-ND 4.0',
    'https://creativecommons.org/licenses/by-nc-nd/4.0/': 'CC BY-NC-ND 4.0',
}


def _licenca_informada(data):
    """URI da licença escolhida, '' para "não informada". ValueError se
    não for uma das LICENCAS."""
    licenca = str(data.get('licenca') or '').strip()
    if licenca and licenca not in LICENCAS:
        raise ValueError('Licença não reconhecida. Use uma das licenças Creative Commons da lista.')
    return licenca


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

        # Já cadastrado: recusa (antes, a falha ao criar o dataset desfazia
        # o cadastro - e apagava o cadastro do repositório que já existia).
        if _registro(slug) is not None:
            return jsonify({"error": "Conflict",
                            "message": f"Já existe um repositório com o identificador '{slug}'."}), 409
        licenca = _licenca_informada(data)
        licenca_part = f'; dct:license <{licenca}>' if licenca else ''
        nome = escapar_literal_sparql(data['nome'])
        contato = escapar_literal_sparql(data['contato'])
        descricao = escapar_literal_sparql(data['descricao'])
        responsavel = escapar_literal_sparql(data['responsavel'])

        # Passo 1: o dataset. Se já existe (criado no servidor, ou sem
        # cadastro), é usado como está; senão, é criado pela API de
        # administração do Fuseki. Vem antes do cadastro: se falhar, nada
        # fica cadastrado pela metade.
        existe = _dataset_existe(uri_valor)
        if existe is None:
            return jsonify({"error": "FusekiIndisponivel",
                            "message": "Não foi possível consultar o Fuseki. Tente de novo."}), 502
        if not existe:
            dataset_response = criar_dataset_fuseki(slug)
            if dataset_response.status_code not in (200, 201):
                return jsonify({
                    "error": "DatasetCreationFailed",
                    "message": (
                        f"O Fuseki não deixou a API criar o dataset ({dataset_response.status_code}). "
                        f"Crie-o no servidor e clique em Criar de novo: "
                        f"{comando_criar_dataset(slug)}"),
                    "comando_servidor": comando_criar_dataset(slug),
                    "slug": slug,
                }), 409 if dataset_response.status_code in (401, 403) else 502

        # Passo 2: cadastrar o repositório em repositoriosamigos.
        sparql_query = f"""
            PREFIX rpa:  <{NAMESPACE_REPO}/repositorios#>
            PREFIX rdf:  <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
            PREFIX dct:  <http://purl.org/dc/terms/>

            INSERT DATA {{
                <{repo_uri}> rdf:type rpa:Repositorio ;
                                rpa:uri "{uri_valor}" ;
                                rpa:nome "{nome}" ;
                                rpa:contato "{contato}" ;
                                rpa:descricao "{descricao}" ;
                                rpa:responsavel "{responsavel}" {licenca_part} .
            }}
        """
        response = atualizar_endpoint(load_config().get('repo_update_url'), sparql_query)
        if response.status_code != 200:
            return resposta_fuseki(response)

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


# ---------------------------------------------------------------------------
# Administração dos repositórios (só adm): situação, edição, curadores e
# remoção do cadastro. Os dados do Fuseki nunca são apagados por aqui.
# ---------------------------------------------------------------------------

def _slug_informado(data):
    """Slug a partir de 'slug' ou de 'uri' (https://guara.ueg.br/fuseki/x)."""
    bruto = str(data.get('slug') or data.get('uri') or '').strip().rstrip('/')
    slug = bruto.rsplit('/', 1)[-1]
    if not re.fullmatch(r'[A-Za-z0-9_-]+', slug) or slug in DATASETS_INTERNOS:
        raise ValueError('Repositório inválido.')
    return slug


def _datasets_fuseki():
    """Nomes dos datasets do Fuseki, ou None se a API de admin não respondeu."""
    try:
        resposta = requests.get(
            os.getenv('FUSEKI_BASE_URL', 'http://localhost:3030') + '/$/datasets',
            auth=(os.getenv('FUSEKI_ADMIN_USER'), os.getenv('FUSEKI_ADMIN_PASSWORD')),
            timeout=10)
        resposta.raise_for_status()
        return {d['ds.name'].strip('/') for d in resposta.json().get('datasets', [])}
    except (requests.exceptions.RequestException, ValueError, KeyError):
        return None


def _dataset_existe(uri_valor):
    """Se o dataset do repositório existe, por uma consulta comum (ASK) -
    a API de administração do Fuseki costuma aceitar só localhost. None se
    o Fuseki não respondeu."""
    try:
        r = sparql_select(uri_valor, 'ASK { }')
    except requests.exceptions.RequestException:
        return None
    if r.status_code == 200:
        return True
    # Dataset que não existe: o Fuseki repassa o pedido à interface web,
    # que responde 404 ao GET e 405 ao POST (ver carregar_vocabulario.py).
    if r.status_code in (404, 405):
        return False
    return None


def comando_criar_dataset(slug):
    """Comando para criar o dataset no próprio servidor do Fuseki (lá a
    API de administração aceita), com o mesmo caminho de FUSEKI_BASE_URL."""
    base = urlparse(os.getenv('FUSEKI_BASE_URL', 'http://localhost:3030'))
    porta = f':{base.port}' if base.port else ''
    url = f"{base.scheme}://localhost{porta}{base.path.rstrip('/')}/$/datasets"
    return f"curl -u <usuário-admin-do-fuseki> -d 'dbName={slug}&dbType=tdb2' {url}"


def _contagens(uri_valor):
    """Quantos objetos físicos e dimensionais o repositório tem."""
    consulta = get_prefix() + """
        SELECT (COUNT(DISTINCT ?f) AS ?fisicos) (COUNT(DISTINCT ?d) AS ?dimensionais)
        WHERE { { ?f a obj:ObjetoFisico } UNION { ?d a obj:ObjetoDimensional } }"""
    try:
        r = sparql_select(uri_valor, consulta)
        r.raise_for_status()
        linha = r.json()['results']['bindings'][0]
        return {k: int(linha.get(k, {}).get('value', 0)) for k in ('fisicos', 'dimensionais')}
    except (requests.exceptions.RequestException, ValueError, KeyError, IndexError):
        return None


def _registro(slug):
    """Cadastro do repositório (dict com nome etc.), ou None."""
    uri_valor = f"{NAMESPACE_REPO}/{slug}"
    r = consultar_repositorios()
    r.raise_for_status()
    for linha in r.json()['results']['bindings']:
        if linha.get('uri', {}).get('value') == uri_valor:
            return {k: v.get('value', '') for k, v in linha.items()}
    return None


@repo_app.route('/admin', methods=['GET'])
@admin_required
def situacao():
    """Repositórios cadastrados com a situação de cada um: se o dataset
    existe no Fuseki, quantos objetos tem e quem tem acesso. Também lista
    os datasets do Fuseki que não estão cadastrados."""
    try:
        r = consultar_repositorios()
        r.raise_for_status()
        # Só a API de administração lista os datasets; se ela recusar, a
        # lista dos sem cadastro fica de fora (o resto não depende dela).
        datasets = _datasets_fuseki()
        repositorios = []
        cadastrados = set()
        for linha in r.json()['results']['bindings']:
            valor = lambda campo: linha.get(campo, {}).get('value', '')
            uri_valor = valor('uri')
            slug = uri_valor.rstrip('/').rsplit('/', 1)[-1]
            cadastrados.add(slug)
            existe = _dataset_existe(uri_valor)
            repositorios.append({
                'slug': slug,
                'uri': uri_valor,
                'nome': valor('nome'),
                'descricao': valor('descricao'),
                'contato': valor('contato'),
                'responsavel': valor('responsavel'),
                'avatar': valor('avatar'),
                'licenca': valor('licenca'),
                'dataset_existe': existe,
                'contagens': _contagens(uri_valor) if existe else None,
                'curadores': [
                    {k: u[k] for k in ('slug', 'username', 'email', 'permissao')}
                    for u in usuarios_db.usuarios_do_repositorio(slug)
                ],
            })
        sem_cadastro = (sorted(datasets - cadastrados - DATASETS_INTERNOS)
                        if datasets is not None else None)
        return jsonify({'repositorios': repositorios, 'datasets_sem_cadastro': sem_cadastro,
                        'licencas': LICENCAS})
    except Exception as e:
        return erro_requisicao(e)


@repo_app.route('/update', methods=['POST', 'PUT'])
@admin_required
def atualizar():
    """Altera nome, descrição, contato, responsável e licença. O identificador
    (slug, URI) não muda: os dados e os objetos continuam onde estão."""
    try:
        data = request.get_json(silent=True) or {}
        slug = _slug_informado(data)
        nome = str(data.get('nome') or '').strip()
        if not nome:
            return jsonify({'error': 'Invalid input', 'message': 'Informe o nome.'}), 400
        if _registro(slug) is None:
            return jsonify({'error': 'NotFound', 'message': 'Repositório não cadastrado.'}), 404
        uri_valor = f"{NAMESPACE_REPO}/{slug}"
        licenca = _licenca_informada(data)
        campos = {
            'nome': nome,
            'descricao': str(data.get('descricao') or '').strip(),
            'contato': str(data.get('contato') or '').strip(),
            'responsavel': str(data.get('responsavel') or '').strip(),
        }
        apagar = ' '.join(f'?repo rpa:{c} ?{c} .' for c in campos)
        opcionais = ' '.join(f'OPTIONAL {{ ?repo rpa:{c} ?{c} . }}' for c in campos)
        inserir = ' '.join(f'?repo rpa:{c} "{escapar_literal_sparql(v)}" .'
                           for c, v in campos.items() if v)
        apagar += ' ?repo dct:license ?licenca .'
        opcionais += ' OPTIONAL { ?repo dct:license ?licenca . }'
        if licenca:
            inserir += f' ?repo dct:license <{licenca}> .'
        sparql_query = f"""
            PREFIX rpa: <{NAMESPACE_REPO}/repositorios#>
            PREFIX dct: <http://purl.org/dc/terms/>
            DELETE {{ {apagar} }}
            INSERT {{ {inserir} }}
            WHERE {{ ?repo rpa:uri "{escapar_literal_sparql(uri_valor)}" . {opcionais} }}
        """
        return resposta_fuseki(
            atualizar_endpoint(load_config().get('repo_update_url'), sparql_query),
            {'message': 'Repositório atualizado', 'slug': slug},
        )
    except Exception as e:
        return erro_requisicao(e)


@repo_app.route('/remove', methods=['POST'])
@admin_required
def remover():
    """Tira o repositório do cadastro e o acesso dos curadores a ele. Pede
    o nome do repositório em 'confirmacao'. O dataset no Fuseki NÃO é
    apagado: se existir, os dados ficam lá (apagá-los é tarefa do servidor)."""
    try:
        data = request.get_json(silent=True) or {}
        slug = _slug_informado(data)
        registro = _registro(slug)
        if registro is None:
            return jsonify({'error': 'NotFound', 'message': 'Repositório não cadastrado.'}), 404
        confirmacao = str(data.get('confirmacao') or '').strip().casefold()
        if confirmacao != registro.get('nome', '').strip().casefold():
            return jsonify({'error': 'Invalid input',
                            'message': 'Para confirmar, digite o nome do repositório.'}), 400
        uri_valor = f"{NAMESPACE_REPO}/{slug}"
        sparql_query = f"""
            PREFIX rpa: <{NAMESPACE_REPO}/repositorios#>
            DELETE {{ ?repo ?p ?o }}
            WHERE {{ ?repo rpa:uri "{escapar_literal_sparql(uri_valor)}" ; ?p ?o . }}
        """
        r = atualizar_endpoint(load_config().get('repo_update_url'), sparql_query)
        if r.status_code not in (200, 204):
            return resposta_fuseki(r)
        desvinculados = []
        for usuario in usuarios_db.usuarios_do_repositorio(slug):
            usuarios_db.desvincular_repositorio(usuario['id'], slug)
            desvinculados.append(usuario['username'])
        return jsonify({
            'message': 'Repositório removido do cadastro',
            'slug': slug,
            'curadores_desvinculados': desvinculados,
            'dataset_mantido': _dataset_existe(uri_valor),
        }), 200
    except Exception as e:
        return erro_requisicao(e)


@repo_app.route('/curadores/vincular', methods=['POST'])
@admin_required
def vincular_curador():
    """Dá a um usuário que já existe (pelo e-mail) acesso ao repositório.
    Para criar um usuário novo, use /acesso/add_user."""
    try:
        data = request.get_json(silent=True) or {}
        slug = _slug_informado(data)
        email = str(data.get('email') or '').strip()
        usuario = usuarios_db.buscar_por_email(email) if email else None
        if usuario is None:
            return jsonify({'error': 'NotFound',
                            'message': 'Nenhum usuário com esse e-mail. Crie um novo curador.'}), 404
        if _registro(slug) is None:
            return jsonify({'error': 'NotFound', 'message': 'Repositório não cadastrado.'}), 404
        usuarios_db.vincular_repositorios(usuario['id'], [slug])
        return jsonify({'message': f"{usuario['username']} agora tem acesso", 'slug': slug}), 200
    except Exception as e:
        return erro_requisicao(e)


@repo_app.route('/curadores/desvincular', methods=['POST'])
@admin_required
def desvincular_curador():
    """Tira de um usuário (pelo slug do usuário) o acesso ao repositório.
    A conta continua existindo."""
    try:
        data = request.get_json(silent=True) or {}
        slug = _slug_informado(data)
        usuario = usuarios_db.buscar_por_slug(str(data.get('usuario') or ''))
        if usuario is None:
            return jsonify({'error': 'NotFound', 'message': 'Usuário não encontrado.'}), 404
        if not usuarios_db.desvincular_repositorio(usuario['id'], slug):
            return jsonify({'error': 'NotFound',
                            'message': 'Esse usuário não tinha acesso a este repositório.'}), 404
        return jsonify({'message': f"{usuario['username']} não tem mais acesso", 'slug': slug}), 200
    except Exception as e:
        return erro_requisicao(e)
