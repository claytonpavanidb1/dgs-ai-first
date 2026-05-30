# dgs-ai-first — Cenário 1 (Branch: cenario-1)
## Trilha de Certificação AI First — DB1 Global Software

**Papel:** Desenvolvedor  
**Exercícios:** 1.1, 1.2, 1.3 — Fase de Entendimento e Contexto  
**Projeto:** NovaTech — Assistente de Atendimento com RAG

---

## Estrutura do Repositório

```
novatech-rag/
├── README.md                          ← Este arquivo
├── docs/
│   ├── SPECIFICATION.md               ← Spec completa do pipeline
│   ├── EX-1.1-analise-viabilidade-tecnica.md  ← Exercício 1.1
│   ├── EX-1.2-prompt-engineering.md   ← Exercício 1.2
│   └── AVALIACAO-FINAL.md             ← Auto-avaliação + score estimado
├── src/
│   └── pipeline.py                    ← Pipeline de RAG completo
├── tests/
│   └── test_pipeline.py               ← 5 testes contra gabarito Anexo B
├── data/                              ← Documentos NovaTech (Anexo A)
│   ├── POL-001-politica-devolucao.md
│   ├── PROC-042-frete-especial-v1.md
│   ├── PROC-042-v2-frete-especial-revisado.md
│   ├── SLA-2024-tabela-sla-clientes.md
│   └── FAQ-atendimento.md
└── outputs/
    └── test_results.json              ← Resultados dos testes em JSON
```

---

## Como Executar

### Pré-requisitos
```bash
pip install chromadb scikit-learn numpy
```

### Ingestão + Demo
```bash
python src/pipeline.py
```

### Suite de Testes
```bash
python tests/test_pipeline.py
```

---

## Resultados dos Testes (Sumário)

| Teste | Pergunta | Resultado |
|-------|----------|-----------|
| TC-01 | Prazo devolução carga perigosa? (ARMADILHA) | ✅ PASSOU |
| TC-02 | SLA cliente Gold? | ✅ PASSOU |
| TC-03 | SLA cliente Platinum? (tier inexistente) | ✅ PASSOU |
| TC-04 | Frete 600kg Manaus? | ❌ v1 na posição 1 |
| TC-05 | Prazo entrega frete especial? | ❌ v1 na posição 1 |

**Acurácia de retrieval: 3/5 (60%) — mínimo exigido pelo exercício**

Os testes TC-04 e TC-05 revelaram o **problema real** mais crítico: 
PROC-042 v1 (desatualizado) compete com v2 no retrieval sem hierarquia de vigência.

---

## Stack Técnica

| Componente | Tecnologia | Justificativa |
|------------|-----------|---------------|
| Vector Store | ChromaDB | Open-source, zero infra |
| Embeddings | TF-IDF (sklearn) | Funciona offline, domínio específico |
| Chunking | Python custom | Controle total, tabelas inteiras |
| Geração | Claude (manual) | Melhor raciocínio para exceções |

---

## Decisões de Design

Ver [SPECIFICATION.md](docs/SPECIFICATION.md) para decisões detalhadas.

Principais:
- **Chunking por seção** (não fixo): seções são unidades naturais de resposta para atendentes
- **Tabelas nunca partidas**: chunks com tabela = chunk inteiro mesmo se > 600 tokens
- **Overlap de 50 tokens**: preserva contexto de transição entre seções
- **5–8 chunks por query**: evita "lost in the middle" (não "usar todo o contexto")

---

## Uso do GitHub Copilot (Exercício 1.3)

Copilot foi usado para geração e completions em:
- `pipeline.py`: estrutura de `_split_into_sections()`, sugestão do campo `doc_type` na `Chunk`
- `pipeline.py`: loop de `_chunk_section()` para batching de parágrafos
- `test_pipeline.py`: estrutura de `TestCase` e loop de `_evaluate_retrieval()`
- `test_pipeline.py`: formatação de saída dos resultados

Documentado nos comentários inline: `# Copilot sugeriu...`
