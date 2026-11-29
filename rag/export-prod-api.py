"""Build the prod RAG index for the api service with the ONNX embedder.

Same model as the deployed endpoint (api/onnx_embed.py), so document
and question vectors are consistent. Output: api/rag-data/index.json
(shareable prod chunks only). Run:  python export-prod-api.py
"""
import json
import pathlib
import sys

RAG = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(RAG.parent / "api"))

from build_index import collect, make_chunks  # noqa: E402
from onnx_embed import embed_texts, EMBED_MODEL, DIM  # noqa: E402

docs = []
for source, mode, text in collect():
    if mode != "prod" or not text.strip():
        continue
    for piece in make_chunks(text):
        docs.append({"text": piece, "source": source})

print(f"prod chunks: {len(docs)}, embedding with {EMBED_MODEL}...")
vectors = embed_texts([d["text"] for d in docs])
out = {
    "model": EMBED_MODEL,
    "dim": DIM,
    "chunks": docs,
    "vectors": [[round(float(x), 6) for x in v] for v in vectors],
}
target = RAG.parent / "api" / "rag-data" / "index.json"
target.parent.mkdir(exist_ok=True)
target.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
print(f"written {target.name}: {len(docs)} chunks, dim {DIM}")
