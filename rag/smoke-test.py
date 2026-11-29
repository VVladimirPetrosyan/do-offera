"""Live connection check: local embeddings + GigaChat chat.

Prints the embedding dimension and the model reply. Never prints the key.
"""
import sys
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).parent))

from embeddings_local import embed_texts_local, EMBED_MODEL  # noqa: E402
from giga import chat, CHAT_MODEL  # noqa: E402

vec = embed_texts_local(["тест связи"])
print(f"local embeddings OK: {EMBED_MODEL}, dim={len(vec[0])}")

reply = chat(
    "Отвечай ровно то, что просят, одним предложением.",
    "Скажи ровно: «связь есть».",
)
print(f"chat OK: model={CHAT_MODEL}, reply: {reply}")
