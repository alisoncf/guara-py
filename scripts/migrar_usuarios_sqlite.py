"""Copia os usuários do dataset `usuarios` do Fuseki para o SQLite.

Uso:
    python scripts/migrar_usuarios_sqlite.py            # simulação: só mostra o que faria
    python scripts/migrar_usuarios_sqlite.py --apply    # grava no SQLite

Lê o Fuseki em `user_query_url` (config.json) e grava no banco indicado
por GUARA_DB_PATH. Não altera nem apaga nada no Fuseki. Pode ser rodado
de novo: usuários que já existem no SQLite (mesmo slug ou e-mail) são
pulados.

Tokens de login antigos não são copiados: todos precisam entrar de novo.
Senhas em texto puro são convertidas em hash. Quando um usuário tem mais
de uma senha gravada, usa a primeira em hash (ou a primeira, se nenhuma
for hash) e avisa, para que a senha seja redefinida com
scripts/usuarios.py definir-senha.
"""
import argparse
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
load_dotenv()

import requests
from werkzeug.security import generate_password_hash

from app import usuarios_db
from app.config_loader import load_config
from app.consultas import slugificar

HASH_PREFIXES = ('scrypt:', 'pbkdf2:')

# O dataset é pequeno: lê todas as triplas e filtra aqui pelo nome local
# da propriedade, para funcionar mesmo que o namespace usado ao gravar
# tenha variado (ex.: .../fuseki/usuarios# ou .../ontologias/usuarios#).
CONSULTA = "SELECT ?s ?p ?o WHERE { ?s ?p ?o }"

PROPRIEDADES = {
    'mbox': 'email',
    'password': 'senha',
    'username': 'username',
    'repo': 'repo',
    'temPermissao': 'permissao',
}


def nome_local(uri):
    return uri.rsplit('#', 1)[-1].rsplit('/', 1)[-1]


def ler_usuarios_fuseki(query_url):
    response = requests.get(query_url, params={'query': CONSULTA},
                            headers={'Accept': 'application/sparql-results+json'})
    response.raise_for_status()

    usuarios = defaultdict(lambda: defaultdict(list))
    for b in response.json()['results']['bindings']:
        campo = PROPRIEDADES.get(nome_local(b['p']['value']))
        if campo:
            usuarios[b['s']['value']][campo].append(b['o']['value'])
    return usuarios


def escolher_senha(senhas):
    """(senha_hash, aviso)"""
    hashes = [s for s in senhas if s.startswith(HASH_PREFIXES)]
    escolhida = hashes[0] if hashes else senhas[0]
    aviso = None
    if len(senhas) > 1:
        aviso = f'{len(senhas)} senhas gravadas; usada uma delas - redefina a senha'
    if not escolhida.startswith(HASH_PREFIXES):
        escolhida = generate_password_hash(escolhida)
    return escolhida, aviso


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--apply', action='store_true', help='grava no SQLite')
    args = parser.parse_args()

    query_url = load_config().get('user_query_url')
    print(f'Lendo usuários de: {query_url}')
    print(f'Banco SQLite:      {usuarios_db.caminho_banco()}\n')

    origem = ler_usuarios_fuseki(query_url)
    contagem = defaultdict(int)

    for uri, dados in sorted(origem.items()):
        slug = slugificar(nome_local(uri))
        email = (dados['email'] or [''])[0].strip()
        if not email or not dados['senha']:
            print(f'[PULADO]  {slug}: sem e-mail ou senha')
            contagem['pulados'] += 1
            continue

        if usuarios_db.buscar_por_slug(slug) or usuarios_db.buscar_por_email(email):
            print(f'[JÁ EXISTE] {slug} <{email}>')
            contagem['existentes'] += 1
            continue

        senha_hash, aviso = escolher_senha(dados['senha'])
        repositorios = sorted({slugificar(r) for valor in dados['repo']
                               for r in valor.split(',') if r.strip()})
        username = (dados['username'] or [slug])[0]
        permissoes = dados['permissao'] or ['']
        if len(set(permissoes)) > 1:
            aviso = (aviso + '; ' if aviso else '') + f'várias permissões {permissoes}, usada a primeira'

        prefixo = '[OK]     ' if args.apply else '[SIMULAÇÃO]'
        print(f'{prefixo} {slug} <{email}> permissão={permissoes[0]} repositórios={repositorios}')
        if aviso:
            print(f'           atenção: {aviso}')
            contagem['avisos'] += 1

        if args.apply:
            usuarios_db.criar_usuario(slug, username, email, senha_hash,
                                      permissoes[0], repositorios)
        contagem['migrados'] += 1

    acao = 'migrados' if args.apply else 'seriam migrados'
    print(f"\n{contagem['migrados']} {acao}, {contagem['existentes']} já existiam, "
          f"{contagem['pulados']} pulados, {contagem['avisos']} com aviso.")
    if not args.apply:
        print('Rode com --apply para gravar.')


if __name__ == '__main__':
    main()
