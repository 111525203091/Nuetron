"""
Ultron Memory Module — Phase 2
Provides:
  - ShortTermMemory: Bounded sliding window for the current conversation.
  - LongTermMemory: Local SQLite database storing preferences, habits, people,
    ongoing projects, and facts with 100% local deterministic semantic search.
  - MemoryStore: Unified interface with legacy memory.json migration, deduplication,
    and remember/forget controls.
"""

import json
import math
import re
import sqlite3
import hashlib
import datetime
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Optional

from core.config import DATA_DIR, MEMORY_FILE
from core.audit import get_audit_logger
from core.logger import log

MEMORY_DB_FILE = DATA_DIR / "memory.db"

# Semantic concept clusters so paraphrased queries match stored memories locally
_CONCEPT_CLUSTERS: dict[str, tuple[str, ...]] = {
    "concept_beverage": ("coffee", "latte", "espresso", "tea", "matcha", "drink", "beverage", "caffeine", "oat"),
    "concept_food": ("food", "eat", "meal", "lunch", "dinner", "breakfast", "snack", "snacks", "treat", "treats", "peanut", "butter", "allergy", "vegan", "vegetarian", "diet"),
    "concept_pet": ("pet", "dog", "cat", "puppy", "kitten", "rescue", "animal", "vet", "bark", "paw"),
    "concept_preference": ("prefer", "preference", "favorite", "favourite", "like", "love", "hate", "dislike", "enjoy"),
    "concept_habit": ("habit", "routine", "every", "daily", "morning", "evening", "night", "usually", "always", "schedule"),
    "concept_person": ("person", "people", "friend", "colleague", "teammate", "manager", "boss", "sister", "brother", "mom", "dad", "wife", "husband", "who", "lead"),
    "concept_project": ("project", "building", "working", "app", "repo", "launch", "deadline", "milestone", "startup", "code", "task", "ui", "frontend", "backend"),
    "concept_location": ("live", "city", "home", "address", "location", "timezone", "country", "moved"),
    "concept_work": ("job", "work", "company", "office", "career", "role", "interview", "meeting"),
    "concept_music": ("music", "song", "playlist", "artist", "band", "listen", "spotify"),
}

_STOP_WORDS = {
    "a", "an", "the", "is", "are", "was", "were", "am", "be", "been", "to", "of",
    "in", "on", "at", "for", "with", "that", "this", "it", "i", "my", "me", "you",
    "your", "do", "does", "did", "what", "when", "where", "how", "about", "and", "or",
}


def _stem_token(tok: str) -> str:
    """Lightweight suffix stripper for English matching."""
    if len(tok) > 5 and tok.endswith("ing"):
        return tok[:-3]
    if len(tok) > 4 and tok.endswith("ied"):
        return tok[:-3] + "y"
    if len(tok) > 4 and tok.endswith("ed"):
        return tok[:-2]
    if len(tok) > 4 and tok.endswith("es"):
        return tok[:-2]
    if len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
        return tok[:-1]
    return tok


def _extract_features(text: str) -> list[tuple[str, float]]:
    """Extract weighted lexical, stem, bigram, char-ngram, and concept features."""
    low = (text or "").lower()
    raw_tokens = re.findall(r"[a-z0-9]+", low)
    content_tokens = [t for t in raw_tokens if t not in _STOP_WORDS and len(t) > 1]
    if not content_tokens:
        content_tokens = raw_tokens

    features: list[tuple[str, float]] = []
    stems = [_stem_token(t) for t in content_tokens]

    for tok, st in zip(content_tokens, stems):
        features.append((f"w:{tok}", 2.4))
        if st != tok:
            features.append((f"s:{st}", 2.0))

    # Word bigrams
    for i in range(len(stems) - 1):
        features.append((f"b:{stems[i]}_{stems[i+1]}", 1.4))

    # Light character trigrams for typo/fuzzy resilience
    joined = " ".join(content_tokens)
    for i in range(max(0, len(joined) - 2)):
        tri = joined[i:i + 3]
        if " " not in tri:
            features.append((f"c:{tri}", 0.25))

    # Concept cluster projection (boosts semantic similarity across synonyms)
    token_set = set(raw_tokens) | set(stems)
    for concept, triggers in _CONCEPT_CLUSTERS.items():
        if token_set & set(triggers):
            features.append((concept, 3.0))

    return features


def compute_embedding(text: str) -> dict[str, float]:
    """Compute a collision-free normalized sparse semantic vector locally (zero network calls)."""
    vec: dict[str, float] = {}
    for feat, weight in _extract_features(text):
        vec[feat] = vec.get(feat, 0.0) + weight

    norm = math.sqrt(sum(v * v for v in vec.values()))
    if norm > 0:
        vec = {k: round(v / norm, 6) for k, v in vec.items()}
    return vec


def cosine_similarity(v1: Any, v2: Any) -> float:
    """Fast collision-free cosine similarity between sparse dicts (or legacy float lists)."""
    if not v1 or not v2:
        return 0.0
    if isinstance(v1, dict) and isinstance(v2, dict):
        if len(v1) > len(v2):
            v1, v2 = v2, v1
        return sum(w * v2[k] for k, w in v1.items() if k in v2)
    if isinstance(v1, list) and isinstance(v2, list) and len(v1) == len(v2):
        return sum(a * b for a, b in zip(v1, v2))
    return 0.0


def classify_category(text: str) -> str:
    """Heuristically classify memory into preference, habit, person, project, or fact."""
    low = (text or "").lower()
    tokens = set(re.findall(r"[a-z]+", low))
    if tokens & {"prefer", "favorite", "favourite", "like", "love", "dislike", "hate", "tea", "coffee", "theme", "color", "music"}:
        return "preference"
    if tokens & {"habit", "routine", "daily", "every", "morning", "evening", "usually", "always", "gym", "meditate", "sleep", "wake"}:
        return "habit"
    if tokens & {"manager", "boss", "friend", "colleague", "teammate", "sister", "brother", "mother", "father", "mom", "dad", "wife", "husband", "mentor"}:
        return "person"
    if re.search(r"\b[A-Z][a-z]{2,}\s+(?:is|works|leads|manages)\b", text or "") and not low.startswith(("i am", "i'm", "ultron", "jarvis")):
        return "person"
    if tokens & {"project", "building", "working", "repo", "deadline", "sprint", "milestone", "app", "website", "ultron", "jarvis"}:
        return "project"
    return "fact"


class ShortTermMemory:
    """Current-session conversation buffer with bounded turn retention."""

    def __init__(self, max_turns: int = 30):
        self.max_turns = max_turns
        self._turns: list[dict[str, Any]] = []
        self._lock = threading.Lock()

    def add(self, role: str, content: str, timestamp: Optional[str] = None) -> None:
        entry = {
            "role": role,
            "content": content,
            "timestamp": timestamp or datetime.datetime.now().isoformat(),
        }
        with self._lock:
            self._turns.append(entry)
            if len(self._turns) > self.max_turns:
                self._turns = self._turns[-self.max_turns:]

    def recent(self, limit: int = 6) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._turns[-limit:])

    def all(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._turns)

    def clear(self) -> None:
        with self._lock:
            self._turns = []


class LongTermMemory:
    """Local SQLite-backed long-term memory with semantic search."""

    VALID_CATEGORIES = ("preference", "habit", "person", "project", "fact")

    def __init__(self, db_path: Path = MEMORY_DB_FILE):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.audit = get_audit_logger()
        self._init_db()

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS memories (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        category TEXT NOT NULL DEFAULT 'fact',
                        content TEXT NOT NULL,
                        tags TEXT NOT NULL DEFAULT '[]',
                        embedding TEXT NOT NULL,
                        importance REAL NOT NULL DEFAULT 1.0,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        access_count INTEGER NOT NULL DEFAULT 0
                    )
                    """
                )
                conn.execute("CREATE INDEX IF NOT EXISTS idx_memories_category ON memories(category)")
                conn.commit()

    def remember(
        self,
        content: str,
        category: Optional[str] = None,
        tags: Optional[list[str]] = None,
        importance: float = 1.0,
        log_audit: bool = True,
    ) -> dict[str, Any]:
        """Store or update a long-term memory item."""
        clean = (content or "").strip()
        if not clean:
            raise ValueError("Memory content cannot be empty.")

        cat = (category or "").strip().lower()
        if cat not in self.VALID_CATEGORIES:
            cat = classify_category(clean)

        emb = compute_embedding(clean)
        now = datetime.datetime.now().isoformat()
        tags_json = json.dumps(tags or [])

        with self._lock:
            with self._connect() as conn:
                rows = conn.execute("SELECT id, content, embedding FROM memories").fetchall()
                # Deduplicate exact or near-identical (>= 0.90) memories
                for row in rows:
                    if row["content"].strip().lower() == clean.lower():
                        conn.execute(
                            "UPDATE memories SET category=?, tags=?, updated_at=?, importance=MAX(importance, ?) WHERE id=?",
                            (cat, tags_json, now, importance, row["id"]),
                        )
                        conn.commit()
                        if log_audit:
                            self.audit.record("memory_update", f"[{cat}] {clean}", stage="act", meta={"id": row["id"]})
                        return {"id": row["id"], "category": cat, "content": clean, "updated": True}

                    try:
                        existing_emb = json.loads(row["embedding"])
                        if cosine_similarity(emb, existing_emb) >= 0.92:
                            conn.execute(
                                "UPDATE memories SET content=?, category=?, embedding=?, tags=?, updated_at=? WHERE id=?",
                                (clean, cat, json.dumps(emb), tags_json, now, row["id"]),
                            )
                            conn.commit()
                            if log_audit:
                                self.audit.record("memory_update", f"[{cat}] {clean}", stage="act", meta={"id": row["id"]})
                            return {"id": row["id"], "category": cat, "content": clean, "updated": True}
                    except Exception:
                        continue

                cur = conn.execute(
                    """
                    INSERT INTO memories (category, content, tags, embedding, importance, created_at, updated_at, access_count)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 0)
                    """,
                    (cat, clean, tags_json, json.dumps(emb), importance, now, now),
                )
                conn.commit()
                mem_id = cur.lastrowid

        if log_audit:
            self.audit.record("memory_remember", f"[{cat}] {clean}", stage="act", meta={"id": mem_id})
        return {"id": mem_id, "category": cat, "content": clean, "updated": False}

    def search(
        self,
        query: str,
        limit: int = 5,
        category: Optional[str] = None,
        min_score: float = 0.14,
    ) -> list[dict[str, Any]]:
        """Semantic search across local memories using cosine similarity + lexical overlap."""
        clean_q = (query or "").strip()
        if not clean_q:
            return []

        q_emb = compute_embedding(clean_q)
        q_tokens = {_stem_token(t) for t in re.findall(r"[a-z0-9]+", clean_q.lower()) if t not in _STOP_WORDS and len(t) > 1}

        with self._lock:
            with self._connect() as conn:
                if category and category in self.VALID_CATEGORIES:
                    rows = conn.execute("SELECT * FROM memories WHERE category = ?", (category,)).fetchall()
                else:
                    rows = conn.execute("SELECT * FROM memories").fetchall()

                scored = []
                for row in rows:
                    try:
                        mem_emb = json.loads(row["embedding"])
                        if not isinstance(mem_emb, dict):
                            mem_emb = compute_embedding(row["content"])
                            conn.execute("UPDATE memories SET embedding = ? WHERE id = ?", (json.dumps(mem_emb), row["id"]))
                    except Exception:
                        mem_emb = compute_embedding(row["content"])

                    sim = cosine_similarity(q_emb, mem_emb)
                    # Light boost if substring or stemmed keyword overlaps directly
                    content_low = row["content"].lower()
                    if clean_q.lower() in content_low:
                        sim += 0.25
                    elif q_tokens:
                        mem_tokens = {_stem_token(t) for t in re.findall(r"[a-z0-9]+", content_low)}
                        overlap = len(q_tokens & mem_tokens) / max(1, len(q_tokens))
                        sim += 0.12 * overlap

                    final_score = sim * (0.9 + 0.1 * min(float(row["importance"]), 2.0))
                    if final_score >= min_score:
                        scored.append({
                            "id": row["id"],
                            "category": row["category"],
                            "content": row["content"],
                            "tags": json.loads(row["tags"] or "[]"),
                            "score": round(final_score, 4),
                            "created_at": row["created_at"],
                            "updated_at": row["updated_at"],
                        })

                scored.sort(key=lambda x: x["score"], reverse=True)
                top = scored[:limit]

                if top:
                    ids = [item["id"] for item in top]
                    placeholders = ",".join("?" for _ in ids)
                    conn.execute(f"UPDATE memories SET access_count = access_count + 1 WHERE id IN ({placeholders})", ids)
                    conn.commit()

        return top

    def forget(self, query_or_id: str, limit: int = 3) -> list[dict[str, Any]]:
        """
        Forget matching memory by numeric ID (#3 or 3) or semantic/substring match.
        Returns list of deleted memory records.
        """
        raw = (str(query_or_id) if query_or_id is not None else "").strip()
        if not raw:
            return []

        id_match = re.match(r"^#?(\d+)$", raw)
        deleted: list[dict[str, Any]] = []

        if id_match:
            target_id = int(id_match.group(1))
            with self._lock:
                with self._connect() as conn:
                    row = conn.execute("SELECT id, category, content FROM memories WHERE id = ?", (target_id,)).fetchone()
                    if row:
                        conn.execute("DELETE FROM memories WHERE id = ?", (target_id,))
                        conn.commit()
                        deleted.append({"id": row["id"], "category": row["category"], "content": row["content"]})
        else:
            matches = self.search(raw, limit=limit, min_score=0.22)
            if matches:
                # Only remove the best close match (plus any very high confidence ties)
                top_score = matches[0]["score"]
                to_delete = [m for m in matches if m["score"] >= max(0.32, top_score - 0.12)]
                if not to_delete:
                    to_delete = [matches[0]]
                with self._lock:
                    with self._connect() as conn:
                        for m in to_delete:
                            conn.execute("DELETE FROM memories WHERE id = ?", (m["id"],))
                            deleted.append({"id": m["id"], "category": m["category"], "content": m["content"]})
                        conn.commit()

        if deleted:
            self.audit.record(
                "memory_forget",
                f"Forgot {len(deleted)} memory item(s) for '{raw}'",
                stage="act",
                meta={"deleted_ids": [d["id"] for d in deleted]},
            )
        return deleted

    def forget_all(self) -> int:
        """Delete all long-term memories from SQLite."""
        with self._lock:
            with self._connect() as conn:
                cur = conn.execute("DELETE FROM memories")
                conn.commit()
                count = cur.rowcount or 0
        self.audit.record("memory_forget_all", f"Cleared {count} memories", stage="act")
        return count

    def list_memories(self, category: Optional[str] = None, limit: int = 50) -> list[dict[str, Any]]:
        """List stored memories ordered by most recently updated."""
        with self._lock:
            with self._connect() as conn:
                if category and category in self.VALID_CATEGORIES:
                    rows = conn.execute(
                        "SELECT id, category, content, tags, created_at, updated_at, access_count FROM memories WHERE category = ? ORDER BY updated_at DESC LIMIT ?",
                        (category, limit),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT id, category, content, tags, created_at, updated_at, access_count FROM memories ORDER BY updated_at DESC LIMIT ?",
                        (limit,),
                    ).fetchall()
        return [
            {
                "id": r["id"],
                "category": r["category"],
                "content": r["content"],
                "tags": json.loads(r["tags"] or "[]"),
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
                "access_count": r["access_count"],
            }
            for r in rows
        ]

    def stats(self) -> dict[str, Any]:
        """Return memory counts grouped by category."""
        with self._lock:
            with self._connect() as conn:
                rows = conn.execute("SELECT category, COUNT(*) as cnt FROM memories GROUP BY category").fetchall()
                by_cat = {r["category"]: r["cnt"] for r in rows}
                total = sum(by_cat.values())
        return {"total": total, "by_category": by_cat, "db_path": str(self.db_path)}


class MemoryStore:
    """Unified Phase 2 coordinator combining ShortTermMemory and SQLite LongTermMemory."""

    def __init__(self, db_path: Path = MEMORY_DB_FILE, legacy_json_path: Path = MEMORY_FILE):
        self.short_term = ShortTermMemory(max_turns=30)
        self.long_term = LongTermMemory(db_path=db_path)
        self.legacy_path = Path(legacy_json_path)
        self._legacy_meta = self._migrate_legacy_json()

    def _migrate_legacy_json(self) -> dict[str, Any]:
        """One-time idempotent migration from legacy data/memory.json into SQLite."""
        meta = {"facts": [], "preferences": {}, "interactions": 0}
        if not self.legacy_path.exists():
            return meta
        try:
            data = json.loads(self.legacy_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                meta.update(data)
                for item in data.get("facts", []):
                    fact_text = item.get("fact", "").strip() if isinstance(item, dict) else str(item).strip()
                    # Skip test-noise artifacts if obviously empty
                    if fact_text:
                        self.long_term.remember(fact_text, log_audit=False)
        except Exception as e:
            log.warning("Legacy memory.json migration skipped: %s", e)
        return meta

    def remember(self, content: str, category: Optional[str] = None, tags: Optional[list[str]] = None) -> dict[str, Any]:
        item = self.long_term.remember(content, category=category, tags=tags)
        self._legacy_meta.setdefault("facts", []).append({
            "fact": content,
            "timestamp": datetime.datetime.now().isoformat(),
        })
        return item

    def search(self, query: str, limit: int = 5, category: Optional[str] = None) -> list[dict[str, Any]]:
        return self.long_term.search(query, limit=limit, category=category)

    def forget(self, query_or_id: str) -> list[dict[str, Any]]:
        return self.long_term.forget(query_or_id)

    def bump_interactions(self) -> None:
        self._legacy_meta["interactions"] = self._legacy_meta.get("interactions", 0) + 1
        try:
            temp = self.legacy_path.with_suffix(".tmp")
            temp.write_text(json.dumps(self._legacy_meta, indent=2), encoding="utf-8")
            temp.replace(self.legacy_path)
        except Exception:
            try:
                self.legacy_path.write_text(json.dumps(self._legacy_meta, indent=2), encoding="utf-8")
            except Exception:
                pass
