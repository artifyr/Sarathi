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
