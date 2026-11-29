"""Ask the do-offera knowledge base.

Usage:
  python ask.py "question"            # full local base (everything)
  python ask.py "question" --prod     # shareable documents only (prod demo)
  python ask.py "question" --k 6      # more retrieval hits
"""
import argparse
import json
import pathlib
import sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from giga import chat, RAG_DIR  # noqa: E402
from embeddings_local import embed_texts_local, EMBED_MODEL  # noqa: E402

SYSTEM = (
    "Ты — ассистент по базе знаний проекта «до оффера.» (конструктор резюме "
    "и карьерные услуги). Отвечай ТОЛЬКО на основе кусочков документов из "
    "раздела КОНТЕКСТ. Если ответа в контексте нет, так и скажи: «В базе нет "
    "данных по этому вопросу». Не выдумывай факты, цифры и даты. Отвечай "
    "по-русски, кратко и по делу."
)


def search(question, k, prod_only):
    index = json.loads((RAG_DIR / "index.json").read_text(encoding="utf-8"))
    if index["model"] != EMBED_MODEL:
        raise SystemExit(f"index model {index['model']} != {EMBED_MODEL}; rebuild the index")

    qvec = np.array(embed_texts_local([question], is_query=True)[0], dtype=np.float32)
    qvec /= np.linalg.norm(qvec)
    matrix = np.array(index["vectors"], dtype=np.float32)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    matrix /= norms

    mask = None
    if prod_only:
        modes = [c["mode"] == "prod" for c in index["chunks"]]
        mask = np.array(modes)
        if not mask.any():
            raise SystemExit("no prod documents in the index")

    scores = matrix @ qvec
    if mask is not None:
        scores = np.where(mask, scores, -1.0)
    top = np.argsort(scores)[::-1][:k]
    hits = [{"source": index["chunks"][i]["source"],
             "mode": index["chunks"][i]["mode"],
             "text": index["chunks"][i]["text"],
             "score": float(scores[i])} for i in top]
    return hits


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("question")
    parser.add_argument("--prod", action="store_true",
                        help="search only shareable (prod) documents")
    parser.add_argument("--k", type=int, default=6)
    args = parser.parse_args()

    hits = search(args.question, args.k, args.prod)
    if hits[0]["score"] < 0.35:  # nothing relevant: refuse honestly, no LLM
        print("В базе нет данных по этому вопросу.")
        print("\nИсточники (все мимо):")
        for h in hits:
            print(f"- {h['source']} [{h['mode']}] (совпадение {h['score']:.2f})")
        return
    context = "\n\n---\n\n".join(
        f"[{i + 1}] Источник: {h['source']}\n{h['text']}" for i, h in enumerate(hits)
    )
    answer = chat(SYSTEM, f"КОНТЕКСТ:\n{context}\n\nВОПРОС: {args.question}")

    print(answer)
    print("\nИсточники:")
    for h in hits:
        print(f"- {h['source']} [{h['mode']}] (совпадение {h['score']:.2f})")


if __name__ == "__main__":
    main()
