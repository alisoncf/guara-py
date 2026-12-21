"""Administração dos usuários no SQLite.

Uso:
    python scripts/usuarios.py listar
    python scripts/usuarios.py definir-senha <slug>          # pede a senha nova
    python scripts/usuarios.py remover <slug> [--apply]       # sem --apply só mostra

O banco é o indicado por GUARA_DB_PATH (padrão: dados/guara.db).
"""
import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
load_dotenv()

from werkzeug.security import generate_password_hash

from app import usuarios_db


def listar(_args):
    usuarios = usuarios_db.listar_usuarios()
    if not usuarios:
        print('Nenhum usuário cadastrado.')
    for u in usuarios:
        print(f"{u['slug']:<20} {u['email']:<35} {u['permissao']:<10} {', '.join(u['repositorios'])}")


def definir_senha(args):
    senha = getpass.getpass('Senha nova: ')
    if not senha or senha != getpass.getpass('Repita a senha: '):
        sys.exit('As senhas não conferem.')
    if not usuarios_db.definir_senha(args.slug, generate_password_hash(senha)):
        sys.exit(f'Usuário não encontrado: {args.slug}')
    print('Senha alterada. As sessões abertas desse usuário foram encerradas.')


def remover(args):
    usuario = usuarios_db.buscar_por_slug(args.slug)
    if usuario is None:
        sys.exit(f'Usuário não encontrado: {args.slug}')
    if not args.apply:
        print(f"Seria removido: {usuario['slug']} <{usuario['email']}>. Rode com --apply para remover.")
        return
    usuarios_db.remover_usuario(args.slug)
    print(f"Removido: {usuario['slug']} <{usuario['email']}>")


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='comando', required=True)
    sub.add_parser('listar').set_defaults(func=listar)
    p = sub.add_parser('definir-senha')
    p.add_argument('slug')
    p.set_defaults(func=definir_senha)
    p = sub.add_parser('remover')
    p.add_argument('slug')
    p.add_argument('--apply', action='store_true')
    p.set_defaults(func=remover)
    args = parser.parse_args()
    args.func(args)


if __name__ == '__main__':
    main()
