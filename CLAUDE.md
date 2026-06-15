# Open Maestro Notebook

Monorepo merging two AI-powered research platforms into a unified project.

## Project Structure

```
open-maestro-notebook/
├── open-notebook/          # Open Notebook (MIT) - AI notebook & podcast tool
│   ├── api/                # FastAPI backend (port 5055)
│   ├── open_notebook/      # Core Python package
│   ├── frontend/           # Next.js 16 frontend (port 8502/3000)
│   └── CLAUDE.md           # Detailed architecture guide
├── maestro/                # Maestro (AGPL v3) - AI research assistant
│   ├── maestro_backend/    # FastAPI backend (port 8000)
│   ├── maestro_frontend/   # React/Vite frontend (port 3000)
│   └── nginx/              # Reverse proxy (port 8080)
├── docker-compose.yml      # Unified orchestration with profiles
├── .env.example            # Combined environment config
└── Makefile                # Common commands
```

## Architecture

Both projects use FastAPI backends with different databases and frontends:

| Component | Open Notebook | Maestro |
|---|---|---|
| Frontend | Next.js 16 (React 19) | React 19 + Vite |
| Backend | FastAPI + Esperanto AI | FastAPI + custom agents |
| Database | SurrealDB (graph + vectors) | PostgreSQL + pgvector |
| AI Orchestration | LangGraph workflows | Multi-agent controller |

## Running

```bash
make up-all        # Start everything
make up-notebook   # Open Notebook only
make up-maestro    # Maestro only
make down          # Stop all
make logs          # Tail all logs
```

## Docker Compose Profiles

- `notebook` - SurrealDB + Open Notebook app
- `maestro` - PostgreSQL + Maestro backend/frontend/nginx/doc-processor

All services share the `omn-network` bridge network.

## Per-Project Documentation

- Open Notebook: see `open-notebook/CLAUDE.md` for full architecture
- Maestro: see `maestro/README.md` and `maestro/docs/` for documentation
