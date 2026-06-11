# EX-2.3 — Skills Strategy: novatech-assistant

> Árvore completa de skills seguindo a hierarquia Foundation → Domain → Artifact.
> Skills marcadas com ⬜ existem como stubs e precisam ser preenchidas.
> Skills marcadas com 🆕 não existem ainda e devem ser criadas.

---

## Árvore de skills

```
skills/
├── foundation/                   ← convenções globais, todas as outras dependem daqui
│   ├── typescript-conventions.md ⬜  (base obrigatória)
│   ├── error-handling.md         ⬜
│   ├── project-structure.md      ⬜
│   └── logging-conventions.md    🆕  (extraído de typescript-conventions: regras pino)
│
├── domain/                       ← padrões por camada de tecnologia ou processo
│   ├── azure-functions-endpoint.md     ⬜
│   ├── azure-ai-search-integration.md  ⬜
│   ├── react-components.md             ⬜
│   ├── testing-patterns.md             ⬜  (QA)
│   ├── context-budget-rules.md         🆕  (ADR-0002 + ADR-0003, Tech Lead)
│   ├── acceptance-criteria-patterns.md 🆕  (Product Specialist — spec SDD)
│   └── assistant-guardrails.md         🆕  (Product Specialist — comportamentos proibidos)
│
└── artifact/                     ← receitas end-to-end, invocadas por nome de artefato
    ├── create-rag-endpoint.md         ⬜
    ├── create-integration-test.md     ⬜
    └── create-react-card.md           ⬜
```

---

## Tabela completa de skills

| Nome do arquivo | Nível | Frase-ativação | Quem CRIA (papel) | Quem CONSOME (papel + agente) | Frequência |
|---|---|---|---|---|---|
| `foundation/typescript-conventions.md` | Foundation | "implemente", "crie função", "adicione tipo", qualquer geração de código `.ts` | Tech Lead | Dev (Copilot, Claude Code); QA ao escrever testes | Alta — toda geração de código |
| `foundation/error-handling.md` | Foundation | "trate erro", "throw", "try-catch", "error boundary", "propague exceção" | Tech Lead | Dev (Copilot, Claude Code); QA (testes de caminho de erro) | Alta — todo handler e service |
| `foundation/project-structure.md` | Foundation | "onde criar arquivo", "qual diretório", "novo módulo", "adicione ao projeto" | Tech Lead | Dev + Delivery Manager (Copilot, Claude Code) | Média — ao criar novos artefatos |
| `foundation/logging-conventions.md` 🆕 | Foundation | "adicione log", "registre evento", "log de erro", "audit trail", "pino" | Tech Lead | Dev (Copilot, Claude Code) | Alta — todo handler, service e pipeline |
| `domain/azure-functions-endpoint.md` | Domain | "novo endpoint HTTP", "Azure Function trigger", "HTTP trigger POST", "rota `/api/`" | Dev | Dev (Copilot, Claude Code) | Alta — a cada novo endpoint |
| `domain/azure-ai-search-integration.md` | Domain | "buscar chunks", "Azure AI Search", "vector search", "top-5", "busca semântica" | Dev | Dev (Copilot, Claude Code) | Alta — pipeline RAG e query endpoint |
| `domain/react-components.md` | Domain | "componente React", "painel web", "dashboard", "card de resposta", "UI" | Dev | Dev (Copilot, Claude Code) | Média — ao desenvolver o painel web |
| `domain/testing-patterns.md` | Domain | "escreva teste", "vitest", "mock de serviço Azure", "spy", "coverage" | **QA** | Dev + QA (Copilot, Claude Code) | Alta — a cada nova feature |
| `domain/context-budget-rules.md` 🆕 | Domain | "context budget", "tokens do prompt", "ADR-0002", "truncar chunks", "limite de tokens" | Tech Lead | Dev (Copilot, Claude Code) | Média — ao implementar prompt builder |
| `domain/acceptance-criteria-patterns.md` 🆕 | Domain | "critérios de aceite", "escreva AC", "definition of done", "spec SDD", "quando deve retornar" | **Product Specialist** | Dev + QA + Delivery Manager (Copilot, Claude Code) | Média — ao abrir nova spec |
| `domain/assistant-guardrails.md` 🆕 | Domain | "o assistente não deve", "guardrail", "comportamento proibido", "recuse se", "fora do escopo" | **Product Specialist** | Dev (Copilot, Claude Code); QA ao validar comportamento do bot | Baixa — ao definir regras do produto |
| `artifact/create-rag-endpoint.md` | Artifact | "implemente o pipeline RAG completo", "endpoint de consulta", "crie o query handler do zero" | Dev | Dev (Copilot, Claude Code) | Baixa — criação do artefato uma vez |
| `artifact/create-integration-test.md` | Artifact | "crie integration test para o endpoint", "teste de integração completo", "teste o handler com mocks" | **QA** | Dev + QA (Copilot, Claude Code) | Média — a cada novo endpoint testado |
| `artifact/create-react-card.md` | Artifact | "Teams card", "Adaptive Card", "crie card de feedback", "crie card de resposta do bot" | Dev | Dev (Copilot, Claude Code) | Baixa — criação de cards pontuais |

---

## Diagrama de dependências entre skills

```
Foundation (base para todas)
│
├─ typescript-conventions ──────────────────────────────────────────────────┐
├─ error-handling ────────────────────────────────────────────────────────┐ │
├─ project-structure ──────────────────────────────────────────────┐     │ │
└─ logging-conventions ─────────────────────────────────────────┐  │     │ │
                                                                 │  │     │ │
Domain (depende de Foundation)                                   │  │     │ │
│                                                                │  │     │ │
├─ azure-functions-endpoint ◄──────────────────────────────────────────── ┘ │
│  └─ usa: typescript-conventions, error-handling, logging                   │
├─ azure-ai-search-integration ◄──────────────────────────────────────────── ┘
│  └─ usa: typescript-conventions, error-handling, logging
├─ testing-patterns (QA)
│  └─ usa: typescript-conventions, project-structure
├─ context-budget-rules
│  └─ usa: azure-ai-search-integration
├─ acceptance-criteria-patterns (Product Specialist)
│  └─ usa: project-structure
└─ assistant-guardrails (Product Specialist)
   └─ usa: acceptance-criteria-patterns

Artifact (depende de Domain + Foundation)
│
├─ create-rag-endpoint
│  └─ usa: azure-functions-endpoint, azure-ai-search-integration,
│          context-budget-rules, typescript-conventions
├─ create-integration-test (QA)
│  └─ usa: testing-patterns, azure-functions-endpoint
└─ create-react-card
   └─ usa: react-components, typescript-conventions
```

---

## Mapeamento por papel

| Papel | Skills que CRIA | Skills que CONSOME |
|---|---|---|
| Tech Lead | `typescript-conventions`, `error-handling`, `project-structure`, `logging-conventions`, `context-budget-rules` | Todas (revisão) |
| Dev | `azure-functions-endpoint`, `azure-ai-search-integration`, `react-components`, `create-rag-endpoint`, `create-react-card` | Todas as Foundation + Domain relevantes |
| QA | `testing-patterns`, `create-integration-test` | Foundation (todas), `azure-functions-endpoint`, `acceptance-criteria-patterns` |
| Product Specialist | `acceptance-criteria-patterns`, `assistant-guardrails` | `project-structure`, `acceptance-criteria-patterns` |
| Delivery Manager | — (consome apenas) | `project-structure`, `acceptance-criteria-patterns` |

---

## Notas de design

**Por que Foundation é separada de Domain?**
Foundation define regras que se aplicam a qualquer arquivo `.ts` do projeto, independente de camada. Domain define padrões de como usar uma tecnologia específica (Azure Functions, Azure AI Search, React). Um agente gerando uma função utilitária em `src/shared/` precisa de Foundation mas não de Domain.

**Por que Product Specialist cria skills e não apenas consome?**
A skill `acceptance-criteria-patterns` codifica o conhecimento do Product Specialist sobre o formato correto de ACs verificáveis (exatamente como o TASK-001 foi escrito em `specs/query-endpoint/tasks.md`). Sem essa skill, Copilot e Claude Code geram ACs vagos ("deve funcionar corretamente") em vez de verificáveis ("retorna HTTP 400 quando `question` está ausente"). A skill `assistant-guardrails` define o comportamento do bot — é domínio do produto, não da engenharia.

**Por que QA cria `testing-patterns` em Domain e não em Foundation?**
Os padrões de teste dependem do stack tecnológico (vitest, mocks do `@azure/functions`). Foundation é agnóstica de framework. Se o stack mudar, `testing-patterns` é atualizado sem tocar Foundation.
