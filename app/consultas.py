import re
import unicodedata


def normalizar_acentos(texto):
    """Remove acentos e caixa de um texto, para permitir comparação
    insensível a acentuação (ex.: "aguas" deve casar com "águas")."""
    if texto is None:
        return ''
    texto = str(texto).lower()
    nfkd = unicodedata.normalize('NFKD', texto)
    return ''.join(c for c in nfkd if not unicodedata.combining(c))


def slugificar(texto):
    """Converte um texto livre (ex.: nome digitado pelo usuário, com
    espaços/acentos) num slug seguro para usar como segmento de URI/nome
    de pasta (ex.: "Museu Pedro Ludovico" -> "museu_pedro_ludovico")."""
    slug = re.sub(r'[^a-z0-9]+', '_', normalizar_acentos(texto)).strip('_')
    return slug or 'repo'


# Mapa de acentos comuns do português, usado para montar uma cadeia de
# REPLACE() em SPARQL que reproduz normalizar_acentos() do lado dos dados
# já armazenados na triplestore (SPARQL não tem uma função pronta para
# remover acentos, como o unicodedata do Python).
_MAPA_ACENTOS_SPARQL = [
    ('á', 'a'), ('à', 'a'), ('â', 'a'), ('ã', 'a'), ('ä', 'a'),
    ('é', 'e'), ('è', 'e'), ('ê', 'e'), ('ë', 'e'),
    ('í', 'i'), ('ì', 'i'), ('î', 'i'), ('ï', 'i'),
    ('ó', 'o'), ('ò', 'o'), ('õ', 'o'), ('ô', 'o'), ('ö', 'o'),
    ('ú', 'u'), ('ù', 'u'), ('û', 'u'), ('ü', 'u'),
    ('ç', 'c'), ('ñ', 'n'),
]


def sparql_sem_acento(expressao):
    """Envolve uma expressão SPARQL (ex.: 'STR(?titulo)') numa cadeia de
    REPLACE() que remove os acentos comuns do português, para comparar com
    um valor já normalizado por normalizar_acentos()."""
    resultado = f'LCASE({expressao})'
    for com_acento, sem_acento in _MAPA_ACENTOS_SPARQL:
        resultado = f'REPLACE({resultado}, "{com_acento}", "{sem_acento}")'
    return resultado
def get_prefix():
    return """ PREFIX rdf:<http://www.w3.org/1999/02/22-rdf-syntax-ns#>
    PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
    PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
    PREFIX obj: <http://guara.ueg.br/ontologias/v1/objetos#>
    PREFIX classdef: <http://guara.ueg.br/ontologias/v1/classes#>
    PREFIX dc: <http://purl.org/dc/terms/>
    PREFIX cmg: <http://www.cmg.ueg.br/schema>
    PREFIX schema: <http://schema.org/>
    PREFIX geo: <http://www.opengis.net/ont/geosparql#>
    PREFIX wgs84: <http://www.w3.org/2003/01/geo/wgs84_pos#>
    PREFIX gv: <https://guara.ueg.br/vocabulario#>
    PREFIX owl: <http://www.w3.org/2002/07/owl#> """


def get_sparq_dim():
    # Dados básicos de cada dimensão vêm com SAMPLE: cada um tem no máximo
    # um valor, e assim propriedades ausentes não multiplicam as linhas.
    # Coordenadas: wgs84 (atual) ou geo: (gravadas antes da etapa 1).
    # Nascimento, morte, início, fim e periodicidade: termos obj: (atuais)
    # ou os da primeira versão da etapa 1 (schema:, gv:), até a migração.
    # Lugar maior: a relação central obj:onde entre lugares, só leitura.
    return get_prefix() + f"""
    SELECT ?obj ?titulo ?resumo ?descricao ?dimensao
        (SAMPLE(?lat0) AS ?lat) (SAMPLE(?lon0) AS ?lon)
        (SAMPLE(?dataNascimento0) AS ?dataNascimento)
        (SAMPLE(?dataMorte0) AS ?dataMorte)
        (SAMPLE(?apelido0) AS ?apelido)
        (SAMPLE(?localNascimento0) AS ?localNascimento)
        (SAMPLE(?localNascimentoTitulo0) AS ?localNascimentoTitulo)
        (SAMPLE(?localMorte0) AS ?localMorte)
        (SAMPLE(?localMorteTitulo0) AS ?localMorteTitulo)
        (SAMPLE(?inicio0) AS ?inicio)
        (SAMPLE(?fim0) AS ?fim)
        (SAMPLE(?periodicidade0) AS ?periodicidade)
        (SAMPLE(?lugarMaior0) AS ?lugarMaior)
        (GROUP_CONCAT(DISTINCT ?colecao; SEPARATOR=", ") AS ?colecoes)
    WHERE {{
        ?obj a ?dimensao .
        FILTER (?dimensao IN (%dimensoes%)).
        ?obj dc:title ?titulo.
        ?obj dc:abstract ?resumo.
        OPTIONAL {{ ?obj dc:description ?descricao . }}
        OPTIONAL {{ ?obj obj:colecao ?colecao. }}
        OPTIONAL {{ ?obj wgs84:lat ?latW. }}
        OPTIONAL {{ ?obj geo:lat ?latG. }}
        BIND(COALESCE(?latW, ?latG) AS ?lat0)
        OPTIONAL {{ ?obj wgs84:long ?lonW. }}
        OPTIONAL {{ ?obj geo:lon ?lonG. }}
        OPTIONAL {{ ?obj geo:long ?lonG2. }}
        BIND(COALESCE(?lonW, ?lonG, ?lonG2) AS ?lon0)
        OPTIONAL {{ ?obj obj:dataNascimento ?dataNascimento0. }}
        OPTIONAL {{ ?obj obj:dataMorte ?dataMorte0. }}
        OPTIONAL {{ ?obj obj:alcunha ?apelido0. }}
        OPTIONAL {{
            ?obj obj:localNascimento|schema:birthPlace ?localNascimento0.
            OPTIONAL {{ ?localNascimento0 dc:title ?localNascimentoTitulo0. }}
        }}
        OPTIONAL {{
            ?obj obj:localMorte|schema:deathPlace ?localMorte0.
            OPTIONAL {{ ?localMorte0 dc:title ?localMorteTitulo0. }}
        }}
        OPTIONAL {{ ?obj obj:dataInicio|schema:startDate ?inicio0. }}
        OPTIONAL {{ ?obj obj:dataFim|schema:endDate ?fim0. }}
        OPTIONAL {{ ?obj obj:periodicidade|gv:periodicidade ?periodicidade0. }}
        OPTIONAL {{
            SELECT ?obj (GROUP_CONCAT(DISTINCT ?lugarMaiorTitulo; SEPARATOR="; ") AS ?lugarMaior0)
            WHERE {{
                ?obj a obj:Lugar ; obj:onde ?lugarMaiorUri .
                ?lugarMaiorUri a obj:Lugar ; dc:title ?lugarMaiorTitulo .
            }}
            GROUP BY ?obj
        }}
        FILTER (
            CONTAINS({sparql_sem_acento('STR(?obj)')}, %keyword_normalizado%) ||
            CONTAINS({sparql_sem_acento('STR(?titulo)')}, %keyword_normalizado%) ||
            CONTAINS({sparql_sem_acento('STR(?resumo)')}, %keyword_normalizado%) ||
            CONTAINS({sparql_sem_acento('STR(?descricao)')}, %keyword_normalizado%)
        )
    }}
    GROUP BY ?obj ?titulo ?resumo ?descricao ?dimensao
    ORDER BY ?dimensao ?titulo
            """
def get_sparq_all():
    return get_prefix() + """

        SELECT ?id ?titulo ?descricao ?assunto ?tipo ?dimensao (GROUP_CONCAT(STR(?tipoFisicoRaw); separator=", ") AS ?tipoFisico)
        WHERE {
          ?id rdf:type ?tipoClasse ;
              dc:title ?titulo ;
              dc:description ?descricao ;
              %tipo%
              dc:abstract ?assunto .

          OPTIONAL { ?id obj:dimensao ?dimensaoRaw. }
          OPTIONAL { ?id obj:tipoFisico ?tipoFisicoRaw. }

          FILTER (
            ?tipoClasse = obj:ObjetoFisico || ?tipoClasse = obj:ObjetoDimensional
          )

          BIND(
            IF(?tipoClasse = obj:ObjetoFisico, "Físico", "Dimensional") AS ?tipo
          )

          BIND(
            IF(BOUND(?dimensaoRaw), STR(?dimensaoRaw), "") AS ?dimensao
          )

          FILTER (
            CONTAINS(LCASE(STR(?titulo)), LCASE("%keyword%")) ||
            CONTAINS(LCASE(STR(?descricao)), LCASE("%keyword%")) ||
            CONTAINS(LCASE(STR(?assunto)), LCASE("%keyword%"))
          )
        }
        GROUP BY ?id ?titulo ?descricao ?assunto ?tipo ?dimensao
        ORDER BY ?tipo ?titulo

                    """

def get_sparq_obj():
    # Uma linha por objeto: coleções e tipos vêm juntos ("a, b"), e os
    # textos com SAMPLE. Sem isso, um objeto em duas coleções aparecia duas
    # vezes na lista.
    return get_prefix() + """
    SELECT ?obj (SAMPLE(?tit) AS ?titulo) (SAMPLE(?res) AS ?resumo)
        (SAMPLE(?desc) AS ?descricao)
        (GROUP_CONCAT(DISTINCT STR(?col); SEPARATOR=", ") AS ?colecao)
        (GROUP_CONCAT(DISTINCT STR(?tipo); SEPARATOR=", ") AS ?tipos)
    WHERE {
        ?obj a obj:ObjetoFisico.
        ?obj dc:title ?tit.
        ?obj dc:abstract ?res.
        OPTIONAL { ?obj dc:description ?desc . }
        OPTIONAL { ?obj obj:colecao ?col. }
        OPTIONAL { ?obj obj:tipoFisico ?tipo. }
        FILTER (
            CONTAINS(LCASE(STR(?obj)), LCASE("%keyword%")) ||
            CONTAINS(LCASE(STR(?tit)), LCASE("%keyword%")) ||
            CONTAINS(LCASE(STR(?res)), LCASE("%keyword%"))
        )
    }
    GROUP BY ?obj
            """

def get_sparq_class():
    return get_prefix() + """
      PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
      SELECT DISTINCT ?class ?label ?description ?subclassof
      WHERE {
          ?class a owl:Class.
          OPTIONAL { ?class rdfs:label ?label }
          OPTIONAL { ?class rdfs:comment ?description }
          OPTIONAL { ?class rdfs:subClassOf ?subclassof }
          FILTER ((!bound(?description) || (regex(?description, "%keyword%", "i")))
                  || (!bound(?label) || (regex(?label, "%keyword%", "i"))))
      }ORDER BY asc(?%orderby%)"""


def get_sparq_repo():
    # Namespace RDF dos dados de repositórios: precisa bater com o valor
    # usado quando os dados foram inseridos no Fuseki, e é FIXO -
    # independente de onde o backend está rodando (host.docker.internal
    # em produção, localhost em dev, etc.). Diferente de FUSEKI_BASE_URL
    # (FUSEKI_BASE_URL), que é só o endereço HTTP usado para CONECTAR no Fuseki.
    namespace_repo = "https://guara.ueg.br/fuseki"
    prefixos = get_prefix()
    consulta = f"""
      PREFIX :     <{namespace_repo}/repositoriosamigos#> 
      PREFIX rpa:  <{namespace_repo}/repositorios#> 
      PREFIX rdf:  <http://www.w3.org/1999/02/22-rdf-syntax-ns#> 
      PREFIX owl:  <http://www.w3.org/2002/07/owl#> 
      PREFIX xsd:  <http://www.w3.org/2001/XMLSchema#> 
      PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#> 

      SELECT ?nome ?uri ?contato ?descricao ?responsavel ?avatar ?licenca
      WHERE {{
        ?repo rpa:uri ?uri.
        ?repo rpa:nome ?nome.
        OPTIONAL {{ ?repo rpa:contato ?contato. }}
        OPTIONAL {{ ?repo rpa:descricao ?descricao. }}
        OPTIONAL {{ ?repo rpa:responsavel ?responsavel. }}
        OPTIONAL {{ ?repo rpa:avatar ?avatar. }}
        OPTIONAL {{ ?repo dc:license ?licenca. }}
        %filter%
      }} ORDER BY ?nome
      """
    retorno = prefixos + "\n" + consulta
    return retorno
    