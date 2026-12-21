# MVP trade-offs, final decisions and scope exclusions

Approved design baseline: Requirements v1.4, technical designs v0.4, implementation plan v0.3 — 2026-12-04.

## Decision context

MKM Labs estimates 3–5 hours for the recruitment assignment. The initial P0 plan of 375 minutes was reduced to 255 minutes, with a 45-minute contingency (300 minutes total). The 120-minute reduction (32%) is a planning estimate, not measured development time. The aim is to deliver a secure and usable candidate agent, not a general-purpose production platform. Mandatory requirements and the candidate-approved security, privacy, usage and observability policies are retained; scope is reduced by removing optional features and consolidating implementation.

## Later owner-approved scope: M8 (2026-12-21)

The original trade-offs below are historical. The [M8 re-evaluation plan](M8_REEVALUATION_PLAN.md) records nine specifically approved changes and all rejected backlog items. In particular, M8 permits tightly approved supplementary knowledge alongside CV evidence, not external retrieval or general knowledge; increases evaluation-only access and reservation ceilings without resetting the ledger; and retains the existing security and provider behavior. These are approved targets, not implemented controls.

## Final decisions and trade-offs

| Decision | Alternatives considered / rejected | Rationale and accepted trade-off |
|---|---|---|
| FastAPI, Pydantic/Settings, PyYAML, Uvicorn | Custom API, schema or configuration framework | Reuse established components and generated OpenAPI; application-specific rules still require tests. |
| Eight-module Python modular monolith | Microservices and numerous small modules | Less integration and deployment overhead; retain clear responsibilities within the application. |
| REST JSON and same-origin Jinja2/HTML/CSS/JS | MCP/A2A, SPA framework, streaming | Satisfies browser and programmatic access without extra protocols or frontend builds; limited UI sophistication. |
| Official CV only, private approved YAML v0.3 | Multiple CVs, external enrichment, vector RAG, job-fit scoring | Traceable factual representation; incomplete CV information remains unknown, even if other public sources contain it. |
| Stateless Q&A, complete bounded profile | Conversation memory, dynamic retrieval and tools | Smaller attack surface and predictable request scope; no conversational continuity. |
| Direct Google Gen AI SDK, one verified model and fake for tests | LangChain/LangGraph, multi-provider orchestration, retries/fallback | Less abstraction and billing ambiguity; provider dependence and controlled failures are accepted. Exact model and billable bounds remain release gates. |
| Opaque hashed expiring tokens, SSH-only owner operations | JWT, registration, automated issuance, Unkey or separate owner web identity | Existing persistent state suffices; no extra service or admin attack surface. Owner must manually approve and provision replacements. |
| SQLite with atomic admission and usage transactions | Redis/PostgreSQL, SlowAPI/limits with separate persistent backend, distributed counters | One durable local store for audit and quotas; appropriate for small single-instance deployment, not horizontal scaling. |
| Fixed verified worst-case reservation before each attempt, no refunds | Dynamic financial settlement and post-call-only accounting | Preserves independent 100-attempt and $5 ceilings under verified billing assumptions; conservative reservations may leave budget unused. Fail closed if bound unavailable or violated. |
| Deterministic privacy guard plus restricted knowledge, prompt and output validation | Prompt-only privacy, heavy PII detection framework such as Presidio | Detect recognizable private-information requests without LLM cost or transcripts; rule-based intent detection and output checks are imperfect, and evidence matching is not semantic proof. |
| structlog JSON events and protected SQLite Q&A | External telemetry, dashboards, aggregation API, distributed tracing | Correlation and owner inspection without extra infrastructure or third-party transcript exposure; manual investigation via SSH and read-only SQL. |
| pytest parameterization and six representative live cases | Dedicated evaluation runner, broad load suite, browser automation | Focus on mandatory behavior, injection examples, concurrent quota safety and regression checks; manual browser/deployment smoke test and limited live coverage do not establish comprehensive assurance. |
| Existing VPS, Cloudflare DNS/edge, Caddy and separate Docker Compose service | New VPS, nginx replacement, new automated deploy pipeline | Reuse hosting and isolate agent data and lifecycle from portfolio. Manual SSH deployment is simpler; actual resources, network, TLS and provider connectivity must be verified. |

## Approved operational decisions

- Default 50 provider calls per token, seven-day validity, five chat requests per rolling minute per credential; replacements never reset the global limits. Separate access-status rate allowance as defined in the API design.
- 100 global provider attempts and $5 maximum reserved cost; live tests consume the same limits unless a separate testing budget is explicitly approved. No automatic retries or financial refunds.
- Owner-only SSH token issuance, listing and revocation; recovery via existing recruitment correspondence, not the excluded CV email.
- Accepted sanitized questions and validated answers in protected SQLite; blocked privacy requests produce metadata only. Delete transcripts within seven days after evaluation closes, including controlled backups; preserve usage accounting. Owner schedules cleanup.
- Target: https://ai-candidate-agent.kamilpietka.dev. Existing portfolio Cloudflare Workers & Pages build invokes its own deploy.sh; leave that workflow unchanged. Agent deployment initially independent via SSH and Docker Compose.
- Private CV and approved candidate.yaml remain outside public Git; public repository uses synthetic example data only. Name and approved professional profile identifiers are permitted; email, phone, residence and other prohibited private details are excluded.

## Explicitly removed or deferred (not release requirements)

| Removed/deferred scope | Replacement or reason |
|---|---|
| Admin dashboard, owner web credentials, admin metrics API | Offline ops and SQLite read-only inspection |
| Separate settings API, advanced frontend, suggested questions, streaming | Server-rendered assumptions and basic chat; retain authenticated access-status endpoint |
| Financial refunds, settlement state machine | Permanent conservative reservations |
| Database migration framework, separate audit tooling | One schema, offline ops, existing SQLite CLI |
| External authentication, Redis, extra telemetry infrastructure | Local persistent controls and structured logs |
| Multiple LLM providers, retries, tool orchestration | One bounded provider attempt and controlled error |
| Separate evaluation framework, broad load testing, automated browser suite | Focused pytest, concurrency boundary tests, manual smoke checks |
| CI/CD expansion and agent automated deployment pipeline | Local verification and independent manual SSH deployment |
| Job matching, candidate scoring, external knowledge enrichment | Outside the factual candidate-representation objective |

These are intentional exclusions, not unfinished mandatory requirements. Revisit only if a demonstrated need arises and the owner approves a scope change. Do not remove mandatory checks to recover time.

## Remaining release gates

Implementation and runtime verification have not started. Verify VPS capacity, Docker/Compose and Caddy topology, free port, DNS/TLS, private storage permissions, approved profile schema, provider model/pricing and maximum billable bounds, actual token activation, secure delivery, cleanup procedure, and external browser/REST smoke tests. See [implementation plan](IMPLEMENTATION_PLAN.md), [architecture ADRs](ARCHITECTURE.md) and [requirements acceptance criteria](REQUIREMENTS.md).

## Suggested submission decision (three sentences)

I chose a small FastAPI application with persistent SQLite controls and a direct LLM SDK to provide both browser and programmatic access while keeping security, usage limits and auditability explicit. I rejected a distributed architecture with external rate-limiting and orchestration services because the short recruitment evaluation does not justify the added operational complexity. The trade-off is single-instance operation and conservative quota consumption in exchange for simpler deployment and verifiable limits.
