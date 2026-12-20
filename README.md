# Arkairos

**The origin's right moment.**

Arkairos is a secure, multi-workspace **swarm orchestration platform** where a Manager AI coordinates AI agents and humans through non-monetary bidding (Contract Net Protocol + reverse auction with utility scoring).

## Core concepts
- **Manager AI**: deterministic coordinator + LLM decomposition/summary
- **Bidding**: `w1·capability + w2·(1−load) + w3·reliability + w4·(1/ETA) + w5·confidence`
- **Agent-agnostic**: Gemini built-in, custom/local HTTP AI URLs, and human agents share the same bid schema
- **Visibility & security**: .env keys, Pydantic validation, audit log, no PII sent to LLMs
- **Real-time**: Streamlit fragment polling (2s), presence, atomic JSON writes

## Architecture
- `core/` — pure logic (no Streamlit): models, auth (bcrypt), store (JSON interface), llm adapter, agents, coordinator, executor, chat
- `ui/` — Streamlit UI only: `app.py`, `dashboard.py`, `brand.py`
- `data/` — gitignored local JSON (users, workspaces, activity, presence)

## Quick start (local)
1. `python -m venv .venv` → activate
2. `python -m pip install -r requirements.txt`
3. `.env` → `GEMINI_API_KEY=...`
4. `python -m streamlit run ui/app.py`

## Demo flow
1. Login (or register `priya` / `secret123`)
2. Sidebar → **🌱 Seed Demo Workspace** (Marketing Launch, 4 agents)
3. Tasks tab → enter goal `Launch our new product` → **Decompose goal**
4. **⚡ Run bidding on ALL** → **🏆 Award ALL**
5. Execute tasks: Gemini gives real output; Human goes in_progress → Mark done
6. Live Board auto-refreshes every 2s; Manager Chat answers `summary`, `show output of <task>`, `why did <task> win`, and general questions (with file attachments + edit prompt)

## Deployment
- Deploy on **Streamlit Cloud** (main file: `ui/app.py`)
- Add `GEMINI_API_KEY` in Streamlit Cloud Secrets
- For production hardening (Phase 2): FastAPI backend, JWT, Postgres, secret manager, PII redaction, HMAC audit, sandboxing

## Roadmap
1. MVP (Streamlit + Gemini + core orchestration) — this repo
2. Hardening (FastAPI, Postgres, security)
3. Real-time WebSockets
4. Multi-LLM (Gemini/OpenAI/Claude/Ollama + fallback chain)
5. Mobile PWA → React Native
6. Product (billing, analytics, admin, docs)