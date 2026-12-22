"""Vocabulário do Guará: perfis SHACL dos tipos de objeto e conversão de
valores.

Os perfis ficam no dataset `vocabulario` do Fuseki (carregado a partir de
ontology/vocabulario.ttl por scripts/carregar_vocabulario.py). Cada perfil
(sh:NodeShape) aponta para um tipo de objeto (sh:targetClass) e lista seus
campos (sh:property -> sh:PropertyShape). Os valores digitados pelo curador
são gravados como triplas no próprio objeto, no dataset do repositório:

    :id <propriedade do campo> "valor"^^xsd:... .

O dataset é pequeno e muda pouco: ele é lido inteiro (CONSTRUCT) e
guardado em memória por CACHE_SEGUNDOS.
"""
import re
import threading
import time
from datetime import date
from decimal import Decimal, InvalidOperation

import requests
from rdflib import Graph, Namespace, URIRef
from rdflib.namespace import RDF, RDFS, SH, XSD

from app.config_loader import load_config
from app.blueprints.sparql_escape import escapar_literal_sparql, validar_uri_sparql

GV = Namespace('https://guara.ueg.br/vocabulario#')
OBJ = Namespace('http://guara.ueg.br/ontologias/v1/objetos#')
SCHEMA = Namespace('http://schema.org/')
WGS84 = Namespace('http://www.w3.org/2003/01/geo/wgs84_pos#')
# Prefixo usado por engano nas coordenadas antigas (GeoSPARQL não tem
# lat/lon); lido para compatibilidade e convertido por
# scripts/migrar_coordenadas.py.
GEOSPARQL = Namespace('http://www.opengis.net/ont/geosparql#')

CACHE_SEGUNDOS = 300
MAX_TEXTO = 5000

TIPOS_DADO = {
    XSD.string: 'texto',
    XSD.date: 'data',
    XSD.decimal: 'numero',
    XSD.duration: 'duracao',
}


class VocabularioInvalido(ValueError):
    """Valor ou campo rejeitado: vira resposta 400 (ver erro_requisicao)."""


class VocabularioIndisponivel(RuntimeError):
    """O dataset `vocabulario` não respondeu: vira resposta 503."""
    status = 503


# ---------------------------------------------------------------------------
# Tipos físicos
# ---------------------------------------------------------------------------

# Nome na ontologia -> aceita também os nomes antigos usados pelo front.
TIPOS_FISICOS = {
    'Bibliotecario': 'Bibliotecario',
    'Arqueologico': 'Arqueologico',
    'Museologico': 'Museologico',
    'MuseuLogico': 'Museologico',
    'ArquivisticoDocumental': 'ArquivisticoDocumental',
    'Arquivistico-Documental': 'ArquivisticoDocumental',
    'ImageticoSonoro': 'ImageticoSonoro',
    'Imagetico-Sonoro': 'ImageticoSonoro',
}


def normalizar_tipo_fisico(nome):
    """'MuseuLogico', 'obj:Museologico' ou a URI completa -> URI do tipo
    físico na ontologia. Levanta VocabularioInvalido se não for um dos 5."""
    texto = str(nome or '').strip()
    local = re.split(r'[#:/]', texto)[-1]
    if local not in TIPOS_FISICOS:
        validos = ', '.join(sorted(set(TIPOS_FISICOS.values())))
        raise VocabularioInvalido(f"Tipo físico desconhecido: '{texto}'. Use um de: {validos}.")
    return str(OBJ[TIPOS_FISICOS[local]])


# ---------------------------------------------------------------------------
# Leitura dos perfis
# ---------------------------------------------------------------------------

_cache = {'grafo': None, 'expira': 0.0}
_cache_lock = threading.Lock()


def _url_consulta():
    cfg = load_config()
    return cfg.get('vocabulario_query_url') or cfg['fuseki_url'].rstrip('/') + '/vocabulario/query'


def _baixar_grafo():
    try:
        resposta = requests.post(
            _url_consulta(),
            data={'query': 'CONSTRUCT { ?s ?p ?o } WHERE { ?s ?p ?o }'},
            headers={'Accept': 'text/turtle'},
            timeout=10,
        )
    except requests.exceptions.RequestException as e:
        raise VocabularioIndisponivel(f'Vocabulário indisponível: {e}')
    if resposta.status_code != 200:
        raise VocabularioIndisponivel(
            f'Vocabulário indisponível (Fuseki respondeu {resposta.status_code}).')
    grafo = Graph()
    # .content, não .text: o Fuseki manda text/turtle sem charset, e aí o
    # requests decodifica como ISO-8859-1 (acentos viram "Ã¡"). Turtle é
    # sempre UTF-8.
    grafo.parse(data=resposta.content, format='turtle')
    return grafo


def obter_grafo():
    """Grafo do vocabulário, com cache em memória."""
    with _cache_lock:
        if _cache['grafo'] is not None and time.monotonic() < _cache['expira']:
            return _cache['grafo']
    grafo = _baixar_grafo()
    with _cache_lock:
        _cache['grafo'] = grafo
        _cache['expira'] = time.monotonic() + CACHE_SEGUNDOS
    return grafo


def limpar_cache():
    with _cache_lock:
        _cache['grafo'] = None
        _cache['expira'] = 0.0


def _texto(grafo, sujeito, predicado):
    """Literal preferindo @pt; '' se não houver."""
    valores = list(grafo.objects(sujeito, predicado))
    for v in valores:
        if getattr(v, 'language', None) == 'pt':
            return str(v)
    return str(valores[0]) if valores else ''


def _nome_local(uri):
    return re.split(r'[#/]', str(uri))[-1]


def _situacao(grafo, sujeito):
    return str(grafo.value(sujeito, GV.situacao) or 'ativo')


def _ordem(grafo, sujeito):
    valor = grafo.value(sujeito, SH.order)
    try:
        return float(valor.toPython()) if valor is not None else 1e9
    except (TypeError, ValueError):
        return 1e9


def _campo(grafo, forma):
    caminho = grafo.value(forma, SH.path)
    if not isinstance(caminho, URIRef):
        return None  # caminhos compostos não são campos de formulário
    multilinha = grafo.value(forma, GV.multilinha)
    ordem = _ordem(grafo, forma)
    return {
        'uri': str(caminho),
        'campo': str(forma),
        'rotulo': (_texto(grafo, forma, SH.name) or _texto(grafo, caminho, RDFS.label)
                   or _nome_local(caminho)),
        'ajuda': _texto(grafo, forma, SH.description),
        'tipoDado': TIPOS_DADO.get(grafo.value(forma, SH.datatype), 'texto'),
        'multilinha': bool(multilinha is not None and multilinha.toPython() is True),
        'ordem': None if ordem >= 1e9 else (int(ordem) if ordem.is_integer() else ordem),
        'situacao': _situacao(grafo, forma),
    }


def _campos_do_perfil(grafo, perfil, incluir_inativos):
    campos = []
    for forma in grafo.objects(perfil, SH.property):
        campo = _campo(grafo, forma)
        if campo and (incluir_inativos or campo['situacao'] == 'ativo'):
            campos.append((_ordem(grafo, forma), campo['rotulo'], campo))
    campos.sort(key=lambda t: (t[0], t[1]))
    return [c for _, _, c in campos]


def _ancestrais(grafo, tipo):
    """Tipos acima de `tipo` (rdfs:subClassOf), do mais geral ao mais
    próximo. Não inclui o próprio tipo."""
    distancia = {}
    fila = [(tipo, 0)]
    while fila:
        atual, d = fila.pop(0)
        for pai in grafo.objects(atual, RDFS.subClassOf):
            if isinstance(pai, URIRef) and pai != tipo and pai not in distancia:
                distancia[pai] = d + 1
                fila.append((pai, d + 1))
    return sorted(distancia, key=lambda t: (-distancia[t], str(t)))


def _perfis_do_tipo(grafo, tipo, incluir_inativos):
    perfis = [p for p in grafo.subjects(SH.targetClass, tipo)
              if (p, RDF.type, SH.NodeShape) in grafo]
    if not incluir_inativos:
        perfis = [p for p in perfis if _situacao(grafo, p) == 'ativo']
    return sorted(perfis, key=str)


def listar_perfis(incluir_inativos=False):
    """Todos os perfis, cada um com seus campos (sem os herdados)."""
    grafo = obter_grafo()
    perfis = []
    for perfil in grafo.subjects(RDF.type, SH.NodeShape):
        situacao = _situacao(grafo, perfil)
        if situacao != 'ativo' and not incluir_inativos:
            continue
        for tipo in grafo.objects(perfil, SH.targetClass):
            perfis.append({
                'perfil': str(perfil),
                'tipo': str(tipo),
                'rotulo': (_texto(grafo, perfil, RDFS.label) or _texto(grafo, tipo, RDFS.label)
                           or _nome_local(tipo)),
                'herdaDe': [str(t) for t in _ancestrais(grafo, tipo)],
                'situacao': situacao,
                'campos': _campos_do_perfil(grafo, perfil, incluir_inativos),
            })
    perfis.sort(key=lambda p: p['rotulo'].lower())
    return perfis


def campos_para_tipos(tipos, incluir_inativos=False):
    """Campos do formulário de um objeto com estes tipos: os dos tipos mais
    gerais primeiro, depois os do próprio tipo. Uma propriedade que aparece
    em mais de um perfil entra uma vez (a primeira)."""
    grafo = obter_grafo()
    resultado, vistos = [], set()
    for tipo in tipos:
        tipo = URIRef(tipo)
        for t in _ancestrais(grafo, tipo) + [tipo]:
            for perfil in _perfis_do_tipo(grafo, t, incluir_inativos):
                for campo in _campos_do_perfil(grafo, perfil, incluir_inativos):
                    if campo['uri'] in vistos:
                        continue
                    vistos.add(campo['uri'])
                    resultado.append({**campo, 'tipoOrigem': str(t)})
    return resultado


def propriedades_do_vocabulario():
    """URIs de todas as propriedades usadas em algum campo, ativos ou não."""
    grafo = obter_grafo()
    return {str(c) for c in grafo.objects(None, SH.path) if isinstance(c, URIRef)}


def tipo_dado_das_propriedades():
    grafo = obter_grafo()
    tipos = {}
    for forma in grafo.subjects(SH.path, None):
        caminho = grafo.value(forma, SH.path)
        if isinstance(caminho, URIRef):
            tipos.setdefault(str(caminho), TIPOS_DADO.get(grafo.value(forma, SH.datatype), 'texto'))
    return tipos


# ---------------------------------------------------------------------------
# Conversão de valores
# ---------------------------------------------------------------------------

_RE_ANO = re.compile(r'^\d{4}$')
_RE_ANO_MES = re.compile(r'^(\d{4})-(\d{2})$')
_RE_HMS = re.compile(r'^(\d{1,3}):([0-5]\d):([0-5]\d)$')
_RE_DURACAO_ISO = re.compile(r'^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?$')


def converter_data(texto):
    """'1932', '1932-05' ou '1932-05-14' -> (lexical, URI do tipo XSD)."""
    texto = texto.strip()
    if _RE_ANO.match(texto):
        return texto, str(XSD.gYear)
    m = _RE_ANO_MES.match(texto)
    if m:
        if not 1 <= int(m.group(2)) <= 12:
            raise VocabularioInvalido(f"mês inválido em '{texto}'.")
        return texto, str(XSD.gYearMonth)
    try:
        date.fromisoformat(texto)
    except ValueError:
        raise VocabularioInvalido(
            f"data inválida: '{texto}'. Use AAAA, AAAA-MM ou AAAA-MM-DD.")
    if len(texto) != 10:
        raise VocabularioInvalido(f"data inválida: '{texto}'. Use AAAA, AAAA-MM ou AAAA-MM-DD.")
    return texto, str(XSD.date)


def converter_numero(texto, minimo=None, maximo=None):
    texto = texto.strip()
    if ',' in texto:
        raise VocabularioInvalido(f"número inválido: '{texto}'. Use ponto como separador decimal.")
    try:
        numero = Decimal(texto)
    except InvalidOperation:
        raise VocabularioInvalido(f"número inválido: '{texto}'.")
    if not numero.is_finite():
        raise VocabularioInvalido(f"número inválido: '{texto}'.")
    if (minimo is not None and numero < minimo) or (maximo is not None and numero > maximo):
        raise VocabularioInvalido(f"'{texto}' fora da faixa de {minimo} a {maximo}.")
    return format(numero, 'f')


def converter_duracao(texto):
    """'01:20:00' (ou já em ISO, 'PT1H20M') -> 'PT1H20M'."""
    texto = texto.strip()
    if _RE_DURACAO_ISO.match(texto) and texto != 'PT':
        return texto
    m = _RE_HMS.match(texto)
    if not m:
        raise VocabularioInvalido(f"duração inválida: '{texto}'. Use horas:minutos:segundos (01:20:00).")
    h, mi, s = (int(x) for x in m.groups())
    partes = (f'{h}H' if h else '') + (f'{mi}M' if mi else '') + (f'{s}S' if s else '')
    return 'PT' + (partes or '0S')


def duracao_para_texto(lexical):
    """'PT1H20M' -> '01:20:00'. Outros formatos voltam como estão."""
    m = _RE_DURACAO_ISO.match(lexical or '')
    if not m or lexical == 'PT':
        return lexical
    h, mi, s = m.groups()
    segundos = float(s or 0)
    if segundos != int(segundos):
        return lexical
    return f'{int(h or 0):02d}:{int(mi or 0):02d}:{int(segundos):02d}'


def literal_tipado(lexical, tipo_xsd):
    return f'"{escapar_literal_sparql(lexical)}"^^<{tipo_xsd}>'


def termo_literal(texto, tipo_dado):
    """Valor digitado -> termo SPARQL pronto para INSERT."""
    if tipo_dado == 'data':
        return literal_tipado(*converter_data(texto))
    if tipo_dado == 'numero':
        return literal_tipado(converter_numero(texto), str(XSD.decimal))
    if tipo_dado == 'duracao':
        return literal_tipado(converter_duracao(texto), str(XSD.duration))
    if len(texto) > MAX_TEXTO:
        raise VocabularioInvalido(f'texto maior que {MAX_TEXTO} caracteres.')
    return f'"{escapar_literal_sparql(texto)}"'


# ---------------------------------------------------------------------------
# Gravação e leitura dos valores de um objeto
# ---------------------------------------------------------------------------

def preparar_valores(valores, tipos):
    """Confere o campo `vocabulario` recebido ({uri: valor}) contra os
    perfis dos `tipos` do objeto. Devolve [(uri, termo ou None)]; None
    quer dizer "apagar o valor".

    Chaves que não são URI vêm do formulário antigo (chaves curtas, cujos
    valores nunca foram gravados) e são ignoradas.
    """
    if not valores:
        return []
    if not isinstance(valores, dict):
        raise VocabularioInvalido("'vocabulario' precisa ser um objeto {uri: valor}.")
    valores = {k: v for k, v in valores.items() if isinstance(k, str) and '://' in k}
    if not valores:
        return []

    campos = {c['uri']: c for c in campos_para_tipos(tipos)}
    pares = []
    for uri, valor in valores.items():
        campo = campos.get(uri)
        if not campo:
            raise VocabularioInvalido(f"O campo '{uri}' não vale para este tipo de objeto.")
        validar_uri_sparql(uri)
        texto = '' if valor is None else str(valor).strip()
        if not texto:
            pares.append((uri, None))
            continue
        try:
            pares.append((uri, termo_literal(texto, campo['tipoDado'])))
        except VocabularioInvalido as e:
            raise VocabularioInvalido(f"{campo['rotulo']}: {e}")
    return pares


def operacoes_valores(sujeito, pares):
    """Operações SPARQL Update que trocam os valores enviados: apaga o
    valor antigo de cada propriedade e insere o novo (se houver)."""
    ops = [f'DELETE WHERE {{ {sujeito} <{uri}> ?valorAntigo . }}' for uri, _ in pares]
    inserir = [f'{sujeito} <{uri}> {termo} .' for uri, termo in pares if termo]
    if inserir:
        ops.append('INSERT DATA { ' + ' '.join(inserir) + ' }')
    return ops


def valores_do_objeto(bindings):
    """Linhas ?p ?o de um objeto -> {uri: valor como o curador digita},
    só para propriedades do vocabulário."""
    tipos = tipo_dado_das_propriedades()
    valores = {}
    for b in bindings:
        p = b.get('p', {}).get('value')
        o = b.get('o', {})
        if p not in tipos or o.get('type') == 'uri':
            continue
        texto = o.get('value', '')
        if tipos[p] == 'duracao':
            texto = duracao_para_texto(texto)
        valores[p] = texto
    return valores
