#!/bin/sh
# The celery worker (tasks.py) is retired: since 987e594 the lead form goes
# straight to Bitrix24 inside the request, nothing writes the legacy `leads`
# table for the worker to sweep. Keeping it out also frees ~150 MB of the
# 512 MB free-tier RAM the RAG embedder needs.
exec uvicorn main:app --host 0.0.0.0 --port "${PORT:-8080}"
