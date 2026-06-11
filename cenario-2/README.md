# dgs-ai-first — Cenário 2 (Branch: cenario-2)
## Trilha de Certificação AI First — DB1 Global Software

**Papel:** Desenvolvedor  
**Exercícios:** 2.1, 2.2, 2.3 — Fase de Estruturação do Trabalho  
**Projeto:** NovaTech — Assistente de Atendimento com RAG  
**Prazo de entrega:** 18/06  

---

## Contexto

Continuação do Cenário 1 (protótipo RAG com ChromaDB/TF-IDF open-source).
Nesta fase o trabalho foi estruturar o ambiente, os padrões e os artefatos que governam o desenvolvimento do assistente NovaTech em produção com Azure.

---

## Estrutura do repositório (cenario-2/)
```
cenario-2/
├── .mcp/
│   └── mcp.json                     ← Dev 2.1: configuração dos 4 MCP servers locais
├── docs/
│   ├── EX-2.1-mcp-mapping.md        ← Dev 2.1: mapeamento necessidade → server + riscos de segurança
│   ├── EX-2.2-revisao-critica.md    ← Dev 2.2: revisão crítica do código gerado
│   └── EX-2.3-skills-strategy.md   ← Dev 2.3: árvore de skills + mapeamento multi-papel
├── evidence/                        ← Prints de evidência de execução real (obrigatórios)
│   ├── print-2.1-a-mcp-doc.png      ← Agente lendo docs/novatech/ via MCP
│   ├── print-2.1-b-mcp-chunk.png    ← Agente recuperando chunk POL-001-B (gabarito Anexo B)
│   ├── print-2.1-c-mcp-git.png      ← Agente lendo histórico git via MCP
│   ├── print-2.1-mcp-mapping.png    ← .mcp/mcp.json + EX-2.1 criados
│   ├── print-2.2-a-tasks.png        ← tasks.md com 7 tasks atômicas
│   ├── print-2.2-b-handler.png      ← handler.ts gerado com TypeScript + Zod
│   ├── print-2.2-EX-2.2-revisao-critica.png ← Revisão crítica documentada
│   └── print-2.3-skill.png          ← typescript-conventions.md com DO/DON'T
├── skills/
│   └── foundation/
│       └── typescript-conventions.md ← Dev 2.3: SKILL.md Foundation (267 linhas)
├── specs/
│   └── query-endpoint/
│       └── tasks.md                 ← Dev 2.2: 7 tasks atômicas com critérios verificáveis
└── src/
    └── functions/
        └── query/
            ├── handler.ts           ← Dev 2.2: Azure Function v4, TypeScript strict
            └── validator.ts         ← Dev 2.2: schemas Zod de input/output
```

---

## Exercícios entregues

### Dev 2.1 — Configuração de MCP servers
Configuração de 4 MCP servers locais e gratuitos para o projeto `novatech-assistant`:
- `filesystem-code`: leitura + escrita em `./src`, `./specs`, `./skills`, `./docs/adr`
- `filesystem-readonly`: somente leitura em `./docs/novatech` e `./data/retrieval-corpus`
- `git`: histórico, diff e branches do repositório local
- `memory`: grafo persistente de decisões arquiteturais e linguagem ubíqua

Evidência real: o agente leu documentação da NovaTech, recuperou o Chunk POL-001-B para a pergunta sobre carga perigosa (coerente com gabarito do Anexo B), e leu o histórico git — tudo via MCP servers ativos.

### Dev 2.2 — Implementação com SDD
Conversão do `plan.md` do query endpoint em 7 tasks atômicas, implementação da TASK-001 com TypeScript/Zod/Azure Functions v4, e revisão crítica com 2 problemas reais identificados:
1. Internals do Zod vazando para o cliente na resposta 400
2. Ausência de try/catch global expondo HTTP 500 sem JSON estruturado

Conecta com Cenário 1: protótipo ChromaDB/TF-IDF validou a abordagem; este é o código de produção com Azure (ADR-0002, ADR-0003).

### Dev 2.3 — Estratégia de skills
Árvore de 14 skills (4 Foundation, 7 Domain, 3 Artifact) com visão multi-papel: Product Specialist cria 2 skills de domínio, QA cria 2 skills de teste. SKILL.md Foundation (`typescript-conventions.md`) com 19 regras prescritivas, exemplos DO/DON'T em TypeScript real e 7 anti-padrões de LLM.

---

## Ferramentas utilizadas

| Ferramenta | Uso |
|------------|-----|
| Claude Code (CLI) | Agente principal com MCP servers ativos — gerou configs, código, specs e skills |
| MCP servers locais | filesystem, git, memory — acesso ao repositório e documentação NovaTech |
| Git Bash | Commits, branches e push para o GitHub |

> **Nota:** Claude Code foi utilizado como agente (equivalente ao Copilot Agent Mode) com MCP servers locais ativos, atendendo ao requisito de execução real com evidência.

---

## Como executar o pipeline localmente

```bash
# Pré-requisitos: Node.js 20+, Python 3.11+ (para uvx)
npm install -g @modelcontextprotocol/server-filesystem
pip install mcp-server-git

# Iniciar Claude Code com MCP servers
cd novatech-assistant
claude
```
