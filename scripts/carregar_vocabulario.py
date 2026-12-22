"""Carrega ontology/vocabulario.ttl no dataset `vocabulario` do Fuseki.

Uso:
    python scripts/carregar_vocabulario.py            # simulação: confere o arquivo e mostra a diferença
    python scripts/carregar_vocabulario.py --apply    # substitui o conteúdo do dataset

O arquivo é a fonte da verdade: --apply troca TODO o conteúdo do dataset
pelo do arquivo. Antes de gravar, o arquivo é conferido (sintaxe Turtle e
estrutura dos perfis). Se o dataset não existir, --apply o cria pela API
de administração do Fuseki; se ela exigir senha, informe
FUSEKI_ADMIN_USER e FUSEKI_ADMIN_PASSWORD (ou crie o dataset `vocabulario`
pela interface do Fuseki e rode de novo).

O backend guarda o vocabulário em memória por 5 minutos: as mudanças
aparecem no site em até 5 minutos (ou ao reiniciar o container).
"""
import argparse
import os
from pathlib import Path

import fuseki_scripts  # noqa: F401  (ajusta o sys.path e carrega o .env)

import requests
from rdflib import Graph, URIRef
from rdflib.compare import to_isomorphic, graph_diff
from rdflib.namespace import RDF, SH

from app.config_loader import load_config
from app.vocabulario import GV, TIPOS_DADO

ARQUIVO_PADRAO = Path(__file__).resolve().parent.parent / 'ontology' / 'vocabulario.ttl'
DATASET = 'vocabulario'


def conferir(grafo):
    """Lista de problemas na estrutura dos perfis ([] = tudo certo)."""
    problemas = []
    for perfil in grafo.subjects(RDF.type, SH.NodeShape):
        if grafo.value(perfil, SH.targetClass) is None:
            problemas.append(f'{perfil}: perfil sem sh:targetClass')
        for forma in grafo.objects(perfil, SH.property):
            caminho = grafo.value(forma, SH.path)
            if not isinstance(caminho, URIRef):
                problemas.append(f'{forma}: campo sem sh:path')
            if grafo.value(forma, SH.name) is None:
                problemas.append(f'{forma}: campo sem sh:name')
            tipo = grafo.value(forma, SH.datatype)
            if tipo is not None and tipo not in TIPOS_DADO:
                problemas.append(f'{forma}: sh:datatype {tipo} não é aceito pela API')
            situacao = grafo.value(forma, GV.situacao)
            if situacao is not None and str(situacao) not in ('ativo', 'inativo'):
                problemas.append(f'{forma}: gv:situacao "{situacao}" (use ativo ou inativo)')
    return problemas


def base_fuseki():
    return load_config()['fuseki_url'].rstrip('/')


def autenticacao():
    usuario = os.getenv('FUSEKI_ADMIN_USER')
    return (usuario, os.getenv('FUSEKI_ADMIN_PASSWORD', '')) if usuario else None


def ler_dataset():
    """Grafo atual do dataset, ou None se ele não existir.

    Usa GET: para um dataset que não existe, o Fuseki repassa a requisição
    à interface web, que responde 404 ao GET mas 405 ao POST."""
    resposta = requests.get(f'{base_fuseki()}/{DATASET}/query',
                            params={'query': 'CONSTRUCT { ?s ?p ?o } WHERE { ?s ?p ?o }'},
                            headers={'Accept': 'text/turtle'}, auth=autenticacao())
    if resposta.status_code in (404, 405):
        return None
    resposta.raise_for_status()
    grafo = Graph()
    # .content, não .text: o Fuseki manda text/turtle sem charset, e aí o
    # requests decodifica como ISO-8859-1 (acentos viram "Ã¡"). Turtle é
    # sempre UTF-8.
    grafo.parse(data=resposta.content, format='turtle')
    return grafo


def criar_dataset():
    resposta = requests.post(f'{base_fuseki()}/$/datasets',
                             data={'dbName': DATASET, 'dbType': 'tdb2'}, auth=autenticacao())
    if resposta.status_code in (401, 403):
        raise SystemExit(
            'O Fuseki pediu autenticação para criar o dataset. Informe FUSEKI_ADMIN_USER e '
            f'FUSEKI_ADMIN_PASSWORD, ou crie o dataset "{DATASET}" pela interface do Fuseki.')
    resposta.raise_for_status()


def gravar(conteudo_turtle):
    resposta = requests.put(f'{base_fuseki()}/{DATASET}/data?default',
                            data=conteudo_turtle.encode('utf-8'),
                            headers={'Content-Type': 'text/turtle; charset=utf-8'},
                            auth=autenticacao())
    resposta.raise_for_status()


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--apply', action='store_true', help='grava no Fuseki')
    parser.add_argument('--arquivo', default=str(ARQUIVO_PADRAO))
    args = parser.parse_args()

    conteudo = Path(args.arquivo).read_text(encoding='utf-8')
    novo = Graph()
    novo.parse(data=conteudo, format='turtle')
    problemas = conferir(novo)
    perfis = len(set(novo.subjects(RDF.type, SH.NodeShape)))
    campos = len(set(novo.objects(None, SH.property)))
    propriedades = len(set(novo.objects(None, SH.path)))
    print(f'Arquivo: {args.arquivo}')
    print(f'  {len(novo)} triplas, {perfis} perfis, {campos} campos ({propriedades} propriedades)')
    if problemas:
        print('\nProblemas no arquivo (nada foi gravado):')
        for p in problemas:
            print(f'  - {p}')
        raise SystemExit(1)

    print(f'Dataset: {base_fuseki()}/{DATASET}')
    atual = ler_dataset()
    if atual is None:
        print('  não existe ainda; será criado.')
        incluidas, removidas = len(novo), 0
    else:
        _, so_atual, so_novo = graph_diff(to_isomorphic(atual), to_isomorphic(novo))
        incluidas, removidas = len(so_novo), len(so_atual)
        print(f'  hoje tem {len(atual)} triplas')
    print(f'\nDiferença: {incluidas} triplas a incluir, {removidas} a remover.')

    if not args.apply:
        print('Simulação: nada foi gravado. Rode com --apply para gravar.')
        return
    if atual is not None and incluidas == 0 and removidas == 0:
        print('Nada a fazer: o dataset já está igual ao arquivo.')
        return
    if atual is None:
        criar_dataset()
    gravar(conteudo)
    gravado = ler_dataset()
    print(f'Gravado: o dataset agora tem {len(gravado)} triplas.')


if __name__ == '__main__':
    main()
