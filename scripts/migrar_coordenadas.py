"""Converte as coordenadas dos Lugares para o vocabulário W3C Basic Geo.

Antes da etapa 1 do vocabulário, as coordenadas eram gravadas como texto
em geo:lat e geo:lon (às vezes geo:long), com `geo:` apontando para o
GeoSPARQL, que não tem esses termos. Este script grava
wgs84:lat / wgs84:long (http://www.w3.org/2003/01/geo/wgs84_pos#) como
xsd:decimal e apaga as triplas antigas.

Uso:
    python scripts/migrar_coordenadas.py                  # simulação, todos os repositórios
    python scripts/migrar_coordenadas.py --repo festas_populares
    python scripts/migrar_coordenadas.py --apply          # grava

Objetos com coordenada que não é número (ou fora da faixa) aparecem na
simulação e ficam como estão, para corrigir à mão. Pode ser rodado de
novo: na segunda vez não há mais nada a converter.
"""
import argparse
from collections import defaultdict

import fuseki_scripts

from app.vocabulario import converter_numero, VocabularioInvalido
from app.blueprints.sparql_escape import validar_uri_sparql

GEO = 'http://www.opengis.net/ont/geosparql#'
CONSULTA = f"""
SELECT ?s ?p ?o WHERE {{
    ?s ?p ?o .
    FILTER(?p IN (<{GEO}lat>, <{GEO}lon>, <{GEO}long>))
}}
"""
LOTE = 50


def plano(bindings):
    """(convertiveis [(sujeito, lat, lon)], problemas [(sujeito, motivo)])"""
    por_objeto = defaultdict(dict)
    for b in bindings:
        nome = b['p']['value'].rsplit('#', 1)[-1]
        por_objeto[b['s']['value']]['lat' if nome == 'lat' else 'lon'] = b['o']['value']

    convertiveis, problemas = [], []
    for sujeito, valores in sorted(por_objeto.items()):
        if 'lat' not in valores or 'lon' not in valores:
            problemas.append((sujeito, f'só uma das coordenadas: {valores}'))
            continue
        try:
            lat = converter_numero(valores['lat'], -90, 90)
            lon = converter_numero(valores['lon'], -180, 180)
        except VocabularioInvalido as e:
            problemas.append((sujeito, str(e)))
            continue
        convertiveis.append((sujeito, lat, lon))
    return convertiveis, problemas


def update_lote(lote):
    ops = []
    for sujeito, lat, lon in lote:
        s = f'<{validar_uri_sparql(sujeito)}>'
        ops.append(f'DELETE WHERE {{ {s} <{GEO}lat> ?a . }}')
        ops.append(f'DELETE WHERE {{ {s} <{GEO}lon> ?b . }}')
        ops.append(f'DELETE WHERE {{ {s} <{GEO}long> ?c . }}')
        ops.append(f'DELETE WHERE {{ {s} wgs84:lat ?d . }}')
        ops.append(f'DELETE WHERE {{ {s} wgs84:long ?e . }}')
        ops.append(f'INSERT DATA {{ {s} wgs84:lat "{lat}"^^xsd:decimal ; '
                   f'wgs84:long "{lon}"^^xsd:decimal . }}')
    return ('PREFIX wgs84: <http://www.w3.org/2003/01/geo/wgs84_pos#>\n'
            'PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>\n' + ' ;\n'.join(ops))


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--apply', action='store_true', help='grava no Fuseki')
    parser.add_argument('--repo', help='só este repositório (URI ou slug)')
    args = parser.parse_args()

    total, total_problemas = 0, 0
    for nome, uri in fuseki_scripts.escolher_repositorios(args.repo):
        print(f'\n{nome or uri} ({uri})')
        try:
            convertiveis, problemas = plano(fuseki_scripts.consultar(uri, CONSULTA))
        except Exception as e:
            print(f'  ERRO ao consultar: {e}')
            continue
        marca = '[CONVERTIDO]' if args.apply else '[SIMULAÇÃO]'
        for sujeito, lat, lon in convertiveis:
            print(f'  {marca} {sujeito}: {lat}, {lon}')
        for sujeito, motivo in problemas:
            print(f'  [PROBLEMA] {sujeito}: {motivo} (fica como está)')
        if not convertiveis and not problemas:
            print('  nenhuma coordenada antiga')
        if args.apply:
            for i in range(0, len(convertiveis), LOTE):
                fuseki_scripts.atualizar(uri, update_lote(convertiveis[i:i + LOTE]))
        total += len(convertiveis)
        total_problemas += len(problemas)

    acao = 'convertidos' if args.apply else 'seriam convertidos'
    print(f'\n{total} lugares {acao}, {total_problemas} com problema.')
    if not args.apply and total:
        print('Rode com --apply para gravar.')


if __name__ == '__main__':
    main()
