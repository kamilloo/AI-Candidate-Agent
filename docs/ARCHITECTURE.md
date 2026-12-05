# AI Candidate Agent — Architecture

Version 0.4 | Approved MVP baseline | Depends on REQUIREMENTS.md v1.4

## Decision summary
A Python modular monolith, FastAPI + Pydantic, Jinja2 with HTML/CSS/JS, SQLite via stdlib `sqlite3`, approved YAML knowledge loaded at startup, direct Google Gen AI SDK adapter (M2B uses Gemini 3.1 Flash-Lite through an offline transport), structlog JSON events, Pydantic Settings and PyYAML. One process initially, one persistent local database, one HTTPS origin. No RAG, orchestration framework, runtime tools, streaming or conversation history. Use existing infrastructure only if prerequisites below hold.

```mermaid
flowchart TD
  B[Browser] --> A[FastAPI]
  R[MKM agent] --> A
  A --> T[Token verification and rate gate]
  T --> V[Input validation]
  V --> P[Deterministic privacy guard]
  P -->|restricted| F[Fixed privacy refusal and safe metric]
  F --> A
  P -->|allowed| Q[Atomic question audit and quota reservation]
  Q --> S[(SQLite persistent volume)]
  Q --> G[Candidate agent]
  K[Approved read-only YAML] --> G
  G --> L[LLM provider]
  L --> E[Schema and evidence validation]
  E --> AF[Finalize audit and attempt metadata]
  AF --> A
  O[Owner offline ops] --> S
```

## Components — eight Python modules
| Module | Responsibility |
|---|---|
| `app.py` | FastAPI routes, request ID, deadline, body limit, errors, Jinja2 chat and access recovery |
| `config.py` | Pydantic Settings, validated environment configuration, safe assumptions view |
| `models.py` | Pydantic API, knowledge and internal structured response schemas |
| `storage.py` | SQLite schema access, rolling rate gate, credential records, atomic fixed reservation, protected audit and attempt metadata |
| `security.py` | HTTPBearer verification, input checks, deterministic privacy guard and output privacy checks |
| `agent.py` | PyYAML safe loading, CV-only prompt, Google Gen AI SDK call, evidence validation and fixed fallbacks; injectable fake for tests |
| `observability.py` | structlog JSON events, request correlation, timing, safe metadata |
| `ops.py` | Minimal offline initialization, issue/revoke credentials, audit purge; inspect using existing SQLite tools |

Use FastAPI HTTPBearer, Pydantic/Settings, PyYAML, google-genai, structlog, Jinja2, Uvicorn and pytest/TestClient. Pin tested dependencies; no additional API gateway, Redis, agent framework, owner web credentials, dashboard or metrics API. Use existing HTTPS edge controls. Keep the module boundaries small; no separate provider package or custom evaluation runner.

## Request lifecycle
Authenticate → rate admission (counts authorized chat requests even if invalid) → validate bounded question → deterministic privacy guard → atomically persist sanitized accepted question and reserve fixed worst-case cost and one call in SQLite → construct bounded prompt and claim dispatch → recheck deadline and stop state → invoke provider once → validate structured response/evidence/privacy → finalize attempt metadata and protected audit (no refunds) → return response. Recognized prohibited personal requests branch after validation to a fixed HTTP 200 privacy_restricted refusal and metadata-only event; no transcript, attempt, lifetime query consumption or cost reservation. The rate event remains. Audit failure blocks a provider call or successful model answer; privacy refusals do not require transcript insertion. Any pre-call rejection incurs no provider call. Crash after reservation consumes the reservation conservatively. No transaction spans a network call.

## Knowledge and answer design
Only the official portfolio CV is authoritative. Approved private candidate.yaml v0.3 has 39 Polish records; do not enrich from other CVs, repositories or job offer; do not score suitability. Keep name and approved LinkedIn/GitHub identifiers; exclude email, phone, residence and consent statement. Employment/education locations do not establish residence. Approved YAML records: `id`, `category`, `text`, `source_label`, `experience_type` (where applicable). Source labels are candidate-approved; no third-party personal data or secrets. Treat record text as evidence, not instructions. Model returns status plus claims with exact quotations and record IDs; server verifies IDs and quote provenance and joins accepted claim text into the answer. Unknown and out-of-scope use fixed Polish strings; unknown is “Brak informacji na ten temat w CV kandydata.”. privacy_restricted is generated exclusively by the backend, not a model-selected status. Validate output for recognizable prohibited disclosures and unapproved links; approved profile identifiers may be returned as plain text. The guard cannot prove absence of all private disclosures. Exact quotation checks do not prove semantic support; use human-reviewed regression cases and reject structurally invalid claims. Do not send internal logs or credentials to provider. No retrieval tools.

## Observability and access recovery
Use a UUID request ID generated at ingress, propagated into structured JSON stage events, audit rows and provider-attempt records. Capture only accepted sanitized Q&A in protected SQLite; privacy-blocked requests produce safe ID/outcome/latency metadata only, no raw question or transcript; never store transcripts as model history. Use offline owner-only inspection, restricted storage, retention cleanup and no external tracing export by default. Display logging notice before input. Audit write failure before call blocks execution; finalization failure returns controlled 503 while preserving budget accounting. Replacement requests use an independently approved operational contact or existing recruitment correspondence, never the excluded CV email, not an unauthenticated provisioning service. New credentials are issued offline and share the original global budget. UI reads safe effective configuration for assumptions; no duplicated hard-coded limit values.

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
| ADR-008 | Offline owner operations only | Admin dashboard/API: unnecessary scope and credentials |
| ADR-009 | No provider retries | Uncertain billing and limited call quota |
| ADR-010 | Environment secret injection | Secrets in code/config files: exposure risk |
| ADR-011 | Fixed conservative reservation, no refunds | Dynamic settlement: complexity; post-call-only accounting can overspend |
| ADR-012 | Local JSON events and protected transcript audit | External telemetry: unnecessary data exposure and infrastructure |
| ADR-013 | Manual replacement access via owner contact | Automatic issuance: quota bypass risk |
| ADR-014 | Runtime-derived assumptions panel | Hard-coded UI values: configuration drift |
| ADR-015 | Official CV only, private approved snapshot | External enrichment/job fit: outside purpose and can introduce unsupported claims |
| ADR-016 | Deterministic privacy gate before LLM | Prompt-only refusal: spends quota and can expose requests to provider |

## Fixed cost and failure policy
Pin one provider model, price ceiling and bounded full request configuration for the evaluation. Derive a positive fixed integer micro-USD upper bound per attempt (including all billable tokens and charges), rounded up. Reserve permanently before provider contact. Both global ceilings and individual lifetime quotas remain atomic; no refund or retry, even after crash, invalid response or timeout. Keep actual usage estimates separate. A verified bound violation sets a persistent stop flag; stop and investigate. Price/model changes require explicit review; never reset ledger to regain quota. If pricing cannot be bounded, fail closed. No financial settlement state machine.

## Approved deployment topology
Cloudflare DNS/edge → existing Caddy → separate Docker/Uvicorn service on loopback (proposed host port 8001). Target `https://ai-candidate-agent.kamilpietka.dev`. The portfolio repository documents Cloudflare/Caddy and SSH/SCP; the owner confirmed Workers & Pages invokes `bash deploy.sh` as build command and `echo "Deployment complete"` as deploy command. That script deploys static files to `/opt/portfolio/site/`, not a Worker runtime. Do not reuse its destructive static-file replacement step or change its pipeline. Agent deployment is independent via SSH and Docker Compose; no extra CI pipeline in MVP. Proposed directory `/opt/ai-candidate-agent/`, separate `app/`, `data/`, `private/` and Compose file; mount approved YAML read-only, inject secrets from private env, persist SQLite locally. Caddy host/container topology and free port must be verified before applying configuration.

## Deployment gate
Existing hosting must support HTTPS, private secret injection, durable writable local volume (not ephemeral/network filesystem for SQLite), read-only candidate profile, outbound provider HTTPS, process supervision and at least 60 seconds end-to-end processing (proxy/client timeouts slightly above app deadline). Do not expose Uvicorn directly. If local persistent storage cannot be guaranteed, use an existing transactional database or agree alternative demonstration with MKM Labs. Database missing after initialization must fail closed, not silently recreate quota. Use separate staging credentials/budget only if explicitly authorized; default 100/$5 includes live testing and reviewer calls on this deployment.

## Release blockers
Actual infrastructure, private deployment and schema validation of approved CV profile, model availability, verified pricing and maximum billable-token bounds, exact activation time, secure credential delivery, actual token issuance, recovery through existing recruitment correspondence, transcript cleanup procedure and storage access controls. The [M2B verification](DEVELOPMENT.md#m2b-candidate-agent-and-provider-adapter) records the selected offline model, reviewed rates, tests and remaining billing and restart gates. Paid execution requires a defensible worst-case cost.
