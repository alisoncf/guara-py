"""Leva os dados básicos das dimensões para os termos da microontologia.

A primeira versão da etapa 1 do vocabulário gravava local de nascimento e
de morte, início, fim e periodicidade com termos do schema.org e do
vocabulário. Agora esses dados usam termos de `objetos.owl`:

    schema:birthPlace  -> obj:localNascimento
    schema:deathPlace  -> obj:localMorte
    schema:startDate   -> obj:dataInicio
    schema:endDate     -> obj:dataFim
    gv:periodicidade   -> obj:periodicidade

Uso:
    python scripts/migrar_dados_basicos.py                  # simulação, todos os repositórios
    python scripts/migrar_dados_basicos.py --repo festas_populares
    python scripts/migrar_dados_basicos.py --apply          # grava

Pode ser rodado de novo: o que já foi trocado não aparece mais.
"""
import argparse

import fuseki_scripts

TROCAS = [
    ('http://schema.org/birthPlace', 'http://guara.ueg.br/ontologias/v1/objetos#localNascimento'),
    ('http://schema.org/deathPlace', 'http://guara.ueg.br/ontologias/v1/objetos#localMorte'),
    ('http://schema.org/startDate', 'http://guara.ueg.br/ontologias/v1/objetos#dataInicio'),
    ('http://schema.org/endDate', 'http://guara.ueg.br/ontologias/v1/objetos#dataFim'),
    ('https://guara.ueg.br/vocabulario#periodicidade',
     'http://guara.ueg.br/ontologias/v1/objetos#periodicidade'),
]


def consulta_contagem():
    valores = ' '.join(f'<{antigo}>' for antigo, _ in TROCAS)
    return f"""
        SELECT ?p (COUNT(*) AS ?n) WHERE {{
            VALUES ?p {{ {valores} }}
            ?s ?p ?o .
        }} GROUP BY ?p
    """


def update_troca(antigo, novo):
    return f"""
        DELETE {{ ?s <{antigo}> ?o . }}
        INSERT {{ ?s <{novo}> ?o . }}
        WHERE  {{ ?s <{antigo}> ?o . }}
    """


def plano(bindings):
    """[(termo antigo, termo novo, quantidade de triplas)], na ordem de TROCAS."""
    contagem = {b['p']['value']: int(b['n']['value']) for b in bindings}
    return [(antigo, novo, contagem[antigo]) for antigo, novo in TROCAS if contagem.get(antigo)]


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--apply', action='store_true', help='grava no Fuseki')
    parser.add_argument('--repo', help='só este repositório (URI ou slug)')
    args = parser.parse_args()

    total = 0
    for nome, uri in fuseki_scripts.escolher_repositorios(args.repo):
        print(f'\n{nome or uri} ({uri})')
        try:
            itens = plano(fuseki_scripts.consultar(uri, consulta_contagem()))
        except Exception as e:
            print(f'  ERRO ao consultar: {e}')
            continue
        if not itens:
            print('  nada a trocar')
        for antigo, novo, n in itens:
            total += n
            marca = '[TROCADO]' if args.apply else '[SIMULAÇÃO]'
            print(f'  {marca} {antigo} -> {novo}: {n} tripla(s)')
            if args.apply:
                fuseki_scripts.atualizar(uri, update_troca(antigo, novo))

    acao = 'trocadas' if args.apply else 'seriam trocadas'
    print(f'\n{total} triplas {acao}.')
    if not args.apply and total:
        print('Rode com --apply para gravar.')


if __name__ == '__main__':
    main()
