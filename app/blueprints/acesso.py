import sqlite3

from flask import Blueprint, request, jsonify
from werkzeug.security import generate_password_hash, check_password_hash

from app import usuarios_db
from ..blueprints.repositorios import obter_repositorio_por_nome
from ..blueprints.auth import admin_required
from ..consultas import slugificar

acessoapp = Blueprint('acessoapp', __name__)

MENSAGEM_LOGIN_INVALIDO = 'Usuário ou senha inválidos para esse repositório'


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
