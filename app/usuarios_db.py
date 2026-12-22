"""
Usuários, permissões e sessões de login, em SQLite.

Antes ficavam no dataset `usuarios` do Fuseki, junto com os dados do
acervo. Aqui eles ficam num banco relacional separado: as consultas usam
parâmetros (sem risco de injeção), o e-mail é único, cada repositório
de um usuário é uma linha (comparação exata, não "contém") e a troca de
token é uma transação.

O caminho do arquivo vem de GUARA_DB_PATH (padrão: dados/guara.db na
raiz do projeto). Em produção, aponte para um volume persistente.
"""
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

VALIDADE_SESSAO = timedelta(hours=24)

# Namespace usado nas URIs dos usuários no Fuseki. Mantido para que
# g.user_uri continue com o mesmo formato de antes.
NAMESPACE_USUARIOS = "https://guara.ueg.br/fuseki/usuarios#"

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS usuarios (
    id          INTEGER PRIMARY KEY,
    slug        TEXT NOT NULL UNIQUE,
    username    TEXT NOT NULL,
    email       TEXT NOT NULL UNIQUE COLLATE NOCASE,
    senha_hash  TEXT NOT NULL,
    permissao   TEXT NOT NULL,
    criado_em   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS usuario_repositorio (
    usuario_id   INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    repositorio  TEXT NOT NULL,          -- slug do repositório (ex.: festas_populares)
    PRIMARY KEY (usuario_id, repositorio)
);

CREATE TABLE IF NOT EXISTS sessoes (
    token       TEXT PRIMARY KEY,
    usuario_id  INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    validade    TEXT NOT NULL,
    criado_em   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessoes_usuario ON sessoes(usuario_id);
"""


def caminho_banco():
    padrao = Path(__file__).resolve().parent.parent / 'dados' / 'guara.db'
    return Path(os.getenv('GUARA_DB_PATH', str(padrao)))


@contextmanager
def conexao():
    """Abre o banco (criando as tabelas se preciso) dentro de uma
    transação: commit no fim, rollback se der exceção."""
    caminho = caminho_banco()
    caminho.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(caminho)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    try:
        con.executescript(_ESQUEMA)
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def _agora():
    return datetime.now().isoformat()


def uri_usuario(slug):
    return NAMESPACE_USUARIOS + slug


def _repositorios(con, usuario_id):
    linhas = con.execute(
        "SELECT repositorio FROM usuario_repositorio WHERE usuario_id = ? ORDER BY repositorio",
        (usuario_id,))
    return [linha['repositorio'] for linha in linhas]


def _como_dict(con, linha):
    if linha is None:
        return None
    usuario = dict(linha)
    usuario['repositorios'] = _repositorios(con, usuario['id'])
    usuario['uri'] = uri_usuario(usuario['slug'])
    return usuario


# ---------------------------------------------------------------------------
# Usuários
# ---------------------------------------------------------------------------

def buscar_por_email(email):
    with conexao() as con:
        linha = con.execute("SELECT * FROM usuarios WHERE email = ?", (email,)).fetchone()
        return _como_dict(con, linha)


def buscar_por_slug(slug):
    with conexao() as con:
        linha = con.execute("SELECT * FROM usuarios WHERE slug = ?", (slug,)).fetchone()
        return _como_dict(con, linha)


def listar_usuarios():
    with conexao() as con:
        linhas = con.execute("SELECT * FROM usuarios ORDER BY slug").fetchall()
        return [_como_dict(con, linha) for linha in linhas]


def criar_usuario(slug, username, email, senha_hash, permissao, repositorios):
    """Cria o usuário. Levanta sqlite3.IntegrityError se o slug ou o
    e-mail já existirem."""
    with conexao() as con:
        cursor = con.execute(
            "INSERT INTO usuarios (slug, username, email, senha_hash, permissao, criado_em) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (slug, username, email, senha_hash, permissao, _agora()))
        usuario_id = cursor.lastrowid
        con.executemany(
            "INSERT OR IGNORE INTO usuario_repositorio (usuario_id, repositorio) VALUES (?, ?)",
            [(usuario_id, repo) for repo in repositorios])
        return usuario_id


def vincular_repositorios(usuario_id, repositorios):
    """Dá ao usuário acesso a mais repositórios (ignora os que ele já tem)."""
    with conexao() as con:
        con.executemany(
            "INSERT OR IGNORE INTO usuario_repositorio (usuario_id, repositorio) VALUES (?, ?)",
            [(usuario_id, repo) for repo in repositorios])


def desvincular_repositorio(usuario_id, repositorio):
    """Tira do usuário o acesso a um repositório. True se ele tinha."""
    with conexao() as con:
        return con.execute(
            "DELETE FROM usuario_repositorio WHERE usuario_id = ? AND repositorio = ?",
            (usuario_id, repositorio)).rowcount > 0


def usuarios_do_repositorio(repositorio):
    """Usuários com acesso ao repositório (sem a senha)."""
    with conexao() as con:
        linhas = con.execute(
            "SELECT u.id, u.slug, u.username, u.email, u.permissao FROM usuarios u "
            "JOIN usuario_repositorio r ON r.usuario_id = u.id "
            "WHERE r.repositorio = ? ORDER BY u.username COLLATE NOCASE",
            (repositorio,)).fetchall()
        return [dict(linha) for linha in linhas]


def definir_senha(slug, senha_hash):
    """Troca a senha e encerra as sessões abertas do usuário."""
    with conexao() as con:
        linha = con.execute("SELECT id FROM usuarios WHERE slug = ?", (slug,)).fetchone()
        if linha is None:
            return False
        con.execute("UPDATE usuarios SET senha_hash = ? WHERE id = ?", (senha_hash, linha['id']))
        con.execute("DELETE FROM sessoes WHERE usuario_id = ?", (linha['id'],))
        return True


def remover_usuario(slug):
    with conexao() as con:
        return con.execute("DELETE FROM usuarios WHERE slug = ?", (slug,)).rowcount > 0


# ---------------------------------------------------------------------------
# Sessões
# ---------------------------------------------------------------------------

def criar_sessao(usuario_id):
    """Gera um token novo para o usuário, substituindo os anteriores
    (mesmo comportamento de antes: um token por usuário)."""
    token = str(uuid.uuid4())
    validade = datetime.now() + VALIDADE_SESSAO
    with conexao() as con:
        con.execute("DELETE FROM sessoes WHERE usuario_id = ? OR validade < ?",
                    (usuario_id, _agora()))
        con.execute(
            "INSERT INTO sessoes (token, usuario_id, validade, criado_em) VALUES (?, ?, ?, ?)",
            (token, usuario_id, validade.isoformat(), _agora()))
    return token, validade


def validar_token(token):
    """Usuário dono do token, se o token existir e não tiver expirado;
    senão None."""
    if not token:
        return None
    with conexao() as con:
        linha = con.execute(
            "SELECT u.*, s.validade AS validade_sessao FROM sessoes s "
            "JOIN usuarios u ON u.id = s.usuario_id WHERE s.token = ?",
            (token,)).fetchone()
        if linha is None:
            return None
        if datetime.fromisoformat(linha['validade_sessao']) < datetime.now():
            con.execute("DELETE FROM sessoes WHERE token = ?", (token,))
            return None
        return _como_dict(con, linha)
