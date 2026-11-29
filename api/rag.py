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
<title>до оффера. — RAG-узел базы знаний</title>
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect width='64' height='64' rx='14' fill='%23D9A441'/%3E%3Ctext x='32' y='46' font-family='Georgia,serif' font-style='italic' font-weight='700' font-size='38' text-anchor='middle' fill='%230F241D'%3Eд.%3C/text%3E%3C/svg%3E">
<link rel="stylesheet" href="https://do-offera.ru/fonts/fonts.css">
<style>
:root{
  --wood:#FAF8F2;--walnut:#17342B;--walnut-deep:#0F241D;--cream:#EAF2EC;
  --paper:#FFFFFF;--paper-soft:#F3F1EA;--ink:#1F2A24;--ink-soft:#5C6B60;
  --line:#E2E0D5;--marker:#D9A441;--pen:#1F5C46;--gold:#E3C27E;--radius:10px;
  --shadow-card:0 1px 2px rgba(15,36,29,.16),0 6px 18px rgba(15,36,29,.14);
  --grain-dark:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='640' height='640'%3E%3Cfilter id='g'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.012 0.14' numOctaves='4' seed='4'/%3E%3CfeColorMatrix values='0 0 0 0 0.80 0 0 0 0 0.88 0 0 0 0 0.80 0 0 0 0.10 0'/%3E%3C/filter%3E%3Crect width='640' height='640' filter='url(%23g)'/%3E%3C/svg%3E");
}
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:"Golos Text",system-ui,-apple-system,"Segoe UI",sans-serif;color:var(--ink);font-size:15px;line-height:1.5;font-variant-numeric:tabular-nums;background-color:var(--wood);background-image:radial-gradient(130% 60% at 50% -8%,rgba(23,52,43,.06),transparent 62%);background-attachment:fixed}
button{font-family:inherit;cursor:pointer}
:focus-visible{outline:3px solid var(--pen);outline-offset:2px;border-radius:4px}
.topbar :focus-visible{outline-color:var(--marker)}
::selection{background:var(--marker);color:var(--walnut-deep)}

.topbar{position:sticky;top:0;z-index:50;background-color:rgba(23,52,43,.74);background-image:radial-gradient(90% 130% at 50% 0%,rgba(217,164,65,.12),transparent 72%),var(--grain-dark);border-bottom:2px solid;border-image:linear-gradient(90deg,#7d5f2e,#ecd28e 18%,#a8854a 42%,#f4e3ac 62%,#8d6f3c 85%,#7d5f2e) 1;backdrop-filter:blur(14px) saturate(1.2);-webkit-backdrop-filter:blur(14px) saturate(1.2);box-shadow:0 2px 14px rgba(8,22,18,.35),inset 0 1px 0 rgba(233,222,190,.14)}
.topbar-in{max-width:1440px;margin:0 auto;padding:10px 24px;display:flex;align-items:center;gap:14px;flex-wrap:wrap}
.wordmark{font-family:"Piazzolla",Georgia,serif;font-style:italic;font-weight:700;font-size:26px;color:var(--cream);letter-spacing:-.01em;white-space:nowrap;text-decoration:none}
.wordmark em,.sf-mark em,.wm-dot{font-style:italic;color:var(--gold)}
.savestate{font-size:13px;color:rgba(234,242,236,.78);display:flex;align-items:center;gap:6px;white-space:nowrap;margin-left:auto}
.savestate .dot{width:8px;height:8px;border-radius:50%;background:#6BA36B;flex:none}

.hero{background-color:var(--walnut);background-image:radial-gradient(90% 130% at 50% 0%,rgba(217,164,65,.14),transparent 72%),var(--grain-dark);color:var(--cream);border-bottom:1px solid rgba(217,164,65,.35)}
.hero-in{max-width:1440px;margin:0 auto;padding:56px 24px 52px}
.hero h1{font-family:"Piazzolla",Georgia,serif;font-style:italic;font-weight:700;font-size:clamp(30px,4.2vw,46px);line-height:1.12;letter-spacing:-.015em;color:var(--cream);max-width:760px;text-wrap:balance}
.hero h1 em{color:var(--gold)}
.hero-eyebrow{display:flex;align-items:center;gap:12px;font-size:13px;font-weight:600;letter-spacing:.14em;text-transform:uppercase;color:var(--gold);margin-bottom:16px}
.hero-eyebrow::before{content:"";width:28px;height:1px;background:var(--gold);flex:none}
.hero p{margin-top:16px;font-size:14px;line-height:1.55;color:rgba(234,242,236,.82);max-width:560px}

.wrap{max-width:1440px;margin:0 auto;padding:36px 24px 48px}
.card{background:var(--paper);border:1px solid var(--line);border-radius:var(--radius);box-shadow:var(--shadow-card);padding:20px;max-width:720px}
.card+.card{margin-top:16px}
.card h2{font-size:15px;font-weight:700;color:var(--ink)}
textarea{width:100%;box-sizing:border-box;min-height:74px;font:inherit;font-size:14px;padding:11px;border:1px solid var(--line);border-radius:var(--radius);resize:vertical;background:var(--paper-soft);color:var(--ink)}
textarea:focus{background:var(--paper);outline:3px solid var(--pen);outline-offset:2px}
.btn-row{margin-top:12px;display:flex;gap:10px;flex-wrap:wrap;align-items:center}
.btn{border:1px solid var(--line);background:var(--paper);color:var(--ink);border-radius:var(--radius);padding:11px 16px;font-size:14px;font-weight:500;display:inline-flex;align-items:center;gap:8px;box-shadow:inset 0 1px 0 rgba(255,255,255,.75);transition:border-color .15s,background .15s,transform .15s,box-shadow .15s}
.btn:hover{border-color:var(--ink-soft);transform:translateY(-1px);box-shadow:inset 0 1px 0 rgba(255,255,255,.75),0 3px 10px rgba(15,36,29,.16)}
.btn:active{transform:translateY(1px);box-shadow:none}
.btn[disabled]{opacity:.6;cursor:default;transform:none}
.btn-primary{background:var(--marker);border-color:var(--marker);color:var(--walnut-deep);font-weight:700;box-shadow:inset 0 1px 0 rgba(255,255,255,.55),0 3px 12px rgba(150,112,45,.30)}
.btn-primary:hover{background:#E4B45C;border-color:#E4B45C}
.chips{margin-top:14px;display:flex;gap:8px;flex-wrap:wrap}
.chip{border:1px solid var(--line);background:var(--paper-soft);color:var(--ink);border-radius:999px;padding:7px 12px;font-size:12.5px}
.chip:hover{border-color:var(--ink-soft);background:var(--paper)}
#box[hidden]{display:none}
#out{white-space:pre-wrap;font-size:14px;line-height:1.55}
.src{color:var(--ink-soft);font-size:13px;margin-top:12px;border-top:1px solid var(--line);padding-top:10px}

.sf{background-color:var(--walnut);background-image:radial-gradient(90% 100% at 50% 0%,rgba(217,164,65,.07),transparent 70%),var(--grain-dark);color:var(--cream);margin-top:56px}
.sf-in{max-width:1440px;margin:0 auto;padding:28px 24px 30px;display:flex;flex-wrap:wrap;gap:18px 48px;align-items:flex-start;justify-content:space-between}
.sf-mark{font-family:"Piazzolla",Georgia,serif;font-style:italic;font-weight:700;font-size:21px;color:var(--cream);text-decoration:none;letter-spacing:-.01em}
.sf-brand{max-width:440px}
.sf-brand p{font-size:14px;line-height:1.5;color:rgba(234,242,236,.72);margin-top:6px}
.sf-brand a{color:var(--cream);font-weight:600;text-decoration:none}
.sf a:hover{text-decoration:underline}
.sf-note{flex-basis:100%;font-size:13px;line-height:1.5;color:rgba(234,242,236,.6);border-top:1px solid rgba(234,242,236,.16);padding-top:14px}
@keyframes settle{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:none}}
body.boot .hero-in{animation:settle .5s cubic-bezier(.22,.61,.36,1) both}
@media (prefers-reduced-motion:reduce){*,*::before,*::after{animation:none!important;transition:none!important}}
@media (max-width:1023px){.hero-in{padding:32px 20px 28px}.hero h1{font-size:clamp(26px,7vw,32px)}.wrap{padding:28px 20px 40px}}
@media (max-width:420px){.hero-in{padding:24px 16px 22px}}
</style>
</head>
<body class="boot">
<header class="topbar">
  <div class="topbar-in">
    <a class="wordmark" href="https://do-offera.ru/">до <em>оффера</em><span class="wm-dot">.</span></a>
    <div class="savestate"><span class="dot"></span>RAG-узел в проде</div>
  </div>
</header>
<section class="hero">
  <div class="hero-in">
    <p class="hero-eyebrow">RAG-узел базы знаний</p>
    <h1>Ассистент, который отвечает <em>строго по документам</em>.</h1>
    <p>Находит нужные куски базы поиском по смыслу и отвечает с перечнем
    источников. В базу входят только публичные документы проекта
    «до оффера.», вопрос анонимен.</p>
  </div>
</section>
<main class="wrap">
  <div class="card">
    <h2>Вопрос базе</h2>
    <textarea id="q" placeholder="Например: что входит в полный разбор?"></textarea>
    <div class="btn-row">
      <button class="btn btn-primary" id="ask" onclick="ask()">Спросить</button>
    </div>
    <div class="chips">
      <button class="chip" onclick="ask('Что входит в полный разбор резюме и сколько он стоит?')">полный разбор</button>
      <button class="chip" onclick="ask('Проверку резюме на сайте делает нейросеть или правила?')">проверка — нейросеть?</button>
      <button class="chip" onclick="ask('Что входит в гайд и по какой цене он продаётся?')">гайд</button>
    </div>
  </div>
  <div class="card" id="box" hidden>
    <h2>Ответ</h2>
    <div id="out"></div>
    <div class="src" id="src"></div>
  </div>
</main>
<footer class="sf">
  <div class="sf-in">
    <div class="sf-brand">
      <a class="sf-mark" href="https://do-offera.ru/">до <em>оффера</em><span class="wm-dot">.</span></a>
      <p>Конструктор резюме и разборы «глазами рекрутёра» —
      <a href="https://do-offera.ru/">do-offera.ru</a>.</p>
    </div>
    <div class="sf-note">Техническая площадка — Render free: после простоя сервис
    просыпается около минуты. Поиск по смыслу — локальная модель e5 (ONNX),
    генерация — GigaChat API.</div>
  </div>
</footer>
<script>
const out=document.getElementById('out'),src=document.getElementById('src'),box=document.getElementById('box');
const askBtn=document.getElementById('ask');
async function ask(preset){
  const q=(preset||document.getElementById('q').value).trim();
  if(!q)return;
  askBtn.disabled=true;askBtn.textContent='Ищу в базе…';
  out.textContent='';src.textContent='';box.hidden=false;
  try{
    const r=await fetch('/rag/ask?q='+encodeURIComponent(q));
    const d=await r.json();
    if(!r.ok){out.textContent='Ошибка: '+(d.detail||r.status);src.textContent='';return;}
    out.textContent=d.answer;
    src.textContent=(d.sources||[]).map(s=>s.source+' (совпадение '+s.score.toFixed(2)+')').join(' · ');
  }catch(e){out.textContent='Ошибка соединения: '+e;}
  finally{askBtn.disabled=false;askBtn.textContent='Спросить';}
}
document.getElementById('q').addEventListener('keydown',e=>{
  if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();ask();}
});
</script>
</body>
</html>
"""


_faq = json.loads((BASE / "rag-data" / "faq.json").read_text(encoding="utf-8"))
if _faq["model"] != EMBED_MODEL:
    raise RuntimeError("rag-data/faq.json was built with a different embedder")
_faq_matrix = np.array(_faq["vectors"], dtype=np.float32)
_faq_matrix /= np.linalg.norm(_faq_matrix, axis=1, keepdims=True)


@router.get("/rag/search")
def rag_search(request: Request, q: str):
    """Semantic FAQ search for the site block: retrieval only — GigaChat is
    never called here, so the monetized site stays inside the free tier's
    non-commercial terms (the e5 model is Apache-2.0, free for commerce)."""
    if not q.strip():
        raise HTTPException(status_code=400, detail="empty question")
    if rate_limited(request.client.host if request.client else "unknown", limit=30):
        raise HTTPException(status_code=429, detail="too many requests")
    qvec = embed_texts([q.strip()], is_query=True)[0].astype(np.float32)
    scores = _faq_matrix @ qvec
    order = np.argsort(scores)[::-1][:3]
    return {"matches": [
        {"index": int(i),
         "question": _faq["entries"][int(i)]["q"],
         "answer": _faq["entries"][int(i)]["a"],
         "score": round(float(scores[i]), 2)}
        for i in order
    ]}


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
