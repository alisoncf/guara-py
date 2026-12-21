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

### 21/12/2026 — API e segurança

| Tema | Decisão | Situação |
|---|---|---|
| Swagger | Só no desenvolvimento (`FLASK_ENV=development`). Em produção fica desligado, porque o *Execute* gravaria nos dados reais; `SWAGGER_ATIVO=1` liga. A especificação continua em `docs/openapi.yaml`. | Implementado |
| Brecha no dataset `usuarios` | Rotas públicas (`/relation/list`, `/vocabulario/valores`) liam qualquer dataset informado, inclusive o `usuarios` antigo. Fechada pela regra de datasets internos (ver usuários e acesso). | Corrigido em produção |
| Limite de requisições | Um módulo só (`app/limite_requisicoes.py`), com contador por rota: SPARQL público e busca, 30 por minuto por IP. Com `X-Forwarded-For` confiado, vale o IP que o Nginx acrescentou (o primeiro valor pode ser forjado). | Implementado |
| Validação do SPARQL público | Roda com pilha e limite de recursão maiores: consultas válidas com muitas funções aninhadas (como a busca sem acento) eram recusadas como inválidas. | Implementado |

### 21/12/2026 — busca em linguagem natural

| Tema | Decisão | Situação |
|---|---|---|
| Papel da IA | A IA só **entende** a pergunta: preenche o formulário das quatro dimensões (quem, o quê, onde, quando) e o tipo de pergunta. Quem responde é o acervo, por uma consulta SPARQL sobre as relações centrais. A frase da resposta é montada sem IA, com o que o acervo devolveu: não há como inventar. | Implementado ([RF11](requisitos/RF11-assistencia-ia.md)) |
| Modelo | Pequeno e local: Ollama com `qwen3.5:4b`, saída JSON travada por esquema, sem raciocínio. Container próprio, sem porta publicada, uma pergunta por vez, até 6 CPUs e 12 GB. | Implementado (compose de desenvolvimento) |
| Sem IA | Se o Ollama cair ou responder algo inválido, a pergunta vira busca por palavras. A busca nunca para por causa da IA. | Implementado |
| Correção pelo usuário | O que a IA entendeu aparece como etiquetas; tirar uma reenvia só o formulário, sem chamar a IA. | Implementado |
| Como um termo casa | Palavra inteira, sem maiúsculas nem acentos, com "s" final opcional. Em "o quê", só eventos e objetos físicos; o resumo conta só nos objetos físicos, para um evento que apenas cita o termo não levar o lugar ou a data dele para a resposta. | Implementado |
| Onde | Vale `obj:onde`, `obj:localNascimento` e `obj:localMorte`, subindo a cadeia "está contido em" (`obj:onde*`). | Implementado |
| Exibição | Mapa (pergunta "onde" com coordenadas), linha do tempo (pergunta "quando", ordenada por `obj:dataInicio`, ano ou mês) ou cartões, com link para cada registro. | Implementado |

## Ainda pendentes

- **Excluir coleção com objetos:** a exclusão de coleção confere subclasses, mas ainda não confere se há objetos físicos na coleção ([RF04](requisitos/RF04-colecoes.md)).
- **Repositório MPL:** está cadastrado em `repositoriosamigos`, mas o Fuseki não tem o dataset `mplobj`.
- **Dataset `usuarios` antigo:** remover do Fuseki e trocar as senhas de quem estava nele, já que ele pôde ser lido pelas rotas públicas até a correção.
- **Ollama em produção:** acrescentar o serviço ao compose do servidor (rede `guara-net`) e baixar o modelo ([arquitetura](arquitetura.md#ollama)).
- **IP real no limite de requisições:** conferir `SPARQL_PUBLICO_CONFIAR_X_FORWARDED_FOR=1` no `.env` do servidor; sem ele, o limite vale para todos os visitantes somados.
- **Ligações nos dados das festas:** a busca depende delas. Em `festas_populares`, só 3 das 16 festas têm `obj:quando`; 4 não têm nem `obj:onde` nem `obj:quando` (Moagem de Água Fria, marmelo do Mesquita, milho de Águas Lindas, Folias de Reis de Itaguari); nenhum objeto físico está ligado a uma festa por `obj:oque`; nenhum lugar está ligado ao lugar que o contém. Nenhuma festa tem `obj:dataInicio` nem `obj:periodicidade`.
- **Datas aproximadas** ("década de 1930", "c. 1932"): etapa própria, provavelmente como intervalo de início e fim com marca de aproximada.
- **Outros dados básicos de Pessoa e Evento** (ocupação, gênero, organizador): avaliar.
- **Subtipos de objetos dimensionais** (por exemplo, Festa popular como subtipo de Evento, com perfil próprio).
- **Etapas seguintes do vocabulário:** atributos criados por curadores (com níveis de curadoria e governança a definir) e catálogo de ontologias externas para reaproveitamento.
