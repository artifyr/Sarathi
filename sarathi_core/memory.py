import os
import sqlite3
import time
from typing import List, Dict, Any, Optional
from pathlib import Path

class MemorySearchManager:
    """SQLite FTS5 full-text search index for past chat logs, interactions, and documents."""
    
    def __init__(self, db_path: str):
        self.db_path = str(Path(db_path).resolve())
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._get_connection() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS conversation_records (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp REAL,
                    role TEXT,
                    content TEXT,
                    session_id TEXT
                )
            """)
            conn.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS fts_conversations USING fts5(
                    role,
                    content,
                    session_id UNINDEXED,
                    tokenize='porter unicode61'
                )
            """)
            conn.commit()

    def index_interaction(self, role: str, content: str, session_id: str = "default"):
        """Indexes a conversation turn into both storage and FTS5 index."""
        if not content or not content.strip():
            return
        t = time.time()
        with self._get_connection() as conn:
            cur = conn.execute(
                "INSERT INTO conversation_records (timestamp, role, content, session_id) VALUES (?, ?, ?, ?)",
                (t, role, content, session_id)
            )
            row_id = cur.lastrowid
            conn.execute(
                "INSERT INTO fts_conversations (rowid, role, content, session_id) VALUES (?, ?, ?, ?)",
                (row_id, role, content, session_id)
            )
            conn.commit()

    def search(self, query: str, limit: int = 5) -> List[Dict[str, Any]]:
        """Searches past conversation records using FTS5 snippet and bm25 ranking."""
        clean_query = query.replace('"', '').replace("'", "").strip()
        if not clean_query:
            return []

        # Convert words to prefix queries for flexible matching
        words = [w for w in clean_query.split() if w.isalnum()]
        if not words:
            return []
        fts_match_query = " ".join([f'"{w}"*' for w in words])

        results = []
        try:
            with self._get_connection() as conn:
                cursor = conn.execute("""
                    SELECT rowid, role, snippet(fts_conversations, 1, '**', '**', '...', 15) as matched_snippet,
                           content, session_id, bm25(fts_conversations) as rank
                    FROM fts_conversations
                    WHERE fts_conversations MATCH ?
                    ORDER BY rank
                    LIMIT ?
                """, (fts_match_query, limit))
                for row in cursor.fetchall():
                    results.append({
                        "id": row["rowid"],
                        "role": row["role"],
                        "snippet": row["matched_snippet"],
                        "content": row["content"],
                        "session_id": row["session_id"],
                        "score": row["rank"]
                    })
        except Exception:
            # Fallback to direct like search if syntax error occurs
            try:
                with self._get_connection() as conn:
                    cursor = conn.execute("""
                        SELECT id, role, content, session_id
                        FROM conversation_records
                        WHERE content LIKE ?
                        ORDER BY id DESC
                        LIMIT ?
                    """, (f"%{clean_query}%", limit))
                    for row in cursor.fetchall():
                        results.append({
                            "id": row["id"],
                            "role": row["role"],
                            "snippet": row["content"][:200],
                            "content": row["content"],
                            "session_id": row["session_id"],
                            "score": 0.0
                        })
            except Exception:
                pass
        return results

    def hybrid_search(self, query: str, vectorstore=None, limit: int = 5, rrf_k: int = 60) -> List[Dict[str, Any]]:
        """
        Executes Hybrid RAG combining:
        - Sparse: SQLite FTS5 BM25 keyword matches
        - Dense: ChromaDB vector similarity embeddings
        Fuses and re-ranks candidate results using Reciprocal Rank Fusion (RRF).
        """
        clean_query = query.strip()
        if not clean_query:
            return []

        # 1. Fetch Sparse (FTS5) Candidates
        sparse_hits = self.search(clean_query, limit=limit * 2)

        # 2. Fetch Dense (ChromaDB) Candidates
        dense_hits = []
        if vectorstore is not None:
            try:
                # similarity_search_with_relevance_scores or similarity_search
                if hasattr(vectorstore, "similarity_search"):
                    raw_docs = vectorstore.similarity_search(clean_query, k=limit * 2)
                    for d in raw_docs:
                        dense_hits.append({
                            "content": d.page_content,
                            "source": d.metadata.get("source", "vectorstore"),
                            "role": "rag_document",
                            "snippet": d.page_content[:250]
                        })
            except Exception:
                pass

        # 3. Reciprocal Rank Fusion (RRF) Scoring: score = sum(1 / (rrf_k + rank))
        fused_scores: Dict[str, float] = {}
        item_registry: Dict[str, Dict[str, Any]] = {}

        for rank, hit in enumerate(sparse_hits):
            # Key candidate by normalized content hash/prefix
            key = hit.get("content", "").strip()[:300]
            if not key:
                continue
            item_registry[key] = {
                "role": hit.get("role", "memory"),
                "snippet": hit.get("snippet", hit.get("content", "")[:250]),
                "content": hit.get("content", ""),
                "source": "fts5_sparse"
            }
            fused_scores[key] = fused_scores.get(key, 0.0) + (1.0 / (rrf_k + rank + 1))

        for rank, hit in enumerate(dense_hits):
            key = hit.get("content", "").strip()[:300]
            if not key:
                continue
            if key not in item_registry:
                item_registry[key] = {
                    "role": hit.get("role", "rag_document"),
                    "snippet": hit.get("snippet", hit.get("content", "")[:250]),
                    "content": hit.get("content", ""),
                    "source": hit.get("source", "chroma_dense")
                }
            fused_scores[key] = fused_scores.get(key, 0.0) + (1.0 / (rrf_k + rank + 1))

        # 4. Sort candidates by fused RRF score descending
        sorted_keys = sorted(fused_scores.keys(), key=lambda k: fused_scores[k], reverse=True)

        final_ranked = []
        for k in sorted_keys[:limit]:
            entry = item_registry[k]
            entry["rrf_score"] = round(fused_scores[k], 4)
            final_ranked.append(entry)

        return final_ranked

