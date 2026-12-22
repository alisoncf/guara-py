"""Importa uma planilha de festas (ou outros eventos) para um repositório.

Cada linha da planilha vira um Evento novo ou completa um que já existe.
As colunas são ligadas às propriedades por um mapa em YAML (ver
scripts/mapas/captacao_festas.yaml).

Uso:
    python scripts/importar_planilha.py dados/importar/captacao.xlsx \\
        --repo festas_populares --mapa scripts/mapas/captacao_festas.yaml
    ... --apply                     # grava
    ... --apply --linhas 2-10,14    # grava só estas linhas da planilha
    ... --novas 7,9                 # linhas em dúvida viram Eventos novos
    ... --casar 12=<uri ou id>      # linha em dúvida completa este Evento

Sem --apply nada é gravado: o script mostra o que faria e grava um
relatório em CSV ao lado da planilha (uma linha por linha da planilha),
para o curador revisar antes.

Regras:
- Evento que já existe (título igual ou quase igual, no mesmo lugar) é
  completado, nunca duplicado. Título parecido vira "duvida" e só é
  gravado com --novas ou --casar.
- Campo já preenchido no acervo nunca é sobrescrito: valor diferente vira
  conflito no relatório.
- Município: da coluna, ou procurado no título e depois no resumo. Lugar
  que não existe é criado com as coordenadas do IBGE
  (scripts/dados/municipios_go.csv).
- Data: o texto original vai para dcterms:temporal. Se o texto citar um
  só mês, o Evento ganha obj:quando para o Tempo daquele mês (criado se
  preciso) e obj:periodicidade "Anual", se ainda não tiver.
- Autor (dcterms:contributor) só com o consentimento "com identificação".
  Sem consentimento, a linha fica de fora.
- Cada linha gravada fica registrada no SQLite (tabela importacoes):
  rodar de novo a mesma planilha não grava a linha outra vez.

A lista de municípios vem de github.com/kelvins/municipios-brasileiros
(licença MIT), com os códigos e coordenadas do IBGE.
"""
import argparse
import csv
import difflib
import hashlib
import re
import sqlite3
import sys
import unicodedata
import uuid
from datetime import datetime, date
from pathlib import Path

import openpyxl
import yaml

import fuseki_scripts

from app.usuarios_db import caminho_banco
from app.blueprints.sparql_escape import escapar_literal_sparql, validar_uri_sparql

OBJ = 'http://guara.ueg.br/ontologias/v1/objetos#'
DC = 'http://purl.org/dc/terms/'
RDF_TYPE = 'http://www.w3.org/1999/02/22-rdf-syntax-ns#type'
RDFS = 'http://www.w3.org/2000/01/rdf-schema#'
OWL_CLASS = 'http://www.w3.org/2002/07/owl#Class'
SCHEMA_MEDIA = 'http://schema.org/associatedMedia'
WGS84 = 'http://www.w3.org/2003/01/geo/wgs84_pos#'
XSD_DECIMAL = 'http://www.w3.org/2001/XMLSchema#decimal'

MUNICIPIOS_CSV = Path(__file__).resolve().parent / 'dados' / 'municipios_go.csv'

MESES = ['janeiro', 'fevereiro', 'marco', 'abril', 'maio', 'junho', 'julho',
         'agosto', 'setembro', 'outubro', 'novembro', 'dezembro']
NOMES_MESES = ['Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho', 'Julho',
               'Agosto', 'Setembro', 'Outubro', 'Novembro', 'Dezembro']
PARTICULAS = {'de', 'da', 'do', 'dos', 'das', 'e', 'em', 'a', 'o', 'na', 'no'}

ESQUEMA_LOG = """
CREATE TABLE IF NOT EXISTS importacoes (
    arquivo_sha256  TEXT NOT NULL,
    linha           INTEGER NOT NULL,
    repositorio     TEXT NOT NULL,
    uri             TEXT NOT NULL,
    situacao        TEXT NOT NULL,
    importado_em    TEXT NOT NULL,
    PRIMARY KEY (arquivo_sha256, linha, repositorio)
);
"""


# ---------------------------------------------------------------------------
# Texto
# ---------------------------------------------------------------------------

def norm(texto):
    """Minúsculas, sem acentos e sem pontuação: para comparar nomes."""
    t = unicodedata.normalize('NFKD', str(texto or '')).encode('ascii', 'ignore').decode()
    return ' '.join(re.sub(r'[^a-z0-9]+', ' ', t.lower()).split())


def norm_lugar(titulo):
    """Nome de lugar comparável: sem parênteses nem o '-GO' do fim."""
    t = norm(re.sub(r'\([^)]*\)?', ' ', str(titulo or '')))
    return re.sub(r' go$', '', t)


def capitalizar(texto):
    """'JOSÉ DA SILVA' -> 'José da Silva'. Texto com minúsculas fica igual."""
    texto = ' '.join(str(texto or '').split())
    if not texto or texto != texto.upper():
        return texto
    palavras = texto.lower().split(' ')
    return ' '.join(p if (i and p in PARTICULAS) else p[:1].upper() + p[1:]
                    for i, p in enumerate(palavras))


def celula(valor):
    if valor is None:
        return ''
    if isinstance(valor, datetime):
        return valor.date().isoformat() if not valor.time().hour and not valor.time().minute \
            else valor.isoformat(sep=' ')
    if isinstance(valor, date):
        return valor.isoformat()
    return str(valor).strip()


def lit(texto):
    return '"' + escapar_literal_sparql(texto) + '"'


def uri(u):
    return '<' + validar_uri_sparql(u) + '>'


def faixa_linhas(texto):
    """'2-5,9' -> {2, 3, 4, 5, 9}"""
    linhas = set()
    for parte in (texto or '').split(','):
        parte = parte.strip()
        if not parte:
            continue
        if '-' in parte:
            a, b = parte.split('-', 1)
            linhas.update(range(int(a), int(b) + 1))
        else:
            linhas.add(int(parte))
    return linhas


# ---------------------------------------------------------------------------
# Municípios e datas
# ---------------------------------------------------------------------------

def carregar_municipios():
    with open(MUNICIPIOS_CSV, encoding='utf-8') as f:
        return [{**m, 'norm': norm(m['nome'])} for m in csv.DictReader(f)]


def municipios_no_texto(texto, municipios, aceitar_goias):
    """Municípios citados no texto (palavras inteiras), sem os que são
    parte de um nome maior ('Goiás' dentro de 'Pilar de Goiás')."""
    t = f' {norm(texto)} '
    achados = [m for m in municipios if f' {m["norm"]} ' in t]
    achados = [m for m in achados
               if not any(o is not m and f' {m["norm"]} ' in f' {o["norm"]} ' for o in achados)]
    if not aceitar_goias:
        # "Goiás" sozinho no título ou no resumo costuma ser o estado.
        achados = [m for m in achados if m['norm'] != 'goias']
    return achados


def achar_municipio(coluna, titulo, resumo, municipios):
    """(município ou None, de onde veio, observação)"""
    if coluna:
        achados = municipios_no_texto(coluna, municipios, aceitar_goias=True)
        if len(achados) == 1:
            return achados[0], 'coluna', ''
        if len(achados) > 1:
            return None, '', f'vários municípios na coluna: {coluna}'
        nota = f'município não reconhecido: {coluna}'
    else:
        nota = ''
    for origem, texto in (('título', titulo), ('resumo', resumo)):
        achados = municipios_no_texto(texto, municipios, aceitar_goias=False)
        if len(achados) == 1:
            return achados[0], origem, nota
    return None, '', nota or 'município não encontrado'


def meses_no_texto(texto):
    """Números (1-12) dos meses citados: por nome ou em datas numéricas."""
    meses = set()
    palavras = f' {norm(texto)} '
    for i, nome in enumerate(MESES):
        if f' {nome} ' in palavras:
            meses.add(i + 1)
    for _, mes, _ in re.findall(r'\b(\d{4})-(\d{2})-(\d{2})\b', texto):
        meses.add(int(mes))
    for _, mes in re.findall(r'\b(\d{1,2})/(\d{1,2})(?:/\d{2,4})?\b', texto):
        if 1 <= int(mes) <= 12:
            meses.add(int(mes))
    return meses


def separar_referencias(texto):
    itens = []
    for parte in re.split(r'[\n;]+', texto or ''):
        parte = parte.strip()
        if not parte:
            continue
        pedacos = parte.split()
        if len(pedacos) > 1 and all(re.match(r'https?://', p) for p in pedacos):
            itens.extend(pedacos)
        else:
            itens.append(parte)
    return itens


def links(texto):
    return [l.rstrip(',;.') for l in re.findall(r'https?://\S+', texto or '')]


# ---------------------------------------------------------------------------
# Estado do repositório
# ---------------------------------------------------------------------------

class Acervo:
    """O que já existe no repositório, mais o que esta importação cria
    (para uma linha poder reaproveitar o que a anterior criou)."""

    def __init__(self, repo_uri, objetos, colecoes):
        self.repo = repo_uri
        self.objetos = objetos      # uri -> {pred: [valores]}
        self.colecoes = colecoes    # uri -> rótulo
        self.auxiliares = {}        # uri -> (descrição, [triplas]) criados pela importação
        self.eventos_novos = set()  # Eventos criados por linhas anteriores desta importação

    @classmethod
    def carregar(cls, repo_uri, consultar):
        objetos = {}
        for b in consultar(f"""
            SELECT ?s ?p ?o WHERE {{ ?s <{OBJ}dimensao> ?d . ?s ?p ?o . }}"""):
            objetos.setdefault(b['s']['value'], {}).setdefault(b['p']['value'], []).append(b['o']['value'])
        colecoes = {}
        for b in consultar(f"""
            SELECT ?c ?l WHERE {{
                ?c <{RDFS}subClassOf> <{repo_uri}#Acervo> .
                OPTIONAL {{ ?c <{RDFS}label> ?l . }}
            }}"""):
            colecoes[b['c']['value']] = b.get('l', {}).get('value') or b['c']['value'].split('#')[-1]
        return cls(repo_uri, objetos, colecoes)

    def novo_uri(self):
        return f'{self.repo}#{uuid.uuid4()}'

    def da_dimensao(self, dimensao):
        return {u: p for u, p in self.objetos.items() if OBJ + dimensao in p.get(OBJ + 'dimensao', [])}

    def titulo(self, u):
        return (self.objetos.get(u, {}).get(DC + 'title') or [''])[0]

    def _criar(self, dimensao, titulo, resumo, extras, descricao_aux):
        u = self.novo_uri()
        props = {RDF_TYPE: [OBJ + dimensao, OBJ + 'ObjetoDimensional'],
                 OBJ + 'dimensao': [OBJ + dimensao],
                 DC + 'title': [titulo], DC + 'abstract': [resumo], DC + 'description': ['']}
        triplas = [f'{uri(u)} <{RDF_TYPE}> <{OBJ}{dimensao}>',
                   f'{uri(u)} <{RDF_TYPE}> <{OBJ}ObjetoDimensional>',
                   f'{uri(u)} <{OBJ}dimensao> <{OBJ}{dimensao}>',
                   f'{uri(u)} <{DC}title> {lit(titulo)}',
                   f'{uri(u)} <{DC}abstract> {lit(resumo)}',
                   f'{uri(u)} <{DC}description> ""']
        for pred, termo, valor in extras:
            triplas.append(f'{uri(u)} <{pred}> {termo}')
            props.setdefault(pred, []).append(valor)
        self.objetos[u] = props
        self.auxiliares[u] = (descricao_aux, triplas)
        return u

    def lugar(self, municipio, apelidos):
        """URI do Lugar do município, criando-o se preciso. (uri, novo?)"""
        alvo = norm_lugar(apelidos.get(municipio['nome'], municipio['nome']))
        for u, p in self.da_dimensao('Lugar').items():
            if norm_lugar((p.get(DC + 'title') or [''])[0]) == alvo:
                return u, u in self.auxiliares
        lat, lon = municipio['latitude'], municipio['longitude']
        u = self._criar('Lugar', municipio['nome'],
                        f'Município de Goiás. Código IBGE {municipio["codigo_ibge"]}.',
                        [(WGS84 + 'lat', f'"{lat}"^^<{XSD_DECIMAL}>', lat),
                         (WGS84 + 'long', f'"{lon}"^^<{XSD_DECIMAL}>', lon)],
                        f'Lugar {municipio["nome"]} (IBGE {municipio["codigo_ibge"]})')
        return u, True

    def tempo_do_mes(self, mes):
        nome = NOMES_MESES[mes - 1]
        for u, p in self.da_dimensao('Tempo').items():
            if norm((p.get(DC + 'title') or [''])[0]) == norm(nome):
                return u, u in self.auxiliares
        u = self._criar('Tempo', nome, f'Mês de {nome.lower()}, para o que acontece todo ano nesse mês.',
                        [], f'Tempo {nome}')
        return u, True

    def colecao(self, rotulo):
        for u, r in self.colecoes.items():
            if norm(r) == norm(rotulo) or norm(u.split('#')[-1].replace('_', ' ')) == norm(rotulo):
                return u, u in self.auxiliares
        # Como no /class/create: espaços viram "_" ("Festa_de_colheita"),
        # aqui também sem acentos.
        local = norm(rotulo).replace(' ', '_')
        local = local[:1].upper() + local[1:]
        u = f'{self.repo}#{local}'
        self.colecoes[u] = rotulo
        self.auxiliares[u] = (f'Coleção {rotulo}', [
            f'{uri(u)} <{RDF_TYPE}> <{OWL_CLASS}>',
            f'{uri(u)} <{RDFS}label> {lit(rotulo)}',
            f'{uri(u)} <{RDFS}comment> "Criada pela importação de planilha."',
            f'{uri(u)} <{RDFS}subClassOf> {uri(self.repo + "#Acervo")}',
        ])
        return u, True


# ---------------------------------------------------------------------------
# Plano de cada linha
# ---------------------------------------------------------------------------

class Acao:
    def __init__(self, linha, titulo):
        self.linha = linha
        self.titulo = titulo
        self.situacao = ''        # criar, completar, duvida, ignorar, ja_importada
        self.uri = ''
        self.como_casou = ''
        self.municipio = ''
        self.triplas = []
        self.auxiliares = []      # URIs de Lugar/Tempo/Coleção de que a linha precisa
        self.preenchidos = []
        self.conflitos = []
        self.notas = []


def casar_evento(titulo, lugar_uri, eventos, novos=frozenset()):
    """(uri, como casou, situação) com situação 'completar', 'duvida' ou
    'criar'. Um Evento de outro lugar nunca é o mesmo. Sem lugar
    confirmado, só um título igual e longo (5 palavras ou mais) de um
    Evento que já estava no acervo completa direto: duas respostas da
    mesma planilha com o mesmo título genérico podem ser festas
    diferentes."""
    a = norm(titulo)
    melhor, melhor_razao, mesmo_lugar_melhor = None, 0.0, False
    duvida_lugar = None
    for u, p in eventos.items():
        lugares = set(p.get(OBJ + 'onde', []))
        if lugar_uri and lugares and lugar_uri not in lugares:
            continue
        mesmo_lugar = bool(lugar_uri and lugar_uri in lugares)
        razao = difflib.SequenceMatcher(None, a, norm((p.get(DC + 'title') or [''])[0])).ratio()
        if razao > melhor_razao:
            melhor, melhor_razao, mesmo_lugar_melhor = u, razao, mesmo_lugar
        if mesmo_lugar and razao >= 0.6 and (duvida_lugar is None or razao > duvida_lugar[1]):
            duvida_lugar = (u, razao)
    if melhor and melhor_razao >= 0.9:
        igual = a == norm((eventos[melhor].get(DC + 'title') or [''])[0])
        como = 'título igual' if igual else f'título quase igual ({melhor_razao:.2f})'
        if mesmo_lugar_melhor or (igual and len(a.split()) >= 5 and melhor not in novos):
            return melhor, como, 'completar'
        return melhor, como + ', lugar não confirmado', 'duvida'
    if melhor and melhor_razao >= 0.7:
        return melhor, f'título parecido ({melhor_razao:.2f})', 'duvida'
    if duvida_lugar:
        return duvida_lugar[0], f'mesmo lugar, título parecido ({duvida_lugar[1]:.2f})', 'duvida'
    return None, '', 'criar'


def _contem(existentes, valor):
    v = norm(valor)
    return any(norm(e) == v or (v and v in norm(e)) for e in existentes)


def planejar_linha(linha, dados, mapa, acervo, municipios, forcar):
    """Monta a Acao de uma linha da planilha."""
    titulo = capitalizar(dados.get('titulo', ''))
    acao = Acao(linha, titulo)
    if not titulo:
        acao.situacao = 'ignorar'
        acao.notas.append('sem nome da festa')
        return acao

    consentimento = norm(dados.get('consentimento', ''))
    regras = mapa.get('consentimento') or {}
    if 'consentimento' in mapa.get('colunas', {}):
        if consentimento.startswith(norm(regras.get('com_autor', '\0'))):
            autor = capitalizar(dados.get('autor', ''))
        elif consentimento.startswith(norm(regras.get('sem_autor', '\0'))):
            autor = ''
        else:
            acao.situacao = 'ignorar'
            acao.notas.append('sem consentimento para divulgar')
            return acao
    else:
        autor = ''

    resumo = dados.get('resumo', '')
    descricao = dados.get('descricao', '')
    if dados.get('agentes'):
        descricao = (descricao + '\n\n' if descricao else '') + 'Mestres e agentes: ' + dados['agentes']

    # Lugar
    municipio, origem, nota = achar_municipio(dados.get('municipio', ''), titulo, resumo, municipios)
    if nota:
        acao.notas.append(nota)
    lugar_uri = None
    if municipio:
        lugar_uri, novo = acervo.lugar(municipio, mapa.get('lugares_apelidos') or {})
        acao.municipio = f'{acervo.titulo(lugar_uri)} (pelo {origem}{", novo" if novo else ""})'
        if novo:
            acao.auxiliares.append(lugar_uri)

    # Mesmo Evento?
    eventos = acervo.da_dimensao(mapa.get('dimensao', 'Evento'))
    alvo, como, situacao = casar_evento(titulo, lugar_uri, eventos, acervo.eventos_novos)
    if linha in forcar.get('novas', set()) and situacao == 'duvida':
        alvo, como, situacao = None, 'nova por --novas', 'criar'
    if linha in forcar.get('casar', {}):
        alvo = forcar['casar'][linha]
        if alvo not in eventos:
            acao.situacao = 'ignorar'
            acao.notas.append(f'--casar: {alvo} não é um Evento do repositório')
            return acao
        como, situacao = 'escolhido por --casar', 'completar'
    acao.como_casou = como
    acao.situacao = situacao
    if situacao == 'duvida':
        acao.uri = alvo
        acao.notas.append(f'parece com "{acervo.titulo(alvo)}": use --novas {linha} ou --casar {linha}=<uri>')
        return acao

    if situacao == 'criar':
        dimensao = mapa.get('dimensao', 'Evento')
        alvo = acervo.novo_uri()
        acervo.eventos_novos.add(alvo)
        acervo.objetos[alvo] = {RDF_TYPE: [OBJ + dimensao, OBJ + 'ObjetoDimensional'],
                                OBJ + 'dimensao': [OBJ + dimensao], DC + 'title': [titulo]}
        acao.triplas += [f'{uri(alvo)} <{RDF_TYPE}> <{OBJ}{dimensao}>',
                         f'{uri(alvo)} <{RDF_TYPE}> <{OBJ}ObjetoDimensional>',
                         f'{uri(alvo)} <{OBJ}dimensao> <{OBJ}{dimensao}>',
                         f'{uri(alvo)} <{DC}title> {lit(titulo)}']
    acao.uri = alvo
    props = acervo.objetos[alvo]

    def unico(pred, valor, rotulo, termo=None):
        """Campo de um valor: preenche se vazio, conflito se diferente."""
        if not valor:
            return
        existentes = [e for e in props.get(pred, []) if str(e).strip()]
        if not existentes:
            acao.triplas.append(f'{uri(alvo)} <{pred}> {termo or lit(valor)}')
            props[pred] = [valor]
            acao.preenchidos.append(rotulo)
        elif not _contem(existentes, valor) and valor not in existentes:
            acao.conflitos.append(f'{rotulo}: o acervo já tem outro valor')

    def varios(pred, valores, rotulo, como_uri=False):
        novos = 0
        for v in valores:
            if v and v not in props.get(pred, []) and not (not como_uri and _contem(props.get(pred, []), v)):
                acao.triplas.append(f'{uri(alvo)} <{pred}> {uri(v) if como_uri else lit(v)}')
                props.setdefault(pred, []).append(v)
                novos += 1
        if novos:
            acao.preenchidos.append(f'{rotulo} ({novos})')

    if situacao == 'criar':
        # Evento novo tem sempre resumo e descrição, como no /dim/create.
        acao.triplas.append(f'{uri(alvo)} <{DC}abstract> {lit(resumo)}')
        acao.triplas.append(f'{uri(alvo)} <{DC}description> {lit(descricao)}')
        props[DC + 'abstract'] = [resumo]
        props[DC + 'description'] = [descricao]
        acao.preenchidos += [r for r, v in (('resumo', resumo), ('descrição', descricao)) if v]
    else:
        unico(DC + 'abstract', resumo, 'resumo')
        unico(DC + 'description', descricao, 'descrição')

    if lugar_uri:
        unico(OBJ + 'onde', lugar_uri, 'onde', uri(lugar_uri))

    texto_data = dados.get('data', '')
    unico(DC + 'temporal', texto_data, 'data (texto)')
    meses = meses_no_texto(texto_data)
    if len(meses) == 1:
        tempo_uri, novo = acervo.tempo_do_mes(meses.pop())
        if novo:
            acao.auxiliares.append(tempo_uri)
        if props.get(OBJ + 'quando'):
            if tempo_uri not in props[OBJ + 'quando']:
                acao.notas.append('já tem obj:quando; o mês da planilha não foi ligado')
        else:
            unico(OBJ + 'quando', tempo_uri, f'quando ({acervo.titulo(tempo_uri)})', uri(tempo_uri))
            unico(OBJ + 'periodicidade', 'Anual', 'periodicidade Anual')
    elif texto_data:
        acao.notas.append('data sem um mês único: só o texto foi guardado')

    tipo = dados.get('tipo', '')
    if tipo:
        rotulo = None
        for chave, valor in (mapa.get('colecoes') or {}).items():
            if norm(chave) == norm(tipo):
                rotulo = valor
        if rotulo:
            colecao_uri, novo = acervo.colecao(rotulo)
            if novo:
                acao.auxiliares.append(colecao_uri)
            unico(OBJ + 'colecao', colecao_uri, f'coleção {rotulo}', uri(colecao_uri))
        else:
            acao.notas.append(f'tipo sem coleção no mapa: {tipo}')

    varios(DC + 'references', separar_referencias(dados.get('referencias', '')), 'referências')
    varios(SCHEMA_MEDIA, links(dados.get('midias', '')), 'mídias')
    if autor:
        varios(DC + 'contributor', [autor], 'autor')

    if situacao == 'completar' and not acao.triplas:
        acao.notas.append('nada a acrescentar')
    return acao


# ---------------------------------------------------------------------------
# Planilha, log e gravação
# ---------------------------------------------------------------------------

def ler_planilha(caminho, mapa):
    """[(número da linha na planilha, {campo: texto})]"""
    wb = openpyxl.load_workbook(caminho, read_only=True, data_only=True)
    aba = mapa.get('aba', 0)
    ws = wb.worksheets[aba] if isinstance(aba, int) else wb[aba]
    linhas = ws.iter_rows(values_only=True)
    cabecalho = [norm(c) for c in next(linhas)]
    indices = {}
    for campo, inicio in (mapa.get('colunas') or {}).items():
        achados = [i for i, c in enumerate(cabecalho) if c.startswith(norm(inicio))]
        if len(achados) != 1:
            raise SystemExit(f'Coluna "{inicio}" ({campo}): '
                             f'{"não encontrada" if not achados else "aparece mais de uma vez"} na planilha.')
        indices[campo] = achados[0]
    resultado = []
    for numero, valores in enumerate(linhas, start=2):
        if not any(v not in (None, '') for v in valores):
            continue
        resultado.append((numero, {campo: celula(valores[i]) if i < len(valores) else ''
                                   for campo, i in indices.items()}))
    return resultado


def sha256(caminho):
    h = hashlib.sha256()
    with open(caminho, 'rb') as f:
        for bloco in iter(lambda: f.read(65536), b''):
            h.update(bloco)
    return h.hexdigest()


def abrir_log():
    caminho = caminho_banco()
    caminho.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(caminho)
    con.executescript(ESQUEMA_LOG)
    return con


def gravar_relatorio(caminho, acoes):
    with open(caminho, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['linha', 'situacao', 'festa', 'evento', 'como_casou', 'municipio',
                    'preenchidos', 'conflitos', 'observacoes'])
        for a in acoes:
            w.writerow([a.linha, a.situacao, a.titulo, a.uri, a.como_casou, a.municipio,
                        '; '.join(a.preenchidos), '; '.join(a.conflitos), '; '.join(a.notas)])


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('planilha', help='arquivo .xlsx')
    parser.add_argument('--repo', required=True, help='repositório (URI ou slug)')
    parser.add_argument('--mapa', required=True, help='mapa das colunas (YAML)')
    parser.add_argument('--apply', action='store_true', help='grava no Fuseki')
    parser.add_argument('--linhas', help='só estas linhas da planilha (ex.: 2-10,14)')
    parser.add_argument('--novas', default='', help='linhas em dúvida que viram Eventos novos')
    parser.add_argument('--casar', action='append', default=[],
                        help='LINHA=URI: linha em dúvida completa este Evento (pode repetir)')
    parser.add_argument('--relatorio', help='CSV do relatório (padrão: ao lado da planilha)')
    args = parser.parse_args()

    mapa = yaml.safe_load(open(args.mapa, encoding='utf-8'))
    linhas = ler_planilha(args.planilha, mapa)
    escolhidas = faixa_linhas(args.linhas) if args.linhas else None

    nome, repo_uri = fuseki_scripts.escolher_repositorios(args.repo)[0]
    acervo = Acervo.carregar(repo_uri, lambda q: fuseki_scripts.consultar(repo_uri, q))
    municipios = carregar_municipios()

    forcar = {'novas': faixa_linhas(args.novas), 'casar': {}}
    for item in args.casar:
        n, _, alvo = item.partition('=')
        forcar['casar'][int(n)] = alvo if '://' in alvo else f'{repo_uri}#{alvo}'

    hash_arquivo = sha256(args.planilha)
    con = abrir_log()
    ja = {r[0]: r[1] for r in con.execute(
        'SELECT linha, uri FROM importacoes WHERE arquivo_sha256 = ? AND repositorio = ?',
        (hash_arquivo, repo_uri))}

    acoes = []
    for numero, dados in linhas:
        if escolhidas is not None and numero not in escolhidas:
            continue
        if numero in ja:
            acao = Acao(numero, capitalizar(dados.get('titulo', '')))
            acao.situacao, acao.uri = 'ja_importada', ja[numero]
        else:
            acao = planejar_linha(numero, dados, mapa, acervo, municipios, forcar)
        acoes.append(acao)

    relatorio = args.relatorio or str(Path(args.planilha).with_suffix('')) + '.relatorio.csv'
    gravar_relatorio(relatorio, acoes)

    print(f'{nome or repo_uri} ({repo_uri})')
    print(f'Planilha: {args.planilha} ({len(linhas)} linhas com dados)\n')
    for a in acoes:
        detalhe = a.como_casou or ''
        print(f'  linha {a.linha:>3} [{a.situacao.upper()}] {a.titulo[:70]}'
              + (f' | {detalhe}' if detalhe else '')
              + (f' | onde: {a.municipio}' if a.municipio else ''))
        for c in a.conflitos:
            print(f'            conflito: {c}')
        for n in a.notas:
            print(f'            obs.: {n}')

    gravar = [a for a in acoes if a.situacao in ('criar', 'completar') and a.triplas]
    auxiliares = []
    for a in gravar:
        auxiliares += [u for u in a.auxiliares if u not in auxiliares]
    contagem = {}
    for a in acoes:
        contagem[a.situacao] = contagem.get(a.situacao, 0) + 1
    print('\nResumo: ' + ', '.join(f'{k}: {v}' for k, v in sorted(contagem.items())))
    for u in auxiliares:
        print(f'  novo: {acervo.auxiliares[u][0]}')
    print(f'Relatório: {relatorio}')

    if not args.apply:
        print('\nSimulação: nada foi gravado. Revise o relatório e rode de novo com --apply.')
        return

    atualizar = lambda triplas: fuseki_scripts.atualizar(
        repo_uri, 'INSERT DATA {\n' + ' .\n'.join(triplas) + ' .\n}')
    for u in auxiliares:
        atualizar(acervo.auxiliares[u][1])
    agora = datetime.now().isoformat(timespec='seconds')
    for a in gravar:
        atualizar(a.triplas)
        con.execute('INSERT OR REPLACE INTO importacoes VALUES (?, ?, ?, ?, ?, ?)',
                    (hash_arquivo, a.linha, repo_uri, a.uri, a.situacao, agora))
        con.commit()
    con.close()
    print(f'\nGravado: {len(gravar)} linha(s), {len(auxiliares)} objeto(s) novo(s) de apoio.')


if __name__ == '__main__':
    sys.exit(main())
