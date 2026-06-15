"""Local Research: a slow, thorough, verified research pipeline for small CPU models.

Distilled from MAESTRO's multi-agent methodology (plan -> grounded notes ->
verify -> reflect -> synthesize -> verify claims), re-implemented to run well on a
single small (<=3B) instruction-tuned model served locally over an OpenAI-compatible
endpoint (Ollama, llama.cpp, LM Studio, vLLM).

Two front-ends are provided:
  * a FastAPI HTTP service (``local_research.app``)
  * a Model Context Protocol server (``local_research.mcp_server``)
"""

__version__ = "0.1.0"
