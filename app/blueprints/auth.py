from functools import wraps

from flask import request, jsonify, g

from app import usuarios_db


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
