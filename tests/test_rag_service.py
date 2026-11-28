"""Unit tests for local FAISS/NumPy RAG index and citation ranking."""

from __future__ import annotations

from types import SimpleNamespace

from app.services.rag import GeminiEmbedder, KnowledgeBaseIndex


def test_rag_index_builds_and_ranks_relevant_citations() -> None:
    """RAG retrieves relevant CPCB/mask/purifier/indoor chunks with curated_kb provenance."""
    index = KnowledgeBaseIndex()
    assert len(index.chunks) >= 15
    assert index.backend_name in {"faiss", "numpy"}

    mask_hits = index.search("Which N95 FFP2 mask should I buy for children?", top_k=3)
    assert len(mask_hits) == 3
    assert all(hit.source_type == "curated_kb" for hit in mask_hits)
    assert any("mask" in hit.source_id or "FFP2" in hit.excerpt for hit in mask_hits)

    vent_hits = index.search("When should I open windows for ventilation and wet mopping?", top_k=2)
    assert any("indoor_and_cooking" in hit.source_id for hit in vent_hits)
    assert "CPCB" in index.full_context_text()

    mumbai_hits = index.search(
        "What outdoor restrictions apply today in very poor smog?",
        top_k=4,
        location="Mumbai",
    )
    assert all(not h.source_id.startswith("grap_stages_delhi") for h in mumbai_hits)
    hapur_hits = index.search(
        "Air quality restrictions for schools today",
        top_k=4,
        location="Anand Vihar Hapur",
    )
    assert all(not h.source_id.startswith("grap_stages_delhi") for h in hapur_hits)


def test_gemini_embedder_uses_client_and_falls_back_on_error(monkeypatch) -> None:
    """GeminiEmbedder normalizes vectors from Gemini and falls back locally on failure."""
    embedder = GeminiEmbedder(api_key="fake-key", dimension=4)

    def ok_embed(*args, **kwargs):
        return SimpleNamespace(embeddings=[SimpleNamespace(values=[3.0, 4.0, 0.0, 0.0])])

    monkeypatch.setattr(embedder._client.models, "embed_content", ok_embed)
    vecs = embedder.embed_texts(["clean air"])
    assert vecs.shape == (1, 4)
    assert abs(float(vecs[0][0]) - 0.6) < 1e-4
    qvec = embedder.embed_query("mask")
    assert qvec.shape == (4,)

    def fail_embed(*args, **kwargs):
        raise RuntimeError("API unavailable")

    monkeypatch.setattr(embedder._client.models, "embed_content", fail_embed)
    fb_vecs = embedder.embed_texts(["clean air"])
    assert fb_vecs.shape == (1, 4)
    assert embedder.embed_query("mask").shape == (4,)
