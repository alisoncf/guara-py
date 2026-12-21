# Atores e perfis de acesso

[← Visão geral](README.md)

Correspondência entre os atores dos requisitos e as permissões do back-end (coluna `permissao` da tabela `usuarios`, no SQLite).

| Ator | Permissão no sistema | Escopo | Observação |
|---|---|---|---|
| Adm | `admin` | Entra nos repositórios a que está vinculado; grava em qualquer repositório do acervo | Cria repositórios, envia o avatar e cadastra curadores. Também faz tudo o que o curador faz. |
| Curador | `curador` | Repositórios vinculados ao usuário | Mantém coleções, objetos físicos e dimensionais, relações e mídias. |
| Visitante | sem login | — | Navega pelos repositórios, coleções, objetos, vocabulário e grafo de relações. |
| Consumidor de dados abertos | sem login (serviço) | Datasets públicos | Consulta o endpoint SPARQL público ([RF12](requisitos/RF12-sparql-publico.md)). |
| Gemini | serviço externo | — | Sugere dados de cidades e eventos ([RF11](requisitos/RF11-assistencia-ia.md)). |
| Ollama | serviço interno | — | Modelo pequeno que interpreta a pergunta da busca em linguagem natural ([RF11](requisitos/RF11-assistencia-ia.md)). Só o back-end o acessa. |

## Regras de acesso (implementadas)

Especificação completa: [RF01 — Acessar o sistema](requisitos/RF01-acesso.md) e [RF02 — Usuários](requisitos/RF02-usuarios.md).

- Leitura é pública. Só as rotas que criam, alteram ou excluem exigem login.
- O login é feito num repositório: o usuário precisa estar vinculado a ele.
- A sessão vale 24 horas.
- Só o adm cria repositórios e cadastra usuários. Cadastrar um e-mail que já existe apenas vincula os repositórios novos à conta.
- O curador só grava nos repositórios vinculados a ele (403 nos outros). O adm grava em qualquer repositório do acervo.
- As rotas só aceitam repositórios do acervo (`https://guara.ueg.br/fuseki/<nome>`); os datasets internos do sistema nunca são lidos nem alterados por elas.

## Casos de uso

```mermaid
flowchart LR
    adm((Adm))
    curador((Curador))
    visitante((Visitante))
    consumidor((Consumidor de dados abertos))
    gemini((Gemini))
    ollama((Ollama))

    subgraph Acesso
        RF01[RF01 Acessar o sistema]
        RF02[RF02 Manter usuários]
        RF03[RF03 Manter repositórios]
    end
    subgraph Catalogação
        RF04[RF04 Manter coleções]
        RF05[RF05 Manter objetos físicos]
        RF06[RF06 Manter objetos dimensionais]
        RF07[RF07 Manter relações]
        RF08[RF08 Manter mídias]
    end
    subgraph Apoio à curadoria
        RF10[RF10 Sugerir ligações]
        RF11[RF11 Assistência por IA]
    end
    subgraph Consulta
        RF09[RF09 Consultar vocabulário]
        RF12[RF12 Consultar dados abertos]
        RF13[RF13 Explorar o acervo]
    end

    adm --> RF02 & RF03
    adm --> RF01
    curador --> RF01 & RF04 & RF05 & RF06 & RF07 & RF08 & RF10 & RF11
    visitante --> RF09 & RF11 & RF13
    consumidor --> RF12
    RF11 --> gemini & ollama
```

O adm herda todos os casos de uso do curador.
