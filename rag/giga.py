"""Minimal GigaChat chat client for the do-offera RAG node.

OAuth2 auth (tokens live ~30 minutes), Russian trusted CA bundle is
mandatory on BOTH hosts (ngw.devices.sberbank.ru and api.giga.chat).
Chat requests carry exactly one system message (GigaChat rejects
composed system messages with 400). Freemium rate limit is 1 request
per second, so every call goes through a throttle. Embeddings are NOT
here: they are paywalled on Freemium (402), see embeddings_local.py.
"""
import time
import uuid
import pathlib

import requests

RAG_DIR = pathlib.Path(__file__).resolve().parent
CA_BUNDLE = str(RAG_DIR / "ca.pem")

AUTH_URL = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
CHAT_URL = "https://api.giga.chat/v1/chat/completions"

CHAT_MODEL = "GigaChat-2-Pro"

MIN_CALL_INTERVAL = 1.1  # freemium limit: 1 request/second (429 otherwise)
_last_call = 0.0


def _load_env():
    env = {}
    for line in (RAG_DIR / ".env").read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            env[key.strip()] = value.strip()
    return env


_token = {"value": None, "expires_at": 0.0}


def _throttle():
    global _last_call
    wait = MIN_CALL_INTERVAL - (time.monotonic() - _last_call)
    if wait > 0:
        time.sleep(wait)
    _last_call = time.monotonic()


def _access_token():
    if _token["value"] and time.time() < _token["expires_at"] - 60:
        return _token["value"]
    env = _load_env()
    resp = requests.post(
        AUTH_URL,
        headers={
            "Authorization": "Basic " + env["GIGACHAT_AUTHORIZATION_KEY"],
            "RqUID": str(uuid.uuid4()),
        },
        data={"scope": env.get("GIGACHAT_SCOPE", "GIGACHAT_API_PERS")},
        verify=CA_BUNDLE,
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    _token["value"] = data["access_token"]
    # expires_at is epoch milliseconds; fall back to the documented 30 minutes
    expires_ms = data.get("expires_at", 0)
    _token["expires_at"] = expires_ms / 1000 if expires_ms else time.time() + 1800
    return _token["value"]


def chat(system_text, user_text, temperature=0.2):
    """One completion with a single system message (GigaChat requirement)."""
    _throttle()
    payload = {
        "model": CHAT_MODEL,
        "messages": [
            {"role": "system", "content": system_text},
            {"role": "user", "content": user_text},
        ],
        "temperature": temperature,
    }
    headers = {"Authorization": "Bearer " + _access_token()}
    resp = requests.post(CHAT_URL, headers=headers, json=payload,
                         verify=CA_BUNDLE, timeout=120)
    if resp.status_code == 401:  # token rotated underneath us: refresh once
        _token["value"] = None
        _throttle()
        headers = {"Authorization": "Bearer " + _access_token()}
        resp = requests.post(CHAT_URL, headers=headers, json=payload,
                             verify=CA_BUNDLE, timeout=120)
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]
