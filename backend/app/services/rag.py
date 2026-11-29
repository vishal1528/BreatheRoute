"""Local RAG service over curated air-quality knowledge with FAISS + multilingual normalization."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import numpy as np
from numpy.typing import NDArray

from app.core.config import KB_DIR
from app.core.logging import get_logger, log_event
from app.core.security import is_delhi_ncr_location
from app.llm.schemas import LLM_PROVIDER_ERRORS
from app.models.chat import CitationItem

logger = get_logger("services.rag")

try:
    import faiss as _faiss

    _HAS_FAISS = True
    _FAISS_MOD: Any = _faiss
except ImportError:  # pragma: no cover - optional fallback path
    _HAS_FAISS = False
    _FAISS_MOD = None

_TOKEN_RE = re.compile(
    r"[a-z0-9\u0900-\u097f\u0b80-\u0bff\u0c00-\u0c7f\u0d00-\u0d7f]{2,}",
    re.I,
)

# Maps common Hindi, Tamil, Telugu, Marathi, and Malayalam keywords to English KB anchors
# so the offline HashingEmbedder retrieves accurate curated English KB chunks.
_INDIC_QUERY_ANCHORS: dict[str, str] = {
    # Masks
    "मास्क": "mask N95 FFP2 respirator",
    "முகக்கவசம்": "mask N95 FFP2 respirator",
    "மாஸ்க்": "mask N95 FFP2 respirator",
    "మాస్క్": "mask N95 FFP2 respirator",
    "മാസ്ക്": "mask N95 FFP2 respirator",
    # Children / Outdoor play
    "बच्च": "children child outdoor play",
    "मुल": "children child outdoor play",
    "குழந்தை": "children child outdoor play",
    "விளையாட": "children outdoor play",
    "పిల్ల": "children child outdoor play",
    "ఆడుకోవ": "outdoor play",
    "കുട്ടി": "children child outdoor play",
    "കളിക്ക": "outdoor play",
    # Ventilation / Windows
    "खिड़क": "ventilation window 13:00 16:00",
    "खिडकी": "ventilation window 13:00 16:00",
    "ஜன்னல்": "ventilation window 13:00 16:00",
    "காற்றோட்டம்": "ventilation window",
    "కిటికీ": "ventilation window 13:00 16:00",
    "ജനൽ": "ventilation window 13:00 16:00",
    # Purifiers & CADR
    "प्यूरीफायर": "HEPA purifier CADR room area",
    "प्युरीफायर": "HEPA purifier CADR room area",
    "சுத்திகரி": "HEPA purifier CADR room area",
    "ప్యూరిఫైయర్": "HEPA purifier CADR room area",
    "പ്യൂരിഫയർ": "HEPA purifier CADR room area",
    # Indoor plants
    "पौध": "indoor plants minor aid <3%",
    "झाड": "indoor plants minor aid <3%",
    "செடி": "indoor plants minor aid <3%",
    "మొక్క": "indoor plants minor aid <3%",
    "ചെടി": "indoor plants minor aid <3%",
    # Cooking & Smoke
    "रसोई": "cooking induction biomass exhaust",
    "स्वयंपाक": "cooking induction biomass exhaust",
    "சமையல்": "cooking induction biomass exhaust",
    "వంట": "cooking induction biomass exhaust",
    "അടുക്കള": "cooking induction biomass exhaust",
    # Wet mopping & incense
    "पोछा": "wet mopping incense coil",
    "फरशी": "wet mopping incense coil",
    "துடை": "wet mopping incense coil",
    "తడి": "wet mopping incense coil",
    "തുടയ്": "wet mopping incense coil",
    # GRAP & Schools
    "स्कूल": "GRAP stages school closure",
    "शाळा": "GRAP stages school closure",
    "பள்ளி": "GRAP stages school closure",
    "పాఠశాల": "GRAP stages school closure",
    "സ്കൂൾ": "GRAP stages school closure",
}


def normalize_multilingual_query(text: str) -> str:
    """Expand Indic air-quality query keywords to English anchors for offline KB lookup."""
    lowered = text.lower()
    extras = [eng for term, eng in _INDIC_QUERY_ANCHORS.items() if term in lowered]
    return f"{text} {' '.join(extras)}" if extras else text


class Embedder(Protocol):
    """Swappable text embedding interface."""

    dimension: int

    def embed_texts(self, texts: list[str]) -> NDArray[np.float32]:
        """Return L2-normalized float32 embeddings of shape (n, dimension)."""

    def embed_query(self, text: str) -> NDArray[np.float32]:
        """Return L2-normalized float32 embedding of shape (dimension,)."""


class HashingEmbedder:
    """Deterministic zero-network dense embedder for Demo Mode, tests, and fallback."""

    def __init__(self, dimension: int = 256) -> None:
        """Initialize fixed projection dimension."""
        self.dimension = dimension

    def _encode_one(self, text: str) -> NDArray[np.float32]:
        vec = np.zeros(self.dimension, dtype=np.float32)
        tokens = _TOKEN_RE.findall(text.lower())
        if not tokens:
            return vec
        for tok in tokens:
            digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(digest[:4], "little") % self.dimension
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[idx] += sign
            if len(tok) >= 4:
                for i in range(len(tok) - 2):
                    tri = tok[i : i + 3]
                    tdig = hashlib.blake2b(tri.encode("utf-8"), digest_size=4).digest()
                    tidx = int.from_bytes(tdig, "little") % self.dimension
                    vec[tidx] += 0.35
        norm = float(np.linalg.norm(vec))
        if norm > 0.0:
            vec /= norm
        return vec

    def embed_texts(self, texts: list[str]) -> NDArray[np.float32]:
        """Embed a batch of documents deterministically."""
        if not texts:
            return np.zeros((0, self.dimension), dtype=np.float32)
        return np.vstack([self._encode_one(text) for text in texts]).astype(np.float32)

    def embed_query(self, text: str) -> NDArray[np.float32]:
        """Embed a single query string."""
        return self._encode_one(text)


class GeminiEmbedder:
    """Multilingual Gemini embedding model wrapper with offline fallback."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "gemini-embedding-001",
        dimension: int = 256,
    ) -> None:
        """Configure multilingual Gemini embedder client and fallback local embedder."""
        from google import genai
        from google.genai import types

        self.dimension = dimension
        self.model = model
        self._client = genai.Client(api_key=api_key)
        self._types = types
        self._fallback = HashingEmbedder(dimension=dimension)

    def _normalize(self, values: list[float]) -> NDArray[np.float32]:
        arr = np.asarray(values, dtype=np.float32)
        norm = float(np.linalg.norm(arr))
        if norm > 0.0:
            arr /= norm
        return arr

    def embed_texts(self, texts: list[str]) -> NDArray[np.float32]:
        """Embed KB texts via Gemini embeddings, falling back locally on error."""
        if not texts:
            return np.zeros((0, self.dimension), dtype=np.float32)
        try:
            vectors: list[NDArray[np.float32]] = []
            for text in texts:
                res = self._client.models.embed_content(
                    model=self.model,
                    contents=text,
                    config=self._types.EmbedContentConfig(output_dimensionality=self.dimension),
                )
                emb = res.embeddings[0].values if res.embeddings else None
                if not emb:
                    raise ValueError("Empty embedding values returned")
                vectors.append(self._normalize(list(emb)))
            return np.vstack(vectors).astype(np.float32)
        except LLM_PROVIDER_ERRORS as exc:
            log_event(logger, "gemini_embed_fallback", reason=type(exc).__name__)
            return self._fallback.embed_texts(texts)

    def embed_query(self, text: str) -> NDArray[np.float32]:
        """Embed a user query in any supported language via Gemini embeddings."""
        try:
            res = self._client.models.embed_content(
                model=self.model,
                contents=text,
                config=self._types.EmbedContentConfig(output_dimensionality=self.dimension),
            )
            emb = res.embeddings[0].values if res.embeddings else None
            if not emb:
                raise ValueError("Empty embedding values returned")
            return self._normalize(list(emb))
        except LLM_PROVIDER_ERRORS as exc:
            log_event(logger, "gemini_query_embed_fallback", reason=type(exc).__name__)
            return self._fallback.embed_query(normalize_multilingual_query(text))


@dataclass(frozen=True)
class KnowledgeChunk:
    """One indexed section from the curated markdown knowledge base."""

    source_id: str
    title: str
    text: str
    tokens: frozenset[str]


def _chunk_markdown_file(path: Path) -> list[KnowledgeChunk]:
    """Split a markdown guide by bullet/heading sections for targeted retrieval."""
    raw = path.read_text(encoding="utf-8")
    lines = [line.strip() for line in raw.splitlines() if line.strip()]
    doc_title = path.stem.replace("_", " ").title()
    if lines and lines[0].startswith("#"):
        doc_title = lines[0].lstrip("#").strip()

    chunks: list[KnowledgeChunk] = []
    source_line = ""
    for line in lines[1:]:
        if line.lower().startswith("source:") or line.lower().startswith("sources:"):
            source_line = line
            continue
        if line.startswith("##"):
            continue
        content = f"{doc_title}. {line.lstrip('- ').strip()}"
        if source_line:
            content = f"{content} [{source_line}]"
        tokens = frozenset(_TOKEN_RE.findall(content.lower()))
        chunk_id = f"{path.stem}#{len(chunks) + 1}"
        chunks.append(
            KnowledgeChunk(
                source_id=chunk_id,
                title=doc_title,
                text=content,
                tokens=tokens,
            )
        )
    return chunks


class KnowledgeBaseIndex:
    """In-memory vector index built once at startup over curated English KB files."""

    def __init__(self, embedder: Embedder | None = None, kb_dir: Path = KB_DIR) -> None:
        """Load curated KB documents, embed chunks, and construct FAISS/NumPy index."""
        self.embedder: Embedder = embedder or HashingEmbedder()
        self.kb_dir = kb_dir
        self.chunks: list[KnowledgeChunk] = []
        self._matrix: NDArray[np.float32] = np.zeros((0, self.embedder.dimension), dtype=np.float32)
        self._faiss_index: object | None = None
        self.backend_name = "numpy"
        self.build()

    def build(self) -> None:
        """Read markdown KB files and populate vector index."""
        chunks: list[KnowledgeChunk] = []
        for path in sorted(self.kb_dir.glob("*.md")):
            chunks.extend(_chunk_markdown_file(path))
        self.chunks = chunks
        if not chunks:
            return

        texts = [c.text for c in chunks]
        self._matrix = self.embedder.embed_texts(texts)

        if _HAS_FAISS and _FAISS_MOD is not None:
            index = _FAISS_MOD.IndexFlatIP(self._matrix.shape[1])
            index.add(self._matrix)
            self._faiss_index = index
            self.backend_name = "faiss"
        else:
            self._faiss_index = None
            self.backend_name = "numpy"

        log_event(
            logger,
            "kb_index_built",
            chunk_count=len(self.chunks),
            backend=self.backend_name,
        )

    def search(
        self,
        query: str,
        *,
        top_k: int = 3,
        location: str | None = None,
    ) -> list[CitationItem]:
        """Retrieve top_k curated KB citations scoped cleanly by location."""
        if not self.chunks or not query.strip():
            return []

        normalized = normalize_multilingual_query(query)
        q_vec = self.embedder.embed_query(normalized).reshape(1, -1)
        if self._faiss_index is not None and _HAS_FAISS:
            faiss_idx: Any = self._faiss_index
            scores_arr, idx_arr = faiss_idx.search(q_vec, len(self.chunks))
            dense_scores = np.zeros(len(self.chunks), dtype=np.float32)
            for pos, chunk_idx in enumerate(idx_arr[0]):
                if 0 <= int(chunk_idx) < len(self.chunks):
                    dense_scores[int(chunk_idx)] = float(scores_arr[0][pos])
        else:
            dense_scores = (self._matrix @ q_vec.T).reshape(-1)

        allow_delhi_grap = (
            location is None
            or not location.strip()
            or is_delhi_ncr_location(location)
            or any(term in normalized.lower() for term in ("grap", "delhi", "caqm"))
        )

        q_tokens = frozenset(_TOKEN_RE.findall(normalized.lower()))
        scored: list[tuple[float, KnowledgeChunk]] = []
        for idx, chunk in enumerate(self.chunks):
            if not allow_delhi_grap and chunk.source_id.startswith("grap_stages_delhi"):
                continue
            overlap = len(q_tokens & chunk.tokens)
            lexical_bonus = overlap / max(len(q_tokens), 1)
            hybrid_score = 0.6 * float(dense_scores[idx]) + 0.4 * lexical_bonus
            scored.append((hybrid_score, chunk))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        results: list[CitationItem] = []
        for _, chunk in scored[: max(1, top_k)]:
            results.append(
                CitationItem(
                    source_id=chunk.source_id,
                    title=chunk.title,
                    excerpt=chunk.text[:340],
                    source_type="curated_kb",
                )
            )
        return results

    def full_context_text(self) -> str:
        """Return concatenated curated KB text for Gemini long-context caching."""
        return "\n".join(f"[{chunk.source_id}] {chunk.text}" for chunk in self.chunks)
