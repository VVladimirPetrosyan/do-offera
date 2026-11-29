"""Filter the full local index down to prod-only chunks for the HF Space.

The Space serves only mode="prod" chunks (public site texts, product
cards, checklists, lead magnets). Run:  python export-prod.py
"""
import json
import pathlib

RAG = pathlib.Path(__file__).resolve().parent

idx = json.loads((RAG / "index.json").read_text(encoding="utf-8"))
pairs = [(c, v) for c, v in zip(idx["chunks"], idx["vectors"]) if c["mode"] == "prod"]
prod = {
    "model": idx["model"],
    "dim": idx["dim"],
    "chunks": [c for c, _ in pairs],
    "vectors": [v for _, v in pairs],
}
(RAG / "space" / "index-prod.json").write_text(json.dumps(prod, ensure_ascii=False), encoding="utf-8")
print(f"prod index exported: {len(prod['chunks'])} chunks, dim {prod['dim']}")
