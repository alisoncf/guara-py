from functools import wraps

from flask import request, jsonify, g

from app import usuarios_db
from app.consultas import slugificar
from app.fuseki_utils import RepositorioInvalido, slug_repositorio


def token_required(f):
    """Exige um token de login válido (Authorization: Bearer <token>).

    Em caso de sucesso, deixa disponível em `g`:
      - g.usuario: dict com slug, username, email, permissao, repositorios
      - g.user_uri: URI do usuário (mesmo formato de antes)
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        token = request.headers.get('Authorization')
        if not token:
            return jsonify({'message': 'Token não fornecido'}), 401

        usuario = usuarios_db.validar_token(token.replace('Bearer ', '', 1).strip())
        if usuario is None:
            return jsonify({'message': 'Token inválido ou expirado'}), 403

        g.usuario = usuario
        g.user_uri = usuario['uri']
        return f(*args, **kwargs)
    return decorated_function


PERMISSAO_ADMIN = 'admin'


def admin_required(f):
    """Como token_required, mas só deixa passar usuários com permissão
    'admin' (403 para os demais)."""
    @wraps(f)
    @token_required
    def decorated_function(*args, **kwargs):
        if g.usuario.get('permissao') != PERMISSAO_ADMIN:
            return jsonify({'message': 'Apenas administradores podem fazer isso'}), 403
        return f(*args, **kwargs)
    return decorated_function


def pode_escrever(usuario, repo_uri):
    """Adm escreve em qualquer repositório do acervo; curador, só nos
    repositórios a que está vinculado. Levanta RepositorioInvalido se a
    URI não for de um repositório do acervo."""
    slug = slug_repositorio(repo_uri)
    if usuario.get('permissao') == PERMISSAO_ADMIN:
        return True
    vinculados = set(usuario.get('repositorios') or [])
    return slug in vinculados or slugificar(slug) in vinculados


def _repositorio_da_requisicao():
    """O repositório vem no JSON ('repository' ou 'repositorio') ou, no
    envio de mídias, no formulário."""
    dados = request.get_json(silent=True)
    if isinstance(dados, dict):
        for campo in ('repository', 'repositorio'):
            if dados.get(campo):
                return dados[campo]
    return request.form.get('repository') or request.form.get('repositorio')


def escrita_required(f):
    """Como token_required, e confere se o usuário pode gravar no
    repositório da requisição (400 se ausente ou inválido, 403 se não for
    um dos seus)."""
    @wraps(f)
    @token_required
    def decorated_function(*args, **kwargs):
        repo = _repositorio_da_requisicao()
        if not repo:
            return jsonify({'error': 'Invalid input',
                            'message': "Informe o repositório ('repository')."}), 400
        try:
            permitido = pode_escrever(g.usuario, repo)
        except RepositorioInvalido as e:
            return jsonify({'error': 'Invalid input', 'message': str(e)}), 400
        if not permitido:
            return jsonify({'message': 'Você não tem permissão para alterar esse repositório'}), 403
        return f(*args, **kwargs)
    return decorated_function
