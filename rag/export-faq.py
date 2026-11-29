"""Build api/rag-data/faq.json from the FAQ cards on the proverit page.

The page is the single source of the FAQ texts: this script parses the
.faq section (h3/p pairs), embeds each entry with the same ONNX model
as the deployed endpoint, and writes vectors for /rag/search.
Text edits happen on the page, then this script runs again.
Run:  python export-faq.py
"""
import html as html_mod
import json
import pathlib
import re
import sys

RAG = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(RAG.parent / "api"))

from onnx_embed import embed_texts, EMBED_MODEL, DIM  # noqa: E402

PAGE = RAG.parent / "proverit-rezyume" / "index.html"
html = PAGE.read_text(encoding="utf-8").split('class="faq">', 1)[1]

cards = re.findall(r"<div>\s*<h3>(.*?)</h3>\s*<p>(.*?)</p>\s*</div>", html, re.DOTALL)


def clean(fragment):
    text = re.sub(r"<[^>]+>", "", fragment)
    return " ".join(html_mod.unescape(text).split())


entries = [{"q": clean(q), "a": clean(p)} for q, p in cards]
if len(entries) < 8:
    raise SystemExit(f"parsed only {len(entries)} FAQ cards — check the page markup")

vectors = embed_texts([f"passage: {e['q']}\n{e['a']}" for e in entries])
out = {
    "model": EMBED_MODEL,
    "dim": DIM,
    "entries": entries,
    "vectors": [[round(float(x), 6) for x in v] for v in vectors],
}
target = RAG.parent / "api" / "rag-data" / "faq.json"
target.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
print(f"faq.json written: {len(entries)} entries, dim {DIM}")
