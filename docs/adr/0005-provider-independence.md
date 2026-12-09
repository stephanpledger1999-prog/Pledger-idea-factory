# ADR 0005: Provider independence for all external services

- Status: Accepted
- Date: 2026-12-09

## Decision
Every external service is reached through an internal interface with one or more adapters:

| Interface | Examples of adapters | Notes |
| --- | --- | --- |
| Language model | Anthropic, OpenAI, Google, OpenAI-compatible local servers (Ollama, vLLM) | Structured output via schema; per-adapter price table |
| Embeddings | Hosted embedding APIs, local sentence-transformer models | Model name and version stored with every vector; re-embedding job for migration |
| Image generation and editing | Recraft and others, capability-declared (vector, raster, editing, upscaling) | License terms recorded per adapter |
| Web search and fetch | Model-provider tools, search APIs | Read-only, rate- and spend-limited |
| Object storage | S3-compatible | Content-addressed |

Rules:
1. Business logic never imports a provider SDK directly; only adapters do.
2. Each capability has a configurable primary and fallback adapter.
3. Prompts and schemas are provider-neutral; provider-specific tuning lives in the adapter.
4. Contract tests run every adapter against the same test cases.
5. A mock adapter exists for every interface and is the default in tests and in the development environment until a paid key is authorized.

## Why
Stephan requires that the factory is never permanently bound to one AI provider, and local models must remain possible.
