# EX-2.1 — MCP Server Mapping

## Justificativa de escopo mínimo (least privilege)

| Server | Diretórios/recursos expostos | Permissão | Justificativa |
|---|---|---|---|
| `filesystem-code` | `./src`, `./specs`, `./skills`, `./docs/adr` | leitura + escrita | Agentes de implementação (Dev, QA) precisam criar e editar código, specs e ADRs. Escrita é necessária para o fluxo de desenvolvimento. |
| `filesystem-readonly` | `./docs/novatech`, `./data/retrieval-corpus` | somente leitura | Documentos de negócio e chunks do RAG são fontes de verdade imutáveis em runtime. Nenhum agente deve alterá-los diretamente; mudanças passam por processo editorial externo. |
| `git` | `.` (repositório local) | operações git (log, diff, status, branch) | Agentes de review precisam de histórico e diffs. O server não expõe escrita arbitrária no filesystem, apenas operações git controladas. |
| `memory` | grafo local persistente (`~/.local/share/mcp-memory`) | leitura + escrita no grafo | Decisões, entidades e relações precisam persistir entre sessões. O grafo fica isolado do código-fonte. |

---

## Tabela: necessidade → server → tools/resources → consumidor

| Necessidade do projeto | MCP Server | Tools / Resources utilizados | Quem consome |
|---|---|---|---|
| Ler e editar código-fonte TypeScript | `filesystem-code` | `read_file`, `write_file`, `list_directory`, `create_directory` | Agente Dev (implementação de handlers, services, pipeline) |
| Ler e editar specs e planos | `filesystem-code` | `read_file`, `write_file` | Agente Dev, Agente QA (atualizar tasks.md, plan.md) |
| Ler e criar skills e ADRs | `filesystem-code` | `read_file`, `write_file`, `create_directory` | Agente Arquiteto (registrar decisões em docs/adr) |
| Consultar documentação de negócio NovaTech | `filesystem-readonly` | `read_file`, `list_directory` | Agente RAG/Query (buscar políticas, SLAs, procedimentos para montar contexto) |
| Consultar chunks do corpus de recuperação | `filesystem-readonly` | `read_file` | Agente RAG/Query (recuperar chunks para resposta ao usuário final) |
| Inspecionar histórico de commits e diffs | `git` | `git_log`, `git_diff`, `git_status`, `git_show` | Agente Review (auditoria de mudanças), Agente Dev (contexto de alterações recentes) |
| Persistir decisões arquiteturais entre sessões | `memory` | `create_entities`, `create_relations`, `search_nodes`, `read_graph` | Agente Arquiteto (registrar ADRs no grafo), todos os agentes (consultar decisões vigentes) |
| Rastrear entidades do domínio (clientes, SKUs, regras) | `memory` | `create_entities`, `add_observations`, `search_nodes` | Agente RAG/Query (enriquecer respostas com contexto persistido) |

---

## Análise de riscos de segurança

### Risco 1 — Path traversal via `filesystem-code`

**Descrição:** O `@modelcontextprotocol/server-filesystem` recebe caminhos como argumentos de ferramentas. Um prompt injetado via conteúdo de arquivo (ex.: um chunk malicioso em `data/retrieval-corpus`) poderia induzir o agente a chamar `read_file` ou `write_file` com um caminho fora da sandbox declarada (ex.: `../../../secrets/env`).

**Impacto:** Exfiltração de segredos do sistema (`.env`, chaves SSH, tokens) ou sobrescrita de arquivos críticos fora do projeto.

**Mitigações concretas:**
- O server `filesystem-code` só é exposto com os 4 diretórios declarados; qualquer caminho fora deles é rejeitado pelo próprio server.
- O corpus de recuperação (`docs/novatech`, `data/retrieval-corpus`) é servido via `filesystem-readonly`, que não possui `write_file` — elimina o vetor de sobrescrita via injeção de prompt nessas fontes.
- Nunca conceder acesso ao diretório raiz do projeto (`"."`) ao `filesystem-code`; sempre listar caminhos explícitos.
- Revisar todo conteúdo externo (chunks, documentos carregados) antes de inserir no corpus.

---

### Risco 2 — Execução arbitrária via dependências `npx`/`uvx` sem versão fixada

**Descrição:** Os comandos `npx -y @modelcontextprotocol/server-filesystem` e `uvx mcp-server-git` resolvem e executam a versão mais recente publicada no registro (npm/PyPI) sem verificação de integridade. Um pacote comprometido (supply-chain attack) ou uma versão com breaking change seria executado automaticamente.

**Impacto:** Execução de código malicioso com os privilégios do processo do agente, podendo ler/escrever arquivos ou abrir conexões de rede.

**Mitigações concretas:**
- Fixar versões explícitas nos args: `"@modelcontextprotocol/server-filesystem@0.6.2"` e `"mcp-server-git==0.6.2"` (verificar a versão estável atual antes de fixar).
- Em pipelines CI, rodar `npm audit` e `pip-audit` contra os packages dos MCP servers antes de atualizar versões.
- Considerar instalar os pacotes localmente (`npm install --save-dev`) e referenciar o binário em `node_modules/.bin/` em vez de usar `npx -y`, eliminando a resolução remota em runtime.
- Monitorar advisories do repositório `modelcontextprotocol/servers` no GitHub.
