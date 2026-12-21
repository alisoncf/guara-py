"""Unifica os nomes dos tipos físicos gravados nos objetos.

Antes da etapa 1 do vocabulário, /fis/create gravava o tipo físico no
namespace do repositório (`:MuseuLogico`) e /fis/update no da ontologia
(`obj:MuseuLogico`), com os nomes do front. Este script troca esses
valores pelo nome da ontologia (`obj:Museologico`,
`obj:ArquivisticoDocumental`, `obj:ImageticoSonoro`, ...).

Uso:
    python scripts/migrar_tipos_fisicos.py                  # simulação, todos os repositórios
    python scripts/migrar_tipos_fisicos.py --repo festas_populares
    python scripts/migrar_tipos_fisicos.py --apply          # grava

Pode ser rodado de novo: o que já está certo não muda. Valores que não
correspondem a nenhum dos 5 tipos são só listados.
"""
import argparse
import re

import fuseki_scripts

from app.vocabulario import TIPOS_FISICOS, OBJ
from app.blueprints.sparql_escape import validar_uri_sparql

CONSULTA = """
PREFIX obj: <http://guara.ueg.br/ontologias/v1/objetos#>
SELECT ?t (COUNT(DISTINCT ?s) AS ?n) WHERE { ?s obj:tipoFisico ?t . } GROUP BY ?t
"""


def plano(bindings):
    """[(valor atual, valor novo ou None, quantidade de objetos)]"""
    itens = []
    for b in bindings:
        atual = b['t']['value']
        n = int(b['n']['value'])
        local = re.split(r'[#:/]', atual)[-1]
        if b['t']['type'] != 'uri' or local not in TIPOS_FISICOS:
            itens.append((atual, None, n))
            continue
        novo = str(OBJ[TIPOS_FISICOS[local]])
        itens.append((atual, novo if novo != atual else '', n))
    return itens


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--apply', action='store_true', help='grava no Fuseki')
    parser.add_argument('--repo', help='só este repositório (URI ou slug)')
    args = parser.parse_args()

    total_mudar = 0
    for nome, uri in fuseki_scripts.escolher_repositorios(args.repo):
        print(f'\n{nome or uri} ({uri})')
        try:
            itens = plano(fuseki_scripts.consultar(uri, CONSULTA))
        except Exception as e:
            print(f'  ERRO ao consultar: {e}')
            continue
        if not itens:
            print('  nenhum objeto com tipo físico')
        for atual, novo, n in sorted(itens):
            if novo is None:
                print(f'  [DESCONHECIDO] {atual}: {n} objeto(s), fica como está')
            elif novo == '':
                print(f'  [OK]  {atual}: {n} objeto(s)')
            else:
                total_mudar += n
                marca = '[TROCADO]' if args.apply else '[SIMULAÇÃO]'
                print(f'  {marca} {atual} -> {novo}: {n} objeto(s)')
                if args.apply:
                    fuseki_scripts.atualizar(uri, f"""
                        PREFIX obj: <http://guara.ueg.br/ontologias/v1/objetos#>
                        DELETE {{ ?s obj:tipoFisico <{validar_uri_sparql(atual)}> . }}
                        INSERT {{ ?s obj:tipoFisico <{novo}> . }}
                        WHERE  {{ ?s obj:tipoFisico <{validar_uri_sparql(atual)}> . }}
                    """)

    acao = 'trocados' if args.apply else 'seriam trocados'
    print(f'\n{total_mudar} valores de tipo físico {acao}.')
    if not args.apply and total_mudar:
        print('Rode com --apply para gravar.')


if __name__ == '__main__':
    main()
