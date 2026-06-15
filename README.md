# Open Maestro Notebook

A unified AI research and knowledge management platform, combining the power of [Open Notebook](https://github.com/lfnovo/open-notebook) and [Maestro](https://github.com/yourusername/maestro) into a single, self-hosted solution.

## What Is This?

**Open Maestro Notebook** merges two complementary AI-powered tools:

### Open Notebook
A privacy-focused alternative to Google's Notebook LM. Manage multi-modal content (PDFs, audio, video, web pages), generate intelligent notes, chat with AI models, search semantically, and produce professional podcasts --- all with full control over your data and choice of 18+ AI providers.

- **Tech Stack**: Next.js 16 (React 19) frontend, FastAPI backend, SurrealDB database
- **Key Features**: Multi-modal content ingestion, semantic search, AI chat, podcast generation, multi-language UI

### Maestro
A self-hosted AI research assistant with multi-agent orchestration. Conducts autonomous research through planning, execution, reflection, and writing phases, with real-time visibility into agent decision-making.

- **Tech Stack**: React/Vite frontend, FastAPI backend, PostgreSQL + pgvector database
- **Key Features**: Multi-agent research missions, document management with RAG, collaborative writing, web search integration

## Combined Capabilities

| Capability | Open Notebook | Maestro | Combined |
|---|---|---|---|
| Content Ingestion (PDF, audio, video, web) | Yes | Yes | Yes |
| Semantic Search | Yes (SurrealDB vectors) | Yes (pgvector) | Both engines |
| AI Chat | Yes | Yes | Yes |
| Multi-Provider AI (18+ providers) | Yes | Yes | Yes |
| Podcast Generation | Yes | --- | Yes |
| Multi-Agent Research Missions | --- | Yes | Yes |
| Collaborative Writing Assistant | --- | Yes | Yes |
| Real-time Agent Activity Monitoring | --- | Yes | Yes |
| Multi-language UI | Yes | --- | Yes |
| GPU Acceleration | --- | Yes | Yes |

## Quick Start

### Prerequisites
- Docker and Docker Compose
- At least one AI provider API key (OpenAI, Anthropic, Google, etc.)

### 1. Clone and Configure

```bash
git clone https://github.com/dms-killa/open-notebook.git open-maestro-notebook
cd open-maestro-notebook
cp .env.example .env
# Edit .env with your settings
```

### 2. Start All Services

```bash
# Start everything (Open Notebook + Maestro)
docker compose up -d

# Or start only one project:
docker compose --profile notebook up -d    # Open Notebook only
docker compose --profile maestro up -d     # Maestro only
```

### 3. Access the Applications

| Service | URL | Description |
|---|---|---|
| Open Notebook UI | http://localhost:8502 | Notebook, sources, chat, podcasts |
| Open Notebook API | http://localhost:5055 | REST API + Swagger docs |
| Maestro | http://localhost:8080 | Research missions, documents, writing |
| SurrealDB | http://localhost:8000 | Open Notebook database |
| PostgreSQL | http://localhost:5432 | Maestro database |

## Project Structure

```
open-maestro-notebook/
├── open-notebook/          # Open Notebook project
│   ├── api/                # FastAPI REST API
│   ├── open_notebook/      # Core Python package
│   ├── frontend/           # Next.js web UI
│   ├── docs/               # Documentation
│   ├── Dockerfile          # Container image
│   └── ...
├── maestro/                # Maestro project
│   ├── maestro_backend/    # FastAPI backend + AI researcher
│   ├── maestro_frontend/   # React/Vite web UI
│   ├── nginx/              # Reverse proxy
│   ├── init-db/            # Database initialization
│   ├── docs/               # Documentation
│   └── ...
├── docker-compose.yml      # Unified service orchestration
├── Makefile                # Common commands
├── .env.example            # Combined environment config
├── CLAUDE.md               # Architecture guide
└── README.md               # This file
```

## Configuration

Copy `.env.example` to `.env` and configure:

- **Shared**: AI provider API keys, timezone
- **Open Notebook**: SurrealDB credentials, encryption key
- **Maestro**: PostgreSQL credentials, JWT secret, GPU settings

See each project's documentation for detailed configuration:
- [Open Notebook Configuration](open-notebook/CONFIGURATION.md)
- [Maestro Documentation](maestro/docs/)

## Development

```bash
# Run Open Notebook in dev mode
cd open-notebook && make dev

# Run Maestro backend
cd maestro/maestro_backend && pip install -r requirements.txt && uvicorn main:app --reload

# Run Maestro frontend
cd maestro/maestro_frontend && npm install && npm run dev
```

## Architecture

Both projects share a similar three-tier architecture but use different technology choices:

```
                    Open Notebook                      Maestro
                    ─────────────                      ───────
Frontend:           Next.js 16 (React 19)              React 19 + Vite
API:                FastAPI                            FastAPI
Database:           SurrealDB (graph + vectors)        PostgreSQL + pgvector
AI Orchestration:   LangGraph + Esperanto              Custom multi-agent system
Search:             SurrealDB vector search            pgvector + BGE-M3 embeddings
```

## License

- **Open Notebook**: MIT License
- **Maestro**: AGPL v3 License

See individual project LICENSE files for details.
