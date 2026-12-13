# EverRecall — Persistent AI Memory Infrastructure

**EverRecall** is an intelligent, persistent, version-controlled memory management layer between users and Large Language Models (LLMs), built for the **L&T Technology Services TECHgium** innovation competition.

It extracts durable facts from conversations, stores them persistently with immutable version history and source provenance, retrieves only relevant context for future conversations, and benchmarks input-token efficiency across multiple LLM providers.

---

## Key Capabilities

- **Persistent Cross-Conversation Memory**: Extracts structured facts from dialogue, stores canonical records in SQLite (`backend/everrecall.db`) with MySQL 8 compatibility, and indexes embeddings locally using Sentence Transformers (`all-MiniLM-L6-v2`) and ChromaDB.
- **Conflict Detection & Version History**: Detects evolving facts (e.g., switching languages or tools), preserves immutable version history (`memory_versions`), tracks originating messages (`memory_sources`), and supports non-destructive version restoration.
- **Token Consumption Comparison (Mode A vs. Mode B)**: Measures full-history prompts (Mode A) against selective memory-reconstructed prompts (Mode B) using the same provider, model, and question, reporting input/total token reduction and latency.
- **Multi-LLM Provider Abstraction**: Supports **Groq**, **Google Gemini**, and **OpenAI** behind a single `BaseLLMProvider` interface without modifying the memory store.

---

## Technology Stack

- **Frontend**: React 18, TypeScript, Vite, Tailwind CSS, React Router, Axios, Lucide React
- **Backend**: Python 3.11+, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic
- **Storage**: SQLite (`backend/everrecall.db`, zero-setup default; MySQL 8 via `DATABASE_URL`), ChromaDB, Sentence Transformers (`all-MiniLM-L6-v2`)
- **LLM SDKs**: Official `groq`, `google-genai`, and `openai` Python SDKs

---

## Project Structure

```text
EverRecall/
├── backend/                # FastAPI modular monolith, Alembic migrations, tests
├── frontend/               # React + TypeScript + Vite 4-page workspace
├── docker/                 # Dockerfiles & Nginx configuration
├── .github/workflows/      # CI pipeline (Ruff, Pytest, TypeScript, ESLint, Vite)
├── docker-compose.yml
├── start_poc.ps1           # One-command Windows local launcher
└── .env.example            # Environment variable template
```

---

## Quick Start (Local)

### 1. Configure Environment
```powershell
copy .env.example .env
```
Add at least one API key (`GROQ_API_KEY`, `GEMINI_API_KEY`, or `OPENAI_API_KEY`) to `.env`.

### 2. Install Dependencies
```powershell
# Backend
cd backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt

# Frontend
cd ..\frontend
npm install
cd ..
```

### 3. Launch
```powershell
.\start_poc.ps1
```
- **Frontend**: `http://127.0.0.1:5173/`
- **Backend API Docs**: `http://127.0.0.1:8001/docs`
