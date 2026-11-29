"""Local multilingual embeddings for the RAG node.

GigaChat embeddings are paywalled on Freemium (HTTP 402, live check
29.11.2026), so texts are embedded locally. Model: intfloat/
multilingual-e5-small — stronger RU retrieval than paraphrase-MiniLM,
which drowned product docs under thousands of near-identical outreach
chunks in the first live run. E5 requires prefixes: "query: " for the
question, "passage: " for indexed texts. HF cache lives on D:.
"""
import os
import pathlib

RAG_DIR = pathlib.Path(__file__).resolve().parent
os.environ.setdefault("HF_HOME", str(RAG_DIR / "model-cache"))
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

EMBED_MODEL = "intfloat/multilingual-e5-small"
_model = None


def _get_model():
    global _model
    if _model is None:
        from sentence_transformers import SentenceTransformer
        _model = SentenceTransformer(EMBED_MODEL)
    return _model


def embed_texts_local(texts, is_query=False):
    """Return one normalized embedding vector per text (e5-prefixed)."""
    prefix = "query: " if is_query else "passage: "
    model = _get_model()
    return model.encode(
        [prefix + t for t in texts],
        batch_size=32,
        normalize_embeddings=True,
        show_progress_bar=False,
        convert_to_numpy=True,
    )
