"""RAG node: demo page + grounded Q&A endpoint over the prod knowledge base.

Retrieval: multilingual-e5-small (int8 ONNX, api/onnx_embed.py) over
rag-data/index.json — prod/shareable chunks only, nothing private ships
to the cloud. Generation: GigaChat-2-Pro; the key lives in platform
environment variables, never in git. Answers use only retrieved chunks
and list their sources; honest refusal when nothing relevant is found.
"""
import json
import os
import pathlib
import time
import uuid

import numpy as np
import requests
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

from onnx_embed import embed_texts, EMBED_MODEL

router = APIRouter()

BASE = pathlib.Path(__file__).resolve().parent
CA_BUNDLE = str(BASE / "ca.pem")
AUTH_URL = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
CHAT_URL = "https://api.giga.chat/v1/chat/completions"
CHAT_MODEL = "GigaChat-2-Pro"
MIN_SCORE = 0.4  # e5 cosine baseline is high; the floor only catches true misses

SYSTEM = (
    "Ты — ассистент по базе знаний проекта «до оффера.» (конструктор резюме "
    "и карьерные услуги). Отвечай ТОЛЬКО на основе кусочков документов из "
    "раздела КОНТЕКСТ. Если ответа в контексте нет, так и скажи: «В базе нет "
    "данных по этому вопросу». Не выдумывай факты, цифры и даты. Отвечай "
    "по-русски, кратко и по делу."
)

_index = json.loads((BASE / "rag-data" / "index.json").read_text(encoding="utf-8"))
if _index["model"] != EMBED_MODEL:
    raise RuntimeError("rag-data/index.json was built with a different embedder")
_matrix = np.array(_index["vectors"], dtype=np.float32)
_matrix /= np.linalg.norm(_matrix, axis=1, keepdims=True)
_chunks = _index["chunks"]

_token = {"value": None, "expires_at": 0.0}
_last_call = 0.0
_hits: dict[str, list[float]] = {}


def rate_limited(ip: str, limit: int = 20, window: float = 60.0) -> bool:
    now = time.time()
    hits = [t for t in _hits.get(ip, []) if now - t < window]
    hits.append(now)
    _hits[ip] = hits[-limit:]
    return len(hits) > limit


def _throttle():
    global _last_call
    wait = 1.1 - (time.monotonic() - _last_call)  # freemium: 1 request/second
    if wait > 0:
        time.sleep(wait)
    _last_call = time.monotonic()


def _access_token():
    """OAuth2 token exchange; returns None when the key env var is not set."""
    key = os.environ.get("GIGACHAT_AUTHORIZATION_KEY", "")
    if not key:
        return None
    if _token["value"] and time.time() < _token["expires_at"] - 60:
        return _token["value"]
    resp = requests.post(
        AUTH_URL,
        headers={"Authorization": "Basic " + key, "RqUID": str(uuid.uuid4())},
        data={"scope": os.environ.get("GIGACHAT_SCOPE", "GIGACHAT_API_PERS")},
        verify=CA_BUNDLE,
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    _token["value"] = data["access_token"]
    expires_ms = data.get("expires_at", 0)
    _token["expires_at"] = expires_ms / 1000 if expires_ms else time.time() + 1800
    return _token["value"]


def _chat(system_text: str, user_text: str) -> str:
    """One completion with a single system message (GigaChat requirement)."""
    _throttle()
    payload = {
        "model": CHAT_MODEL,
        "messages": [
            {"role": "system", "content": system_text},
            {"role": "user", "content": user_text},
        ],
        "temperature": 0.2,
    }
    headers = {"Authorization": "Bearer " + _access_token()}
    resp = requests.post(CHAT_URL, headers=headers, json=payload,
                         verify=CA_BUNDLE, timeout=120)
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


PAGE = """<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>до оффера. — RAG базы знаний</title>
<style>
  body{font-family:system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;background:#f6f2ea;color:#20242b;margin:0 auto;padding:24px;max-width:720px}
  h1{font-size:22px}
  .card{background:#fff;border:1px solid #e4dcc9;border-radius:12px;padding:18px;margin-top:14px}
  textarea{width:100%;box-sizing:border-box;min-height:70px;font:inherit;padding:10px;border:1px solid #c9bfa4;border-radius:8px}
  button{margin-top:10px;background:#20242b;color:#f6f2ea;border:0;border-radius:8px;padding:10px 18px;font:inherit;cursor:pointer}
  .chips button{background:#efe9d9;color:#20242b;margin:4px 4px 0 0;padding:6px 10px;border-radius:999px;font-size:13px}
  #out{white-space:pre-wrap}
  .src{color:#6b6455;font-size:13px;margin-top:10px}
  .note{color:#6b6455;font-size:13px}
</style>
</head>
<body>
<h1><em>до оффера.</em> — RAG базы знаний</h1>
<p class="note">Ассистент отвечает только по найденным документам проекта и
показывает источники; если данных нет — честно говорит об этом. Вопрос
анонимен: персональные данные не собираются, в базу входят только публичные
документы.</p>
<div class="card">
  <textarea id="q" placeholder="Например: что входит в полный разбор?"></textarea>
  <button onclick="ask()">Спросить</button>
  <div class="chips">
    <button onclick="ask('Что входит в полный разбор резюме и сколько он стоит?')">полный разбор</button>
    <button onclick="ask('Проверку резюме на сайте делает нейросеть или правила?')">проверка — нейросеть?</button>
    <button onclick="ask('Что входит в гайд и по какой цене он продаётся?')">гайд</button>
  </div>
</div>
<div class="card" id="box" hidden>
  <div id="out"></div>
  <div class="src" id="src"></div>
</div>
<script>
const out=document.getElementById('out'),src=document.getElementById('src'),box=document.getElementById('box');
async function ask(preset){
  const q=(preset||document.getElementById('q').value).trim();
  if(!q)return;
  out.textContent='Ищу в базе и формирую ответ…';src.textContent='';box.hidden=false;
  try{
    const r=await fetch('/rag/ask?q='+encodeURIComponent(q));
    const d=await r.json();
    if(!r.ok){out.textContent='Ошибка: '+(d.detail||r.status);src.textContent='';return;}
    out.textContent=d.answer;
    src.textContent=(d.sources||[]).map(s=>s.source+' (совпадение '+s.score.toFixed(2)+')').join(' · ');
  }catch(e){out.textContent='Ошибка соединения: '+e;}
}
</script>
</body>
</html>
"""


@router.get("/rag", response_class=HTMLResponse)
def rag_page():
    return PAGE


@router.get("/rag/ask")
def rag_ask(request: Request, q: str, k: int = 6):
    if not q.strip():
        raise HTTPException(status_code=400, detail="empty question")
    if rate_limited(request.client.host if request.client else "unknown"):
        raise HTTPException(status_code=429, detail="too many requests")
    if not os.environ.get("GIGACHAT_AUTHORIZATION_KEY"):
        raise HTTPException(status_code=503, detail="ключ генерации не настроен на сервере")
    qvec = embed_texts([q.strip()], is_query=True)[0].astype(np.float32)
    scores = _matrix @ qvec
    k = max(1, min(int(k), 10))
    top = np.argsort(scores)[::-1][:k]
    hits = [{"source": _chunks[i]["source"], "score": float(scores[i]), "text": _chunks[i]["text"]}
            for i in top]
    if hits[0]["score"] < MIN_SCORE:
        return {"answer": "В базе нет данных по этому вопросу.",
                "sources": [{"source": h["source"], "score": round(h["score"], 2)} for h in hits]}
    context = "\n\n---\n\n".join(
        f"[{i + 1}] Источник: {h['source']}\n{h['text']}" for i, h in enumerate(hits)
    )
    try:
        answer = _chat(SYSTEM, f"КОНТЕКСТ:\n{context}\n\nВОПРОС: {q.strip()}")
    except requests.RequestException as error:
        raise HTTPException(status_code=503, detail=f"генерация недоступна: {error}")
    return {"answer": answer,
            "sources": [{"source": h["source"], "score": round(h["score"], 2)} for h in hits]}
