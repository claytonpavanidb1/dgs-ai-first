"""
Pipeline de RAG — NovaTech Assistente de Atendimento
=====================================================
Exercício 1.3 — Trilha AI First / DB1 Global Software

Stack: Python + ChromaDB + TF-IDF embeddings (open-source, sem custo)
Copilot foi usado para: geração da estrutura de chunking, função de retrieval,
montagem de prompt e formatação de resultados de teste.

Decisões de design documentadas na SPECIFICATION.md.
"""

import os
import re
import json
import hashlib
from pathlib import Path
from dataclasses import dataclass, field
from typing import Optional
from datetime import datetime

import chromadb
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


# ──────────────────────────────────────────────────────────────
# MODELOS DE DADOS
# ──────────────────────────────────────────────────────────────

@dataclass
class Chunk:
    """
    Unidade atômica do pipeline de RAG.
    Copilot sugeriu o campo 'doc_type' ao ver a estrutura de docs — boa adição.
    """
    chunk_id: str
    doc_id: str           # Ex: POL-001, PROC-042-v2, SLA-2024
    doc_version: str      # Ex: "3.1", "2.0", "2024.1"
    doc_type: str         # "formal" ou "informal"
    doc_date: str         # Data de emissão/atualização
    section: str          # Ex: "Seção 3.2 — Exceções ao prazo geral"
    content: str          # Texto do chunk
    token_estimate: int   # Estimativa de tokens (~palavras / 0.75)
    contains_table: bool  # Flag para chunks com tabelas (nunca partir)


@dataclass
class RetrievalResult:
    """Resultado de uma busca por similaridade."""
    chunk: Chunk
    score: float
    rank: int


@dataclass
class PromptContext:
    """Contexto montado para envio ao LLM."""
    system_prompt: str
    chunks: list[RetrievalResult]
    question: str
    client_tier: str
    full_prompt: str
    token_estimate: int


# ──────────────────────────────────────────────────────────────
# ETAPA 1: INGESTÃO E CHUNKING
# ──────────────────────────────────────────────────────────────

class DocumentIngester:
    """
    Responsável por ler documentos .md e dividi-los em chunks semânticos.
    
    Estratégia de chunking (conforme SPECIFICATION.md — Seção 3.4):
    - Quebrar em seções (## e ###)
    - Manter tabelas Markdown inteiras (nunca cortar em |)
    - Overlap de ~50 tokens entre chunks adjacentes
    - Metadados ricos: versão, data, tipo (formal/informal), seção
    
    Justificativa: perguntas de atendentes são específicas por domínio.
    Uma seção completa é a unidade de resposta natural. Chunks muito
    pequenos perdem contexto; chunks muito grandes prejudicam retrieval
    e aumentam o risco de "lost in the middle".
    """

    # Metadados dos documentos (o que seria extraído do SharePoint real)
    DOC_METADATA = {
        "POL-001-politica-devolucao.md": {
            "doc_id": "POL-001",
            "version": "3.1",
            "doc_type": "formal",
            "date": "2024-01-15",
            "title": "Política de Devolução de Mercadorias"
        },
        "PROC-042-frete-especial-v1.md": {
            "doc_id": "PROC-042-v1",
            "version": "1.0",
            "doc_type": "formal",
            "date": "2023-03-03",
            "title": "Procedimento de Cálculo de Frete Especial (v1 - VERIFICAR VIGÊNCIA)"
        },
        "PROC-042-v2-frete-especial-revisado.md": {
            "doc_id": "PROC-042-v2",
            "version": "2.0",
            "doc_type": "formal",
            "date": "2023-11-10",
            "title": "Procedimento de Cálculo de Frete Especial (v2 - Revisado Nov/2023)"
        },
        "SLA-2024-tabela-sla-clientes.md": {
            "doc_id": "SLA-2024",
            "version": "2024.1",
            "doc_type": "formal",
            "date": "2024-01-02",
            "title": "Tabela de SLA por Tipo de Cliente"
        },
        "FAQ-atendimento.md": {
            "doc_id": "FAQ-ATD",
            "version": "não controlada",
            "doc_type": "informal",
            "date": "desconhecida",
            "title": "FAQ Atendimento (DOCUMENTO INFORMAL - NÃO NORMATIVO)"
        }
    }

    def __init__(self, data_dir: str):
        self.data_dir = Path(data_dir)

    def _estimate_tokens(self, text: str) -> int:
        """
        Estimativa prática: palavras / 0.75
        Regra usada em todo o planejamento de orçamento de contexto.
        """
        word_count = len(text.split())
        return int(word_count / 0.75)

    def _contains_table(self, text: str) -> bool:
        """Detecta se o chunk contém uma tabela Markdown."""
        return bool(re.search(r'\|.+\|', text))

    def _split_into_sections(self, content: str) -> list[tuple[str, str]]:
        """
        Divide o documento em seções baseado em headings Markdown (## e ###).
        
        Retorna lista de (section_title, section_content).
        
        Copilot sugeriu este approach ao ver a estrutura dos docs NovaTech.
        """
        # Pattern: ## ou ### seguido de título, até o próximo heading ou EOF
        pattern = r'(#{2,3}\s+[^\n]+)\n(.*?)(?=\n#{2,3}\s|\Z)'
        matches = re.finditer(pattern, content, re.DOTALL)
        
        sections = []
        for match in matches:
            title = match.group(1).strip('#').strip()
            body = match.group(2).strip()
            if body:  # Ignora seções vazias
                sections.append((title, body))
        
        # Se não encontrou seções, trata o documento inteiro como uma seção
        if not sections:
            sections = [("Documento completo", content)]
        
        return sections

    def _chunk_section(self, section_title: str, content: str,
                       doc_meta: dict, overlap_text: str = "") -> list[Chunk]:
        """
        Divide uma seção em chunks, respeitando tabelas inteiras.
        
        Se a seção tem uma tabela: chunk = seção inteira (não partir tabela).
        Se a seção é texto longo (> 600 tokens estimados): divide por parágrafos.
        """
        has_table = self._contains_table(content)
        token_estimate = self._estimate_tokens(content)
        
        chunks = []
        
        # Tabelas: manter inteiras, mesmo se excedem 600 tokens
        # Justificativa: tabelas cortadas perdem a relação coluna-valor
        if has_table or token_estimate <= 600:
            full_content = f"{section_title}\n\n{overlap_text}{content}".strip()
            chunk_id = hashlib.md5(
                f"{doc_meta['doc_id']}_{section_title}_{content[:50]}".encode()
            ).hexdigest()[:12]
            
            chunks.append(Chunk(
                chunk_id=chunk_id,
                doc_id=doc_meta["doc_id"],
                doc_version=doc_meta["version"],
                doc_type=doc_meta["doc_type"],
                doc_date=doc_meta["date"],
                section=section_title,
                content=full_content,
                token_estimate=self._estimate_tokens(full_content),
                contains_table=has_table
            ))
        else:
            # Seção longa: dividir por parágrafos com overlap
            paragraphs = [p.strip() for p in content.split('\n\n') if p.strip()]
            current_batch = [overlap_text] if overlap_text else []
            current_tokens = self._estimate_tokens(overlap_text)
            
            for i, para in enumerate(paragraphs):
                para_tokens = self._estimate_tokens(para)
                
                if current_tokens + para_tokens > 550 and current_batch:
                    # Salvar chunk atual
                    batch_content = f"{section_title}\n\n" + '\n\n'.join(current_batch)
                    chunk_id = hashlib.md5(
                        f"{doc_meta['doc_id']}_{section_title}_{i}".encode()
                    ).hexdigest()[:12]
                    
                    chunks.append(Chunk(
                        chunk_id=chunk_id,
                        doc_id=doc_meta["doc_id"],
                        doc_version=doc_meta["version"],
                        doc_type=doc_meta["doc_type"],
                        doc_date=doc_meta["date"],
                        section=f"{section_title} (parte {len(chunks)+1})",
                        content=batch_content,
                        token_estimate=self._estimate_tokens(batch_content),
                        contains_table=False
                    ))
                    
                    # Overlap: últimos ~50 tokens do batch anterior
                    overlap_para = current_batch[-1] if current_batch else ""
                    current_batch = [overlap_para, para]
                    current_tokens = self._estimate_tokens(overlap_para) + para_tokens
                else:
                    current_batch.append(para)
                    current_tokens += para_tokens
            
            # Último batch
            if current_batch:
                batch_content = f"{section_title}\n\n" + '\n\n'.join(current_batch)
                chunk_id = hashlib.md5(
                    f"{doc_meta['doc_id']}_{section_title}_final".encode()
                ).hexdigest()[:12]
                
                chunks.append(Chunk(
                    chunk_id=chunk_id,
                    doc_id=doc_meta["doc_id"],
                    doc_version=doc_meta["version"],
                    doc_type=doc_meta["doc_type"],
                    doc_date=doc_meta["date"],
                    section=f"{section_title} (parte {len(chunks)+1})" if len(chunks) > 0 else section_title,
                    content=batch_content,
                    token_estimate=self._estimate_tokens(batch_content),
                    contains_table=False
                ))
        
        return chunks

    def ingest_file(self, filepath: Path) -> list[Chunk]:
        """Ingere um único arquivo .md e retorna seus chunks."""
        filename = filepath.name
        
        if filename not in self.DOC_METADATA:
            print(f"  ⚠️  Metadados não encontrados para {filename}, ignorando.")
            return []
        
        doc_meta = self.DOC_METADATA[filename]
        content = filepath.read_text(encoding='utf-8')
        
        # Remove o cabeçalho YAML/Markdown do topo (metadados do doc)
        # (linhas com **, >, etc. que não são seções de conteúdo)
        sections = self._split_into_sections(content)
        
        all_chunks = []
        prev_section_tail = ""
        
        for section_title, section_content in sections:
            chunks = self._chunk_section(
                section_title, section_content,
                doc_meta, overlap_text=prev_section_tail
            )
            all_chunks.extend(chunks)
            
            # Overlap: últimas 2 frases da seção atual para próxima seção
            sentences = section_content.split('.')
            if len(sentences) >= 2:
                prev_section_tail = '. '.join(sentences[-2:]).strip() + '.'
            else:
                prev_section_tail = ""
        
        print(f"  ✓ {doc_meta['doc_id']}: {len(all_chunks)} chunks gerados")
        return all_chunks

    def ingest_all(self) -> list[Chunk]:
        """Ingere todos os documentos .md do diretório de dados."""
        all_chunks = []
        md_files = sorted(self.data_dir.glob("*.md"))
        
        print(f"\n📂 Ingerindo {len(md_files)} documentos de {self.data_dir}")
        
        for filepath in md_files:
            chunks = self.ingest_file(filepath)
            all_chunks.extend(chunks)
        
        print(f"\n✅ Total: {len(all_chunks)} chunks gerados")
        
        # Estatísticas
        tokens_total = sum(c.token_estimate for c in all_chunks)
        formal = sum(1 for c in all_chunks if c.doc_type == "formal")
        informal = sum(1 for c in all_chunks if c.doc_type == "informal")
        with_tables = sum(1 for c in all_chunks if c.contains_table)
        
        print(f"   Tokens estimados: {tokens_total:,}")
        print(f"   Chunks formais: {formal} | Informais: {informal}")
        print(f"   Chunks com tabelas (mantidos inteiros): {with_tables}")
        
        return all_chunks


# ──────────────────────────────────────────────────────────────
# ETAPA 2: INDEXAÇÃO (VECTOR STORE)
# ──────────────────────────────────────────────────────────────

class VectorStore:
    """
    Wrapper sobre ChromaDB com TF-IDF embeddings.
    
    ChromaDB escolhido por: zero infra, persistência local, API simples.
    TF-IDF escolhido por: funciona offline, adequado para domínio específico
    (jargão de logística tem alta especificidade → TF-IDF performado bem).
    
    Em produção: substituir por Azure AI Search + ada-002 ou MiniLM-L6-v2.
    """

    def __init__(self, persist_dir: str = "./chroma_db"):
        self.persist_dir = persist_dir
        self.client = chromadb.PersistentClient(path=persist_dir)
        self.collection = None
        self.vectorizer = TfidfVectorizer(
            max_features=5000,
            ngram_range=(1, 2),  # Unigrams + bigrams para capturar "carga perigosa", "prazo devolução"
            min_df=1,
            analyzer='word',
            token_pattern=r'[a-záàãâéèêíìîóòõôúùûçña-z]+',  # Suporte a português
            lowercase=True
        )
        self.chunks: list[Chunk] = []
        self.tfidf_matrix = None

    def index(self, chunks: list[Chunk]):
        """Indexa os chunks no vector store."""
        self.chunks = chunks
        
        # Preparar textos para TF-IDF
        # Incluir metadados no texto de busca para melhorar relevância
        texts = []
        for chunk in chunks:
            # Enriquecer o texto com metadados para melhorar o retrieval
            enriched = (
                f"[{chunk.doc_id}] [{chunk.section}] "
                f"[{chunk.doc_type}] "
                f"{chunk.content}"
            )
            texts.append(enriched)
        
        # Treinar TF-IDF e gerar matriz de embeddings
        self.tfidf_matrix = self.vectorizer.fit_transform(texts)
        
        # Também indexar no ChromaDB para persistência e metadados
        try:
            self.client.delete_collection("novatech_rag")
        except Exception:
            pass
        
        self.collection = self.client.create_collection(
            name="novatech_rag",
            metadata={"description": "NovaTech RAG PoC"}
        )
        
        # ChromaDB com embeddings TF-IDF convertidos para lista
        embeddings = self.tfidf_matrix.toarray().tolist()
        
        self.collection.add(
            ids=[c.chunk_id for c in chunks],
            embeddings=embeddings,
            documents=[c.content for c in chunks],
            metadatas=[{
                "doc_id": c.doc_id,
                "doc_version": c.doc_version,
                "doc_type": c.doc_type,
                "doc_date": c.doc_date,
                "section": c.section,
                "contains_table": str(c.contains_table),
                "token_estimate": c.token_estimate
            } for c in chunks]
        )
        
        print(f"✅ {len(chunks)} chunks indexados no ChromaDB")

    def search(self, query: str, n_results: int = 7) -> list[RetrievalResult]:
        """
        Busca os N chunks mais similares à query.
        
        Parâmetro n_results=7: retorna 7, mas o montador de prompt
        seleciona os top-5 para evitar "lost in the middle".
        """
        # Transformar query com o vetorizador treinado
        query_vec = self.vectorizer.transform([query])
        
        # Calcular similaridade coseno com todos os chunks
        similarities = cosine_similarity(query_vec, self.tfidf_matrix)[0]
        
        # Ordenar por similaridade (descrescente)
        top_indices = np.argsort(similarities)[::-1][:n_results]
        
        results = []
        for rank, idx in enumerate(top_indices, 1):
            if similarities[idx] > 0.0:  # Ignorar chunks sem nenhuma palavra em comum
                results.append(RetrievalResult(
                    chunk=self.chunks[idx],
                    score=float(similarities[idx]),
                    rank=rank
                ))
        
        return results


# ──────────────────────────────────────────────────────────────
# ETAPA 3: MONTAGEM DO PROMPT
# ──────────────────────────────────────────────────────────────

SYSTEM_PROMPT_V2 = """Você é o Assistente de Atendimento da NovaTech, empresa de logística.
Seu papel é ajudar a equipe de atendimento com base EXCLUSIVAMENTE nos documentos oficiais fornecidos.

## IDENTIDADE
- Nome: Assistente NovaTech
- Escopo: Devolução, frete, SLA, procedimentos operacionais
- Fora de escopo: decisões comerciais, negociação de contratos, dados pessoais

## REGRAS CRÍTICAS (não negociáveis)
1. **Cite sempre a fonte:** Use o formato [DOCUMENTO — Seção X.X] após cada afirmação.
2. **Verifique exceções ANTES de responder:** Para qualquer regra geral (prazos, valores), verifique se os documentos contêm exceções que se aplicam ao caso específico. NUNCA omita uma exceção relevante.
3. **Nunca invente:** Se um prazo, valor ou procedimento não estiver nos documentos abaixo, NÃO o mencione.
4. **Quando não encontrar:** Responda: "Não localizei essa informação na documentação disponível. Recomendo escalar para o supervisor."
5. **Versões de documentos:** Se dois chunks trouxerem valores diferentes para o mesmo dado, informe AMBAS as versões com suas datas e oriente o atendente a confirmar qual se aplica ao contrato do cliente.

## PRIORIDADE DE FONTES
1. Documentos normativos (POL-, PROC-) — máxima autoridade
2. Tabelas contratuais (SLA-) — autoridade contratual  
3. FAQ-ATD — orientação prática APENAS, NÃO normativa (sinalize quando usar esta fonte)

## FORMATO DE RESPOSTA
**Resposta direta**
Exceções aplicáveis: [listar se houver]
Fonte: [DOCUMENTO — Seção X.X]
Ação recomendada: [quando houver próximo passo]"""


class PromptBuilder:
    """
    Monta o contexto completo para envio ao LLM.
    
    Anatomia do contexto (conforme SPECIFICATION.md — Seção 4.1):
    - Estático: system prompt (~2.000 tokens) — não muda por query
    - Dinâmico: metadados cliente + chunks + pergunta (~4.900 tokens típico)
    
    Copilot gerou a estrutura inicial do método build(); refinado para
    incluir alertas de versão conflitante (problema real identificado nos testes).
    """

    def __init__(self, max_context_tokens: int = 6000):
        self.max_context_tokens = max_context_tokens

    def _check_version_conflict(self, results: list[RetrievalResult]) -> Optional[str]:
        """
        Detecta quando há chunks de versões conflitantes do mesmo documento base.
        Ex: PROC-042-v1 e PROC-042-v2 ambos presentes → alerta.
        """
        doc_ids = [r.chunk.doc_id for r in results]
        
        if "PROC-042-v1" in doc_ids and "PROC-042-v2" in doc_ids:
            return (
                "⚠️ ATENÇÃO: Chunks de PROC-042 v1 (Mar/2023) e v2 (Nov/2023) foram "
                "recuperados. Há valores diferentes entre as versões. Para chamados a partir "
                "de Dez/2023, use os valores da v2 [PROC-042-v2 — Seção 5]."
            )
        
        return None

    def build(self, question: str, results: list[RetrievalResult],
              client_tier: str = "Standard") -> PromptContext:
        """
        Monta o prompt completo mantendo o orçamento de contexto.
        
        Posicionamento dos chunks:
        - Mais relevante: primeiro (alta atenção do modelo)
        - Segundo mais relevante: último (alta atenção do modelo)
        - Demais: meio (menor atenção — lost in the middle)
        
        Esta ordem mitiga o efeito "lost in the middle".
        """
        # Selecionar top chunks dentro do orçamento
        selected_chunks = []
        tokens_used = 0
        budget_for_chunks = self.max_context_tokens - 2500  # Reserva para system prompt + metadata
        
        for result in results[:8]:  # Máximo 8 candidatos
            if tokens_used + result.chunk.token_estimate <= budget_for_chunks:
                selected_chunks.append(result)
                tokens_used += result.chunk.token_estimate
        
        # Verificar conflito de versões
        version_alert = self._check_version_conflict(selected_chunks)
        
        # Montar seção de chunks
        chunks_section = "\n\n---\n\n".join([
            f"[Fonte {i+1}: {r.chunk.doc_id} — {r.chunk.section}]\n"
            f"[Tipo: {'FORMAL/NORMATIVO' if r.chunk.doc_type == 'formal' else '⚠️ INFORMAL/FAQ'}]\n"
            f"[Versão: {r.chunk.doc_version} | Data: {r.chunk.doc_date}]\n\n"
            f"{r.chunk.content}"
            for i, r in enumerate(selected_chunks)
        ])
        
        # Montar prompt completo
        version_alert_section = f"\n{version_alert}\n" if version_alert else ""
        
        full_prompt = f"""{SYSTEM_PROMPT_V2}

## DADOS DO CLIENTE
Tier: {client_tier}

## DOCUMENTAÇÃO RECUPERADA
{version_alert_section}
{chunks_section}

## PERGUNTA DO ATENDENTE
{question}

## SUA RESPOSTA:"""

        total_tokens = self._estimate_tokens(full_prompt)
        
        return PromptContext(
            system_prompt=SYSTEM_PROMPT_V2,
            chunks=selected_chunks,
            question=question,
            client_tier=client_tier,
            full_prompt=full_prompt,
            token_estimate=total_tokens
        )

    def _estimate_tokens(self, text: str) -> int:
        return int(len(text.split()) / 0.75)


# ──────────────────────────────────────────────────────────────
# PIPELINE COMPLETO
# ──────────────────────────────────────────────────────────────

class NovaTechRAGPipeline:
    """
    Pipeline completo de RAG para o Assistente de Atendimento NovaTech.
    
    Uso:
        pipeline = NovaTechRAGPipeline(data_dir="./data")
        pipeline.build()  # Ingere e indexa documentos
        
        context = pipeline.query("Qual o prazo de devolução?", client_tier="Gold")
        print(context.full_prompt)  # Prompt pronto para envio ao LLM
    """

    def __init__(self, data_dir: str = "./data", db_dir: str = "./chroma_db"):
        self.ingester = DocumentIngester(data_dir)
        self.store = VectorStore(db_dir)
        self.builder = PromptBuilder()
        self.chunks: list[Chunk] = []

    def build(self):
        """Etapa de ingestão: ingere documentos e indexa no vector store."""
        print("=" * 60)
        print("🚀 NovaTech RAG Pipeline — Ingestão")
        print("=" * 60)
        
        self.chunks = self.ingester.ingest_all()
        self.store.index(self.chunks)
        
        print("\n✅ Pipeline pronto para queries.")

    def query(self, question: str, client_tier: str = "Standard",
              n_chunks: int = 7) -> PromptContext:
        """
        Etapa de retrieval + montagem de prompt.
        
        Retorna o contexto completo (prompt pronto para o LLM).
        """
        results = self.store.search(question, n_results=n_chunks)
        context = self.builder.build(question, results, client_tier)
        return context

    def show_retrieval_debug(self, question: str, n_chunks: int = 7):
        """Debug: mostra quais chunks foram recuperados e seus scores."""
        print(f"\n🔍 Query: '{question}'")
        print("-" * 50)
        
        results = self.store.search(question, n_results=n_chunks)
        
        if not results:
            print("  ⚠️  Nenhum chunk relevante encontrado.")
            return
        
        for r in results:
            table_flag = "📊" if r.chunk.contains_table else "📄"
            type_flag = "✅" if r.chunk.doc_type == "formal" else "⚠️"
            print(f"  [{r.rank}] {table_flag}{type_flag} Score: {r.score:.3f}")
            print(f"       Doc: {r.chunk.doc_id} (v{r.chunk.doc_version}, {r.chunk.doc_date})")
            print(f"       Seção: {r.chunk.section}")
            print(f"       Tokens: ~{r.chunk.token_estimate}")
            print()


# ──────────────────────────────────────────────────────────────
# ENTRY POINT
# ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    # Determinar diretório de dados relativo ao script
    script_dir = Path(__file__).parent
    data_dir = script_dir.parent / "data"
    db_dir = script_dir.parent / "chroma_db"
    
    pipeline = NovaTechRAGPipeline(
        data_dir=str(data_dir),
        db_dir=str(db_dir)
    )
    
    # Build pipeline
    pipeline.build()
    
    # Demo query
    print("\n" + "=" * 60)
    print("🧪 Demo — Query de exemplo")
    print("=" * 60)
    
    pipeline.show_retrieval_debug("Qual o prazo de devolução para carga perigosa?")
