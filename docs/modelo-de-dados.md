# Modelo de dados

[← Visão geral](README.md)

O acervo é um grafo RDF por repositório, descrito pela microontologia `objetos.owl` (`obj:` = `http://guara.ueg.br/ontologias/v1/objetos#`). Os campos extras de cada tipo de objeto vêm do vocabulário (`gv:` = `https://guara.ueg.br/vocabulario#`), descrito em SHACL.

## Classes e relações centrais

```mermaid
classDiagram
    class ObjetoDigital
    class ObjetoFisico {
        dc:title
        dc:abstract
        dc:description
        obj:tipoFisico
        obj:colecao
        schema:associatedMedia
    }
    class ObjetoDimensional {
        dc:title
        dc:abstract
        dc:description
        obj:dimensao
    }
    class Pessoa {
        obj:alcunha
        obj:dataNascimento
        obj:dataMorte
    }
    class Lugar {
        wgs84:lat
        wgs84:long
    }
    class Tempo {
        obj:dataInicio
        obj:dataFim
    }
    class Evento {
        obj:dataInicio
        obj:dataFim
        obj:periodicidade
    }
    ObjetoDigital <|-- ObjetoFisico
    ObjetoDigital <|-- ObjetoDimensional
    ObjetoDimensional <|-- Pessoa
    ObjetoDimensional <|-- Lugar
    ObjetoDimensional <|-- Tempo
    ObjetoDimensional <|-- Evento
    ObjetoDigital --> Pessoa : obj:quem
    ObjetoDigital --> Evento : obj:oque
    ObjetoDigital --> Lugar : obj:onde
    ObjetoDigital --> Tempo : obj:quando
    Pessoa --> Lugar : obj:localNascimento / obj:localMorte
    Lugar --> Lugar : obj:onde (está contido em)
```

| Termo | Tipo | Significado |
|---|---|---|
| `obj:quem`, `obj:oque`, `obj:onde`, `obj:quando` | relação | **Relações centrais**: ligam qualquer objeto a uma Pessoa, um Evento, um Lugar ou um Tempo. |
| `obj:onde` entre dois lugares | relação | "Está contido em": Igreja do Rosário `obj:onde` Cidade de Goiás `obj:onde` Goiás. `obj:onde+` sobe a cadeia. |
| `obj:localNascimento`, `obj:localMorte` | relação | Pessoa → Lugar. Especializam `obj:onde` (`rdfs:subPropertyOf`); equivalentes a `schema:birthPlace` e `schema:deathPlace`. |
| `obj:tipoFisico` | relação | Objeto físico → tipo físico: `obj:Bibliotecario`, `obj:Arqueologico`, `obj:Museologico`, `obj:ArquivisticoDocumental`, `obj:ImageticoSonoro`. |
| `obj:colecao` | relação | Objeto físico → coleção (classe OWL do repositório, abaixo de `:Acervo`). |
| `obj:dimensao` | relação | Objeto dimensional → `obj:Pessoa`, `obj:Lugar`, `obj:Tempo` ou `obj:Evento` (repete o `rdf:type`). |
| `obj:temRelacao` | relação | Ligação genérica a outro recurso. |
| `schema:associatedMedia` | literal | Caminho do arquivo ou link de uma mídia. |
| `dc:temporal` | texto | Quando acontece, no texto original da fonte ("Último final de semana de junho"). Usado pela importação de planilhas. |
| `dc:references` | texto | Referência ou link de uma produção sobre o objeto (pesquisa, livro, vídeo). Um valor por referência. |
| `dc:contributor` | texto | Quem contribuiu com o registro (por exemplo, o pesquisador que respondeu à captação), só com autorização para identificar. Não é `obj:quem`, que liga as pessoas do objeto. |
| `obj:transcricao` | texto | Transcrição do objeto físico (texto de documento, inscrições, falas de áudio e vídeo). Campo de texto longo na aba "Outros dados" de todos os tipos físicos; um valor por objeto. |
| `obj:alcunha` | texto | Apelido da pessoa. |
| `obj:dataNascimento`, `obj:dataMorte`, `obj:dataInicio`, `obj:dataFim` | data | `AAAA` (`xsd:gYear`), `AAAA-MM` (`xsd:gYearMonth`) ou `AAAA-MM-DD` (`xsd:date`). Início e fim equivalem a `schema:startDate` e `schema:endDate`. |
| `obj:periodicidade` | texto | Única, Semanal, Mensal, Semestral, Anual, Bienal ou Irregular. Opcional. |
| `wgs84:lat`, `wgs84:long` | decimal | Coordenadas (W3C Basic Geo, `http://www.w3.org/2003/01/geo/wgs84_pos#`). |

Propriedades obsoletas, marcadas com `owl:deprecated` em `objetos.owl`: `obj:latitude`, `obj:longitude`, `obj:coordenadas` e `obj:dataEvento`.

O Fuseki não faz inferência: uma consulta só por `obj:onde` não encontra `obj:localNascimento` nem `obj:localMorte`. Para incluí-los, use `obj:onde|obj:localNascimento|obj:localMorte`.

## Exemplo

```turtle
@prefix :      <https://guara.ueg.br/fuseki/festas_populares#> .
@prefix obj:   <http://guara.ueg.br/ontologias/v1/objetos#> .
@prefix gv:    <https://guara.ueg.br/vocabulario#> .
@prefix dc:    <http://purl.org/dc/terms/> .
@prefix xsd:   <http://www.w3.org/2001/XMLSchema#> .

:estandarte a obj:ObjetoFisico ;
    dc:title "Estandarte da Folia de Reis" ;
    obj:tipoFisico obj:Museologico ;
    gv:numeroTombo "MUS-0042" ;
    gv:dataProducao "1932"^^xsd:gYear ;
    obj:oque :folia ;
    obj:onde :igrejaRosario .

:folia a obj:Evento, obj:ObjetoDimensional ;
    dc:title "Folia de Reis" ;
    obj:periodicidade "Anual" ;
    obj:onde :cidadeGoias .

:igrejaRosario a obj:Lugar, obj:ObjetoDimensional ;
    dc:title "Igreja do Rosário" ;
    obj:onde :cidadeGoias .
```

## Vocabulário

O vocabulário define os campos de "Outros dados" de cada tipo de objeto. Fica em `ontology/vocabulario.ttl`, carregado no dataset `vocabulario` pelo script `carregar_vocabulario.py`.

- Cada **perfil** é um `sh:NodeShape` com `sh:targetClass` (o tipo) e uma lista de campos (`sh:property`).
- Cada **campo** é um `sh:PropertyShape`: `sh:path` (a propriedade gravada), `sh:name`, `sh:description`, `sh:datatype`, `sh:order`, e opcionalmente `gv:multilinha` e `gv:situacao "inativo"`.
- **Herança:** um tipo declarado com `rdfs:subClassOf` herda os campos do tipo mais geral; os do mais geral vêm primeiro.
- O valor é gravado direto no objeto, com o tipo XSD do campo: `<objeto> gv:numeroTombo "123"`. Cada campo guarda um valor.

| Perfil | Tipo | Campos |
|---|---|---|
| Bibliotecário | `obj:Bibliotecario` | `gv:isbn`, `gv:editora`, `obj:transcricao` |
| Arqueológico | `obj:Arqueologico` | `gv:sitioArqueologico`, `gv:periodoHistorico`, `obj:transcricao` |
| Museológico | `obj:Museologico` | `gv:numeroTombo`, `gv:periodoHistorico`, `gv:dataProducao`, `obj:transcricao` |
| Arquivístico-documental | `obj:ArquivisticoDocumental` | `gv:tipologiaDocumental`, `gv:suporte`, `obj:transcricao` |
| Imagético-sonoro | `obj:ImageticoSonoro` | `gv:suporte`, `obj:duracao` (`xsd:duration`; digitada `01:20:00`), `gv:dataProducao`, `obj:transcricao` |
| Pessoa, Lugar, Tempo, Evento | `obj:Pessoa` etc. | sem campos próprios (os dados básicos estão na microontologia) |

## Banco relacional (SQLite)

| Tabela | Conteúdo |
|---|---|
| `usuarios` | slug, nome, e-mail (único), hash da senha, permissão (`admin` ou `curador`), data de criação |
| `usuario_repositorio` | Repositórios (slugs) a que cada usuário está vinculado |
| `sessoes` | Tokens de sessão e validade (24 horas) |
| `importacoes` | Linhas de planilha já importadas: hash do arquivo, linha, repositório, URI gravada, situação e data. Evita gravar duas vezes. |
