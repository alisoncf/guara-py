# Decisões

[← Visão geral](README.md)

Registrar aqui cada decisão, com data, e retirá-la da lista de pendências.

## Decisões registradas

### 21/12/2026 — princípio

| Tema | Decisão | Situação |
|---|---|---|
| Relações centrais e microontologias | As relações centrais (`obj:quem`, `obj:oque`, `obj:onde`, `obj:quando`) e a essência simples das microontologias permanecem. Antes de criar uma propriedade ou trazer um termo de outra ontologia, verifica-se se uma relação central já expressa o mesmo sentido. Ontologias externas entram só como equivalência ou para o que o núcleo não cobre. | Vale para tudo |

### 21/12/2026 — usuários e acesso

| Tema | Decisão | Situação |
|---|---|---|
| Onde ficam os usuários | Usuários e sessões saem do grafo e vão para SQLite (arquitetura híbrida). O acervo continua no Fuseki. | Implementado e migrado |
| Cadastro de usuários | Só o adm cadastra usuários (`/acesso/add_user`). | Implementado |
| Criação de repositórios | Só o adm cria repositórios e envia o avatar. | Implementado |
| Escrita por repositório | O curador só grava nos repositórios a que está vinculado; o adm grava em qualquer repositório do acervo. Mídias só são enviadas ou retiradas de um objeto que existe no repositório informado. | Implementado |
| Datasets internos | As rotas do acervo só aceitam `https://guara.ueg.br/fuseki/<nome>`. Outros endereços e os datasets do sistema (`usuarios`, `repositoriosamigos`, `vocabulario`) são recusados (400), na leitura e na escrita. Nenhum repositório pode ser criado com esses nomes. | Implementado |

### 21/12/2026 — vocabulário, etapa 1

| Tema | Decisão | Situação |
|---|---|---|
| Onde fica o vocabulário | Dataset próprio `vocabulario`, descrito em perfis SHACL, público. | Implementado |
| Namespace | `https://guara.ueg.br/vocabulario#` (`gv:`). Sem versão no endereço, porque o vocabulário cresce aos poucos. | Implementado |
| Edição do vocabulário | Até a etapa 2, pelo arquivo `ontology/vocabulario.ttl`, versionado, e pelo script de carga. | Implementado |
| Tipos de objeto e vocabulários | Cada tipo tem um perfil; subtipos (`rdfs:subClassOf`) herdam os campos. Permite, por exemplo, um tipo Filme com campos próprios. | Implementado (o modelo); nenhum subtipo cadastrado |
| Tipos físicos | Gravados como URIs da ontologia (`obj:Museologico`, `obj:ArquivisticoDocumental`, `obj:ImageticoSonoro`...). Nomes antigos migrados. | Implementado e migrado |
| Data de produção | `gv:dataProducao`; `obj:dataCriacao` fica para a data do cadastro. | Implementado |
| Duração | Digitada `01:20:00`, gravada como `xsd:duration` (`PT1H20M`). | Implementado |
| Datas incompletas | `AAAA`, `AAAA-MM` e `AAAA-MM-DD`, gravadas como `xsd:gYear`, `xsd:gYearMonth` e `xsd:date`. | Implementado |
| Coordenadas | `wgs84:lat` e `wgs84:long` decimais (W3C Basic Geo), no lugar do uso incorreto de `geo:lat`/`geo:lon`. | Implementado e migrado |
| Excluir objeto | Apaga também as ligações de outros objetos que apontavam para ele. | Implementado |

### 21/12/2026 — dados básicos das dimensões

| Tema | Decisão | Situação |
|---|---|---|
| Termos dos dados básicos | Termos da microontologia: `obj:localNascimento`, `obj:localMorte` (especializações de `obj:onde`), `obj:dataInicio`, `obj:dataFim`, `obj:periodicidade`. O schema.org fica só como `owl:equivalentProperty`. | Implementado e migrado |
| Local de nascimento e de morte | Ligações para um Lugar do repositório, não texto. | Implementado |
| Lugar maior | Sem campos de município, UF ou país: um lugar se liga ao lugar que o contém por `obj:onde`, editado em Relações. Ciclos são recusados. | Implementado |
| Periodicidade | Opcional, só em Evento: Única, Semanal, Mensal, Semestral, Anual, Bienal, Irregular. | Implementado |
| Documentação | A especificação passa a viver em `docs/`, em markdown, junto com o código, com a API em OpenAPI (`docs/openapi.yaml`) servida pelo Swagger. | Feito |

## Ainda pendentes

- **Excluir coleção com objetos:** a exclusão de coleção confere subclasses, mas ainda não confere se há objetos físicos na coleção ([RF04](requisitos/RF04-colecoes.md)).
- **Repositório MPL:** está cadastrado em `repositoriosamigos`, mas o Fuseki não tem o dataset `mplobj`.
- **Dataset `usuarios` antigo:** pode ser removido do Fuseki depois de alguns dias de uso estável do SQLite.
- **Datas aproximadas** ("década de 1930", "c. 1932"): etapa própria, provavelmente como intervalo de início e fim com marca de aproximada.
- **Outros dados básicos de Pessoa e Evento** (ocupação, gênero, organizador): avaliar.
- **Subtipos de objetos dimensionais** (por exemplo, Festa popular como subtipo de Evento, com perfil próprio).
- **Etapas seguintes do vocabulário:** atributos criados por curadores (com níveis de curadoria e governança a definir) e catálogo de ontologias externas para reaproveitamento.
