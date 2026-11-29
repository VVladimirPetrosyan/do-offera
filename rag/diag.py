"""Diagnostic: what exactly is available on this GigaChat key.

Prints balance, model list, a minimal chat call, and tries every
embeddings model name. Never prints the key itself.
"""
import sys
import time
import pathlib

import requests

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from giga import _access_token, CA_BUNDLE, CHAT_URL, EMBED_URL  # noqa: E402

TOKEN = _access_token()
HEADERS = {"Authorization": "Bearer " + TOKEN}


def show(label, resp, limit=500):
    print(f"=== {label}: HTTP {resp.status_code} ===")
    body = resp.text if resp.status_code == 200 else resp.text[:limit]
    print(body[:limit] if len(body) > limit else body)
    print()


show("balance", requests.get("https://api.giga.chat/v1/balance",
                             headers=HEADERS, verify=CA_BUNDLE, timeout=30))
show("models", requests.get("https://api.giga.chat/v1/models",
                            headers=HEADERS, verify=CA_BUNDLE, timeout=30))

time.sleep(1.2)
show("chat GigaChat-2-Pro", requests.post(
    CHAT_URL, headers=HEADERS, verify=CA_BUNDLE, timeout=60,
    json={"model": "GigaChat-2-Pro",
          "messages": [{"role": "system", "content": "Отвечай одним предложением."},
                       {"role": "user", "content": "Скажи ровно: связь есть"}],
          "temperature": 0.1}))

for model in ("Embeddings", "Embeddings-2", "EmbeddingsGigaR"):
    time.sleep(1.2)
    show(f"embeddings {model}", requests.post(
        EMBED_URL, headers=HEADERS, verify=CA_BUNDLE, timeout=60,
        json={"model": model, "input": ["тест"]}), limit=300)
