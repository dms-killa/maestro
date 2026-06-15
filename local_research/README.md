# Local Research

A **slow, thorough, verified** research engine built to run on your LAN against a
**single small (≤3B) instruction model on CPU** — served by Ollama, llama.cpp,
LM Studio, or vLLM over an OpenAI-compatible API.

It exposes the same engine two ways:

- a **FastAPI** HTTP service, and
- an **MCP** (Model Context Protocol) server.

It is a focused distillation of [MAESTRO](../README.md)'s research methodology
(plan → grounded notes → verify → reflect → synthesize → verify claims),
re-engineered for small models. The guiding principle is **not being in a
hurry**: we spend wall-clock time on verification so a small, fallible model
produces output you can trust.

## Why this exists

MAESTRO's agents are written for large, capable models — long prompts, big
contexts, multi-step reasoning in a single call. A 3B CPU model can't do that
reliably. This project keeps MAESTRO's *ideas* but inverts the trade-off:

| MAESTRO agents | Local Research |
| --- | --- |
| Long, multi-task prompts | One job per prompt, short and imperative |
| Large context windows | Small overlapping word-windows (~450 words) |
| Trust the model's synthesis | **Verify every note and every claim** against source text |
| Optimized for throughput | Optimized for correctness; sequential and patient |
| Parametric + retrieved knowledge | **Retrieved text only** — outside knowledge forbidden |

## How it works

```
topic
  └─ plan          → a few specific sub-questions          (1 call)
     └─ per question:
        ├─ query    → short keyword search string          (1 call)
        ├─ retrieve → top-k source chunks (corpus / web)
        └─ per chunk:
           ├─ extract → atomic notes + verbatim quotes     (1 call)
           └─ VERIFY  → supported / partial / unsupported  (1 call each)  ← gate
     └─ reflect      → find gaps → dig deeper (repeat)      (1 call)
  └─ synthesize      → one cited paragraph per question     (1 call each)
  └─ VERIFY CLAIMS   → re-check every cited sentence        (1 call each)  ← gate
  └─ summarize       → short executive summary              (1 call)
```

Two verification gates are the point. A note that the source doesn't support is
**dropped**; a final-report claim that its cited notes don't support is
**flagged** in an "Unverified Claims" section. Nothing the model can't ground in
retrieved text gets asserted.

### Small-model prompt discipline (non-negotiable)

See [`local_research/prompts.py`](local_research/prompts.py). Every prompt:
one task, short imperative rules, a hard-constrained output shape (a single word,
or small named-key JSON), and an explicit "use only the provided text" rule.
Verdicts are single-token, temperature 0. JSON is parsed leniently with a single
repair retry.

## Quick start

1. Serve a small model (Ollama example):

   ```bash
   ollama pull qwen2.5:3b-instruct
   ollama serve            # exposes http://127.0.0.1:11434/v1
   ```

2. Install and configure:

   ```bash
   cd local_research
   pip install -r requirements.txt
   cp .env.example .env     # then edit LR_MODEL, LR_CORPUS_DIR, etc.
   ```

3. Give it something to research over. Point `LR_CORPUS_DIR` at a folder of
   `.txt`/`.md` files (fully offline), and/or set `LR_ENABLE_WEB=1`.

### Run the HTTP API

```bash
python -m local_research.app          # serves on 0.0.0.0:8077
```

```bash
# Blocking call (simple; can be slow):
curl -s localhost:8077/research/sync -H 'content-type: application/json' \
  -d '{"topic":"What are the trade-offs of small local models?"}' | jq .markdown -r

# Or job-based with live progress:
JOB=$(curl -s localhost:8077/research -H 'content-type: application/json' \
  -d '{"topic":"..."}' | jq -r .job_id)
curl -N localhost:8077/research/$JOB/stream      # server-sent events
curl -s localhost:8077/research/$JOB | jq .report.stats
```

Endpoints: `GET /health`, `GET /config`, `POST /research`, `POST /research/sync`,
`GET /research/{id}`, `GET /research/{id}/stream`.

### Run the MCP server

```bash
python -m local_research.mcp_server                       # stdio (desktop clients)
LR_MCP_TRANSPORT=sse python -m local_research.mcp_server   # over the LAN
```

Tools: `research_topic`, `decompose_topic`, `verify_claim`, `extract_notes`.

Example Claude Desktop config:

```json
{
  "mcpServers": {
    "local-research": {
      "command": "python",
      "args": ["-m", "local_research.mcp_server"],
      "env": { "LR_MODEL": "qwen2.5:3b-instruct", "LR_CORPUS_DIR": "/data/docs" }
    }
  }
}
```

## Tuning thoroughness vs. time

Bigger numbers = slower but more thorough. All are env vars (see `.env.example`)
and most can be overridden per request (`sub_questions`, `max_rounds`,
`results_per_question`).

| Knob | Effect |
| --- | --- |
| `LR_SUB_QUESTIONS` | breadth per round |
| `LR_MAX_ROUNDS` | how many reflect-and-dig-deeper passes |
| `LR_RESULTS_PER_QUESTION` | sources read per question |
| `LR_CHUNK_WORDS` | window size shown to the model |
| `LR_NOTES_PER_CHUNK` | facts extracted per chunk |

## Tests

```bash
cd local_research
pytest          # runs fully offline with a scripted FakeLLM + temp corpus
```

The tests exercise the full control flow and both verification gates without a
model or network.
