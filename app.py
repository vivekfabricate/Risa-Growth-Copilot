#!/usr/bin/env python3
"""Run:  python3 app.py        (then open http://localhost:8000)
Env: PORT, HOST, GROWTH_DB (sqlite path), LLM_API_KEY / LLM_BASE_URL / LLM_MODEL (optional AI analyst)."""
from growth.server import serve

if __name__ == '__main__':
    serve()
