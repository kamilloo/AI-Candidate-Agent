# AI Candidate Agent — Architecture

Version 0.2 | Proposed design | Depends on REQUIREMENTS.md v1.2

## Decision summary
A Python modular monolith, FastAPI + Pydantic, static HTML/CSS/JS, SQLite via stdlib `sqlite3`, approved YAML knowledge loaded at startup, direct LLM SDK adapter (Gemini preferred, model not selected). One process initially, one persistent local database, one HTTPS origin. No RAG, orchestration framework, runtime tools, streaming or conversation history. Use existing infrastructure only if prerequisites below hold.

```mermaid
flowchart TD
  B[Browser] --> A[FastAPI]
  R[MKM agent] --> A
  O[Owner] --> A
  A --> T[Token verification and rate gate]
  T --> V[Input validation]
  V --> Q[Atomic quota reservation]
  Q --> S[(SQLite persistent volume)]
  Q --> G[Candidate agent]
  K[Approved read-only YAML] --> G
  G --> L[LLM provider]
  L --> E[Schema and evidence validation]
  E --> A
  T --> M[Optional owner metrics]
  M --> S
```

## Components
| Component | Responsibility |
|---|---|
| api | Routes, error mapping, deadlines, request size, same-origin UI |
| security | Token hashing, expiry/revocation/scope, rate gate, validation |
| budget | Atomic reservation, attempt state, conservative monetary ceiling |
| knowledge | Load and validate approved records; fixed size; no runtime writes |
| agent | Prompt construction, structured answer, evidence checks, fallback |
| llm | Provider adapter, pinned model, timeout, no tools/retries, usage parsing |
| metrics | Structured events, correlated timings and aggregate dashboard |
| audit | Protected sanitized Q&A records, retention and offline owner access |
| access recovery | Static configured owner contact; offline replacement provisioning |
| assumptions | Render effective safe configuration and design constraints in Polish UI |
| ops | Offline token provisioning/revocation, database migration, deployment |

## Request lifecycle
Authenticate → rate admission (counts authorized chat requests even if invalid) → validate bounded question → prepare exact bounded prompt → reserve worst-case cost and one call in SQLite → invoke provider once → validate structured response/evidence → persist sanitized question and validated answer in protected audit store (question recorded before reservation/provider call); record usage/outcome in structured logs without raw text → return response. Any pre-call rejection incurs no provider call. Crash after reservation consumes the reservation conservatively. No transaction spans a network call.

## Knowledge and answer design
Approved YAML records: `id`, `category`, `text`, `source_label`, `experience_type` (where applicable). Source labels are candidate-approved; no third-party personal data or secrets. Treat record text as evidence, not instructions. Model returns status plus claims with exact quotations and record IDs; server verifies IDs and quote provenance and joins accepted claim text into the answer. Unknown and out-of-scope use fixed Polish strings. Exact quotation checks do not prove semantic support; use human-reviewed regression cases and reject structurally invalid claims. Do not send internal logs or credentials to provider. No retrieval tools.

## Observability and access recovery
Use a UUID request ID generated at ingress, propagated into structured JSON stage events, audit rows and provider-attempt records. Capture only accepted sanitized Q&A in protected SQLite; never store transcripts as model history. Use offline owner-only inspection, restricted storage, retention cleanup and no external tracing export by default. Display logging notice before input. Audit write failure before call blocks execution; finalization failure returns controlled 503 while preserving budget accounting. Replacement requests use an owner contact action, not an unauthenticated provisioning service. New credentials are issued offline and share the original global budget. UI reads safe effective configuration for assumptions; no duplicated hard-coded limit values.

## ADRs
| ID | Proposed choice | Rejected alternative / reason |
|---|---|---|
| ADR-001 | Modular monolith | Microservices: deployment overhead |
| ADR-002 | REST JSON | MCP/A2A: unnecessary for mandatory contract |
| ADR-003 | Opaque bearer tokens | JWT: server state already necessary |
| ADR-004 | SQLite on durable local storage | Redis/Postgres: additional infrastructure unless existing environment requires it |
| ADR-005 | Bounded complete profile | Vector RAG: no demonstrated retrieval need |
| ADR-006 | Stateless Q&A | Conversation memory: not required |
| ADR-007 | Plain-text validation | Document ingestion: not requested, larger attack surface |
| ADR-008 | Optional read-only dashboard | Admin CRUD: unnecessary permissions |
| ADR-009 | No provider retries | Uncertain billing and limited call quota |
| ADR-010 | Environment secret injection | Secrets in code/config files: exposure risk |
| ADR-011 | Conservative worst-case reservation | Post-call-only accounting: can overspend under concurrency |
| ADR-012 | Local JSON events and protected transcript audit | External telemetry: unnecessary data exposure and infrastructure |
| ADR-013 | Manual replacement access via owner contact | Automatic issuance: quota bypass risk |
| ADR-014 | Runtime-derived assumptions panel | Hard-coded UI values: configuration drift |

## Deployment gate
Existing hosting must support HTTPS, private secret injection, durable writable local volume (not ephemeral/network filesystem for SQLite), read-only candidate profile, outbound provider HTTPS, process supervision and at least 60 seconds end-to-end processing (proxy/client timeouts slightly above app deadline). Do not expose Uvicorn directly. If local persistent storage cannot be guaranteed, use an existing transactional database or agree alternative demonstration with MKM Labs. Database missing after initialization must fail closed, not silently recreate quota. Use separate staging credentials/budget only if explicitly authorized; default 100/$5 includes live testing and reviewer calls on this deployment.

## Release blockers
Actual infrastructure, approved CV, model availability, verified pricing and maximum billable-token bounds, exact activation time, secure credential delivery, per-token allocations, owner contact, transcript retention approval and storage access controls. No provider model or pricing is asserted in this design. If a defensible worst-case cost cannot be calculated, do not enable paid calls. No implementation or testing has been performed yet.