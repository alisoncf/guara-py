import sqlite3

from flask import Blueprint, request, jsonify, g
from werkzeug.security import generate_password_hash, check_password_hash

from app import usuarios_db
from ..blueprints.repositorios import obter_repositorio_por_nome
from ..blueprints.auth import admin_required, token_required
from ..consultas import slugificar

acessoapp = Blueprint('acessoapp', __name__)

MENSAGEM_LOGIN_INVALIDO = 'Usuário ou senha inválidos para esse repositório'

SENHA_MINIMA = 8
SENHA_MAXIMA = 128


def _problema_senha(senha):
    """Mensagem se a senha nova não serve; None se serve."""
    if not isinstance(senha, str) or len(senha) < SENHA_MINIMA:
        return f'A senha nova precisa ter pelo menos {SENHA_MINIMA} caracteres.'
    if len(senha) > SENHA_MAXIMA:
        return f'A senha nova pode ter no máximo {SENHA_MAXIMA} caracteres.'
    if not senha.strip():
        return 'A senha nova não pode ser só espaços.'
    return None


def _trocar_senha(slug, senha_nova, nova_sessao_para=None):
    """Grava a senha (como hash) e encerra as sessões do usuário. Com
    nova_sessao_para (id do usuário), devolve uma sessão nova para quem
    trocou a própria senha continuar logado."""
    if not usuarios_db.definir_senha(slug, generate_password_hash(senha_nova)):
        return None
    resposta = {'message': 'Senha alterada. As sessões abertas foram encerradas.'}
    if nova_sessao_para is not None:
        token, validade = usuarios_db.criar_sessao(nova_sessao_para)
        resposta.update(token=token, validade=validade.isoformat())
    return resposta


def _slug_repositorio(uri, nome):
    """Slug do repositório escolhido na tela de login: o último trecho
    da URI (https://guara.ueg.br/fuseki/festas_populares ->
    festas_populares) ou, sem URI, o nome convertido em slug."""
    if uri:
        return uri.rstrip('/').rsplit('/', 1)[-1]
    return slugificar(nome or '')


def _lista_repositorios(valor):
    """'repo' pode vir como string ("a" ou "a,b") ou lista (["a", "b"])."""
    if isinstance(valor, str):
        valor = valor.split(',')
    return [slugificar(r) for r in valor if r and r.strip()]


@acessoapp.route('/login', methods=['POST'])
def login():
    data = request.get_json(silent=True) or {}
    email = data.get('email')
    password = data.get('password')
    name = data.get('name')

    try:
        usuario = usuarios_db.buscar_por_email(email or '')
        repo_slug = _slug_repositorio(data.get('repository'), name)
        if (usuario is None
                or repo_slug not in usuario['repositorios']
                or not check_password_hash(usuario['senha_hash'], password or '')):
            return jsonify({'message': MENSAGEM_LOGIN_INVALIDO}), 401

        token, validade = usuarios_db.criar_sessao(usuario['id'])

        return jsonify({
            'message': 'Login successful',
            'user': usuario['username'],
            'email': usuario['email'],
            'permissao': usuario['permissao'],
            'token': token,
            'repositorio': ','.join(usuario['repositorios']),
            'validade': validade.isoformat(),
            'repositorio_conectado': obter_repositorio_por_nome(name),
        }), 200

    except Exception as e:
        print('Erro no login:', e)
        return jsonify({'message': 'Erro interno ao processar o login'}), 500


@acessoapp.route('/add_user', methods=['POST'])
@admin_required
def add_curador():
    data = request.json
    required_fields = ['username', 'password', 'permissao', 'email', 'repo']
    for field in required_fields:
        if not data.get(field):
            return jsonify({'message': f"Campo '{field}' é obrigatório"}), 400

    username = data['username']
    email = data['email']
    repositorios = _lista_repositorios(data['repo'])

    # Se o e-mail já tem conta (ex.: curador criando um segundo
    # repositório), só vincula os repositórios novos; a senha e a
    # permissão da conta existente não mudam.
    existente = usuarios_db.buscar_por_email(email)
    if existente:
        usuarios_db.vincular_repositorios(existente['id'], repositorios)
        return jsonify({'message': 'Repositório vinculado ao usuário existente'}), 200

    try:
        usuarios_db.criar_usuario(
            slug=slugificar(username),
            username=username,
            email=email,
            senha_hash=generate_password_hash(data['password']),
            permissao=data['permissao'],
            repositorios=repositorios,
        )
    except sqlite3.IntegrityError:
        return jsonify({'message': f"Já existe um usuário com o nome '{username}'"}), 409

    return jsonify({'message': 'Curador added successfully'}), 201


@acessoapp.route('/senha', methods=['POST'])
@token_required
def alterar_minha_senha():
    """O próprio usuário troca a senha: confere a atual, grava a nova,
    encerra as outras sessões e devolve um token novo."""
    data = request.get_json(silent=True) or {}
    senha_atual = data.get('senha_atual') or ''
    senha_nova = data.get('senha_nova')

    if not check_password_hash(g.usuario['senha_hash'], senha_atual):
        return jsonify({'message': 'A senha atual não confere.'}), 400
    problema = _problema_senha(senha_nova)
    if problema:
        return jsonify({'message': problema}), 400
    if senha_nova == senha_atual:
        return jsonify({'message': 'A senha nova precisa ser diferente da atual.'}), 400

    resposta = _trocar_senha(g.usuario['slug'], senha_nova, nova_sessao_para=g.usuario['id'])
    return jsonify(resposta), 200


@acessoapp.route('/admin/senha', methods=['POST'])
@admin_required
def redefinir_senha():
    """O adm define uma senha nova para um usuário (identificado pelo
    slug) e encerra as sessões dele."""
    data = request.get_json(silent=True) or {}
    slug = (data.get('usuario') or '').strip()
    senha_nova = data.get('senha_nova')

    if not slug:
        return jsonify({'message': "Campo 'usuario' é obrigatório"}), 400
    problema = _problema_senha(senha_nova)
    if problema:
        return jsonify({'message': problema}), 400

    proprio = slug == g.usuario['slug']
    resposta = _trocar_senha(slug, senha_nova,
                             nova_sessao_para=g.usuario['id'] if proprio else None)
    if resposta is None:
        return jsonify({'message': 'Usuário não encontrado'}), 404
    return jsonify(resposta), 200
