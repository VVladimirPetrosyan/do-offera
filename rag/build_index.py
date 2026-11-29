"""Build the local RAG index over the do-offera knowledge base.

Every chunk carries mode="prod" (shareable: public site texts, product
cards, checklists, lead magnets) or "local" (internal: leads, outreach,
research, memory). The prod demo serves only mode="prod" chunks, the
full local index serves everything. Embeddings are local (GigaChat
embeddings are paywalled on Freemium), chat generation stays on GigaChat.

Index and embedding cache stay out of git: the local index contains
lead-related texts. Run:  python build_index.py
"""
import json
import hashlib
import html.parser
import re
import pathlib

from embeddings_local import embed_texts_local, EMBED_MODEL

ROOT = pathlib.Path(__file__).resolve().parent.parent  # project root D:\dooffera
RAG_DIR = pathlib.Path(__file__).resolve().parent

CHUNK_SIZE = 700
EMBED_BATCH = 64  # local CPU encoder: no rate limit, large batches are fine

# --- shareable corpus (goes to the public demo) -----------------------------
PROD_HTML = [
    "index.html", "privacy.html", "gayd/index.html", "oferta/index.html",
    "ob-avtore/index.html", "proverit-rezyume/index.html", "otzyvy/index.html",
]
PROD_MD = [
    "marketing/produkty/checklist-razbora.md",
    "marketing/produkty/cheklist-karta-rynka.md",
    "marketing/produkty/cheklist-podgotovka-k-sobesedovaniyu.md",
    "marketing/produkty/cheklist-soprovozhdenie-poiska.md",
    "marketing/produkty/lid-magnet-ne-znayu-kem-byt.md",
    "marketing/produkty/offer-razbor.md",
    "marketing/produkty/produkt-konsultaciya-pismenno.md",
    "marketing/produkty/produkt-podgotovka-k-sobesedovaniyu.md",
    "marketing/produkty/produkt-proverka-napravleniya.md",
    "marketing/produkty/produkt-smena-professii.md",
    "marketing/produkty/produkt-soprovozhdenie-poiska.md",
]

# --- internal corpus (local mode only) --------------------------------------
LOCAL_GLOBS = [
    "marketing/**/*.md",
    "marketing/lidy-klienty/**/*.txt",
    "memory/**/*.md",
    "learning/*.md",
    "journal/*.md",
    "journal/sent-*.jsonl",
    ".zcode/skills/rekruter/SKILL.md",
    ".zcode/skills/rekruter/references/hh-spravka.md",
    "DECISIONS.md",
    "AGENTS.md",
]


class TextExtractor(html.parser.HTMLParser):
    """Strip markup, keep visible text; drop script/style bodies."""

    SKIP = ("script", "style")
    BREAKS = ("h1", "h2", "h3", "h4", "li", "p", "tr", "br", "div", "section")

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip_depth += 1
        elif tag in self.BREAKS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip_depth:
            self.skip_depth -= 1

    def handle_data(self, data):
        if not self.skip_depth:
            self.parts.append(data)


def html_to_text(path):
    extractor = TextExtractor()
    extractor.feed(path.read_text(encoding="utf-8", errors="ignore"))
    lines = [line.strip() for line in "".join(extractor.parts).splitlines()]
    return "\n".join(line for line in lines if line)


def jsonl_to_chunks(path):
    """One registry entry = one chunk (sent messages journal)."""
    out = []
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        header = ", ".join(str(entry.get(k, "")) for k in ("date", "time", "channel", "to") if entry.get(k))
        text = f"Запись реестра отправленных сообщений ({header}):\n{entry.get('text', '')}"[:1500]
        if text.strip():
            out.append(text)
    return out


def make_chunks(text):
    """Merge paragraphs into ~CHUNK_SIZE pieces; hard-split long ones."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks, current = [], ""
    for para in paragraphs:
        if len(current) + len(para) + 1 <= CHUNK_SIZE:
            current = (current + "\n" + para).strip()
            continue
        if current:
            chunks.append(current)
        while len(para) > CHUNK_SIZE:
            chunks.append(para[:CHUNK_SIZE])
            para = para[CHUNK_SIZE:]
        current = para
    if current:
        chunks.append(current)
    return chunks


def collect():
    """Yield (source, mode, text) for every document in the base."""
    for rel in PROD_HTML:
        path = ROOT / rel
        if path.exists():
            yield rel, "prod", html_to_text(path)
    for rel in PROD_MD:
        path = ROOT / rel
        if path.exists():
            yield rel, "prod", path.read_text(encoding="utf-8", errors="ignore")

    prod_set = set(PROD_HTML) | set(PROD_MD)
    seen = set()
    for pattern in LOCAL_GLOBS:
        for path in ROOT.glob(pattern):
            rel = path.relative_to(ROOT).as_posix()
            if rel in prod_set or rel in seen or not path.is_file():
                continue
            seen.add(rel)
            if path.suffix == ".jsonl":
                for i, text in enumerate(jsonl_to_chunks(path)):
                    yield f"{rel}#{i}", "local", text
            else:
                yield rel, "local", path.read_text(encoding="utf-8", errors="ignore")


def main():
    docs = []
    for source, mode, text in collect():
        if not text.strip():
            continue
        for piece in make_chunks(text):
            docs.append({"text": piece, "source": source, "mode": mode})

    cache_path = RAG_DIR / "embed-cache.json"
    cache = {}
    if cache_path.exists():
        cache = json.loads(cache_path.read_text(encoding="utf-8"))

    vectors = [None] * len(docs)
    todo = []
    for i, doc in enumerate(docs):
        key = hashlib.sha1(f"{EMBED_MODEL}:{doc['text']}".encode("utf-8")).hexdigest()
        if key in cache:
            vectors[i] = cache[key]
        else:
            todo.append((i, key, doc["text"]))

    print(f"chunks: {len(docs)} (cached {len(docs) - len(todo)}, to embed {len(todo)})")
    for start in range(0, len(todo), EMBED_BATCH):
        batch = todo[start:start + EMBED_BATCH]
        batch_vecs = embed_texts_local([t for _, _, t in batch])
        for (i, key, _), vec in zip(batch, batch_vecs):
            cache[key] = [round(float(x), 6) for x in vec]
            vectors[i] = cache[key]
        print(f"  embedded {start + len(batch)}/{len(todo)}...")

    cache_path.write_text(json.dumps(cache), encoding="utf-8")
    index = {
        "model": EMBED_MODEL,
        "dim": len(vectors[0]),
        "chunks": docs,
        "vectors": vectors,
    }
    (RAG_DIR / "index.json").write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
    prod_count = sum(1 for d in docs if d["mode"] == "prod")
    print(f"index.json written: {len(docs)} chunks, {prod_count} prod / {len(docs) - prod_count} local")


if __name__ == "__main__":
    main()
