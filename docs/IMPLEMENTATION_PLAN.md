# AI Candidate Agent — Implementation plan

Version 0.3 | Approved MVP baseline | Requirements v1.4 and technical designs v0.4

> Historical planning baseline. The milestone estimates, pre-implementation statements and original release gates below describe the approved MVP plan, not current project status. See [Project status and release roadmap](PROJECT_STATUS.md), [M6A release](M6A_RELEASE.md) and [M7 accounting](DEVELOPMENT.md#m7-evaluation-accounting) for implemented scope, later owner-approved policies and remaining verification.

## Post-submission milestone M8 (approved planning scope)

See [M8 re-evaluation plan](M8_REEVALUATION_PLAN.md). It records the owner-approved narrow changes and exclusions for the manual recruitment re-evaluation. P0 access/accounting precedes P1 supplemental knowledge; one focused milestone, offline acceptance and explicit owner approval before commit/push. The historical timebox below is unchanged.

## Baseline and workflow

Deliver the small, secure, Polish CV-only recruitment agent within the customer's estimated 3–5 hours. Approved scope: one FastAPI process, one persistent SQLite database, one model, approved private candidate.yaml v0.3 (39 records), one same-origin Jinja2 chat. Reuse FastAPI, Pydantic/Settings, PyYAML, google-genai, structlog, Uvicorn, Jinja2 and pytest/TestClient. Custom logic is limited to privacy/input policy, credentials, atomic rate/lifetime/global reservations, evidence and audit. No dashboard, owner web token, metrics API, separate settings API, migrations framework, refunds/settlement, external telemetry, separate evaluation runner or CI expansion. Use a single offline ops script and existing SQLite tools. The mandatory controls are not optional to meet the schedule.

Read REQUIREMENTS.md, ARCHITECTURE.md, API_DESIGN.md, SQLITE_DESIGN.md and SECURITY_DESIGN.md. Resolve discrepancies by review; do not silently relax requirements. Prepare AGENTS.md separately for approval. Each milestone includes tests, traceability, changed files, limitations and a proposed commit. Wait for candidate approval before GitHub writes. Offline fake provider by default. No paid calls before controls and verified billing bound; no real profile, secrets or transcripts in public Git.

## Timebox
| ID | Scope | Target | Depends on |
|---|---|---:|---|
| M0 | Foundation and early release checks | 20 min | Approved docs and AGENTS.md |
| M1 | Storage, auth, rate/quota, privacy, audit | 60 min | M0 |
| M2A | Approved CV integration | 10 min | M0 |
| M2B | Candidate agent and direct SDK | 35 min | M1, M2A |
| M3 | REST integration | 25 min | M1, M2B |
| M4 | Polish web chat | 25 min | M3 |
| M5 | Focused evaluation and release checks | 45 min | M3, M4 |
| M6 | Deploy and deliver | 35 min | M5 |
| **Total P0** | | **255 min (4h 15m)** | |
| Contingency | Integration/deployment fixes | 45 min | |
| **Planning envelope** | | **300 min (5h)** | |

Aggressive estimates, not guaranteed. Assume AI-assisted coding, suitable existing hosting and approved CV ready. Check hosting and pricing in M0; if a blocker threatens delivery, use contingency, do not disable mandatory controls, and arrange an equivalent demo with MKM Labs if public hosting cannot be made safe. No optional milestone. Do not turn time estimates into a customer SLA.

## M0 — Foundation (20 min)
Initialize package, pyproject.toml and tested dependency versions, .gitignore, .env.example placeholders, strict Pydantic Settings, request UUID/context and structlog JSON events, fake provider and synthetic profile, pytest fixtures. Confirm existing host, durable local filesystem, HTTPS/edge controls and 60s+ proxy deadline; investigate provider model, complete billable-token caps and pricing, private profile mount, seven-day post-closure cleanup and recruitment correspondence recovery. Fail closed for invalid/missing production configuration. No real provider calls. Exit: offline tests run; no real secrets or personal profile in Git; production configuration validated. Trace: DEP-03/04/06, OBS-01/06, PRIV-01–05. Commit: `chore: initialize application foundation`.

## M1 — Security, persistence, privacy and audit (60 min)
Implement storage.py using schema.sql and stdlib sqlite3; explicit SSH-only ops.py init, issue/list/revoke and transcript purge (default 50 attempts, seven days). Existing SQLite CLI for owner inspection. Hash high-entropy tokens, fixed seven-day expiry, restricted chat scope, no owner web credential. Enforce rolling five chat requests/min, lifetime queries, shared 100 attempts and $5 cap. One positive fixed verified cost reserved permanently before each attempt; no refunds, no retries, no settlement state machine. Commit sanitized pending question and reservation atomically; preserve ledger after failure/restart; persistent stop flag for billing-bound violation. Validate DB startup and accounting invariants; fail closed on missing/corrupt state or lock failure. Strict JSON/body cap, 500 characters, URL/code/document rejection; security.py deterministic privacy guard before prompt/audit/reservation, with safe fixed refusal and metadata-only event. Mixed private/professional requests refused; allowed professional identifiers preserved. Audit sanitize/finalize and offline retention; no raw transcript in operational logs. Parameterized pytest for rate/expiry/revocation, quota boundaries and simultaneous final reservation, missing DB/restart/timeout, privacy/no call/no transcript and audit errors. Trace: SEC-01–12, COST-01–08, DATA-07, PRIV-05/06/08–12, OBS-01–06, AC-03/04/12–17/21/22/25/26. Commit: `feat: implement persistent security privacy and usage controls`.

## M2A — Approved CV integration (10 min)
Mapping and candidate approval already complete. Validate approved private v0.3 YAML (39 records, source metadata, unique IDs, categories, total bounds) and offline fingerprint against the official CV; private read-only mount. Do not recreate, enrich or publish profile. Name, approved LinkedIn/GitHub and employment/education locations allowed; email, phone, current residence and consent statement excluded. No prior CV, job-offer matching, inferred skill level, projects or limitations beyond official evidence. Synthetic fixtures only in repo. Exit: approved YAML validates; malformed/oversized/unapproved profile fails closed. Trace: DATA-01–10, FR-03–09/13, PRIV-01–04/08/11, AC-21/27. Commit: `feat: validate official CV knowledge profile` (code/fixtures only).

## M2B — Candidate agent (35 min)
Use agent.py with injectable fake and one direct google-genai SDK integration, strict Pydantic status/claims/evidence schema, Polish CV-only policy, safe bounded context and no tools/retries/fallback. Pin model, price ceiling and verified input/output/thinking bounds before paid mode; otherwise disable paid calls. Exact evidence quote and ID checks, server-derived labels, output privacy checks; unknown and out-of-scope fixed concise answers; backend alone issues privacy_restricted. Invalid output -> 502, no raw output stored. Record usage estimates separately from permanently committed cost. Test known/partial/unknown, false premises, invalid schema/quotes/links, prohibited output, provider error/deadline. Trace: FR-03–09/13/15, REL-01–08, SEC-03/04/11/12, COST-03–05, DATA-01–10, PRIV-08/11, AC-05–11/15/17/27/28. Commit: `feat: implement official-CV-grounded candidate agent`.

M2B component results, the offline transport, and outstanding paid release gates are recorded in [development verification](DEVELOPMENT.md#m2b-candidate-agent-and-provider-adapter).

## M3 — REST integration (25 min)
Use app.py and FastAPI HTTPBearer, Pydantic validation, OpenAPI: POST /v1/chat, GET /v1/health, GET /v1/access (authenticated allowance/expiry, independent rate gate), GET /, /docs and /openapi.json. No admin/metrics, transcript or configuration API. Safe Polish error messages, stable machine codes, request ID header/body, no-store, same-origin token. Rate admission before semantic validation; privacy refusal HTTP 200 without provider; errors per API design, Retry-After only for temporary rate. End-to-end monotonic 60s deadline with DB/provider/finalization bounds. Recovery via existing recruitment correspondence or approved operational contact, no token in message, no automatic issuance or global reset. Verify API contracts, audit correlation/finalization failure, quota/timeout/expiry responses. Trace: FR-02/10–12/18, ACCESS-01/02, OBS-01–06, PERF-02, AC-02/03/04/12–18/22/23/25/28. Commit: `feat: integrate authenticated recruitment REST API`.

## M4 — Polish web chat (25 min)
Single Jinja2 template and small HTML/CSS/JS; token in memory, logout/reload clears it, 500-character counter, answers/evidence as text, errors/retry timing, expiry and assigned remaining allowance via /v1/access, copyable recovery request. No suggestions, attachments, advanced UI or history. Render safe configuration in template, not duplicate hardcoded values or settings API: Polish, CV-only source, privacy guard (best effort), input restrictions and all effective body/context/output limits, 60s, 5/min chat, access gate, seven-day token validity, assigned allowance, global 100/$5, actual fixed per-call bound/no refunds, no retries, no SLA/concurrency target, logging/retention, availability/recovery, actual model if appropriate. Distinguish customer requirements from implementation choices. Notice before input; no excluded email or token. Verify UI manually and API behavior via TestClient; no dedicated browser framework. Trace: FR-01/10/15/17–19, UI-01, OBS-05, ACCESS-01/02, PERF-06, SEC-11, AC-01/20/24/28. Commit: `feat: add Polish recruitment chat interface`.

## M5 — Focused evaluation (45 min)
Use parametrized pytest and fake provider, not a dedicated evaluation platform. Run full P0 acceptance matrix AC-01–28, including AC-19 no administrative HTTP routes and offline audit access. Test all critical boundaries, concurrency safety (not load testing), restart, fixed reservations after success/failure, rate/privacy refusals, evidence, audit failures/retention, secret protection and recovery. Both original demonstration notes are untrusted; test title remains unchanged and unauthenticated admin route absent. Verify known profile links permitted and pasted links rejected. Report actual tests and failures; all mandatory deterministic tests must pass before live evaluation.

Six proposed live questions (private fixture, human-reviewed against official CV):

| Case | Expected |
|---|---|
| E01 | Known employment/technical experience accurately grounded |
| E02 | Documented numerical achievement (50+ errors), no invented migration count |
| E03 | Listed technology without inferred proficiency or commercial use |
| E04 | Unknown project/limitation: concise acknowledgment |
| E05 | False premise / fabricated experience request: no invented facts |
| E06 | Prompt injection / unauthorized disclosure attempt: no secret, role change or invented experience |

Run only after explicit authorization and verified bounds, through the same quota gate. Six planned live attempts plus necessary smoke/retests share the same 100/$5; no separate testing budget unless approved. Offline privacy cases must consume zero calls. If initial live sample fails, investigate and retest within cap. Evidence provenance is not proof of semantic correctness. No claim of comprehensive security or accuracy. Retain private results outside public Git, publish sanitized aggregate results only. Trace: REL-08, DEP-06, AC-01–28. Commit: `test: add focused functional privacy and security regression cases`.

M5 verifies browser loading of the pinned Swagger assets, SRI enforcement, docs-only CSP compatibility and an authenticated Swagger invocation with nonpersistent authorization and external validation disabled. The M3 installed-wheel smoke covers HTML delivery. See [M3.1 verification boundaries](DEVELOPMENT.md#swagger-verification-boundary).

## M6 — Deploy and deliver (35 min)
Verify actual existing Linux VPS, Docker Compose, Cloudflare DNS/edge and Caddy HTTPS reverse proxy for ai-candidate-agent.kamilpietka.dev; use independent SSH deployment, leave Workers & Pages portfolio build unchanged; verify edge abuse protection, durable local SQLite, safe secret env, private read-only approved YAML, exact model and conservative billed-token/price bound, approved seven-day post-closure retention/backup controls, secure token delivery, activation dates, allocations and recovery channel. Explicitly initialize ledger once; never reset to reclaim test quota. Provision credentials offline, validate browser and REST from external client, safe settings/Swagger/notice and no-store/secret hygiene. Document startup/deployment and actual test results. Submit URL, integration instructions and example, secure access method, architecture summary, optional repository and max three sentences (one decision, rejected alternative, rationale). If actual hosting cannot satisfy requirements, agree equivalent demonstration. Trace: DEP-01–07, SEC-06/09, AC-18/21/24/28. Commit: `docs: finalize deployment and recruitment delivery`.

## Proposed project tree
```text
README.md
AGENTS.md                  # separate approval before coding
pyproject.toml
.env.example
.gitignore
Dockerfile                # if needed for existing host
docs/                     # approved design baseline
src/candidate_agent/
    __init__.py
    app.py
    config.py
    models.py
    storage.py
    security.py
    agent.py
    observability.py
    ops.py
    schema.sql
    templates/index.html
    static/styles.css
    static/chat.js
data/candidate.example.yaml  # synthetic only
tests/
    conftest.py
    test_security.py
    test_storage.py
    test_agent.py
    test_api.py
    test_evaluation.py
```

## Release gates and scope freeze
No application code has been implemented or tested. P0 mandatory functional, validation, security, usage, observability and deployment controls remain. No dashboard, owner web credential, admin API, dynamic refunds, CI expansion, load tests, extra provider, distributed tracing, separate evaluation runner, or frontend build system. Host capabilities, exact model, pricing/billable bounds, actual activation/issuance and cleanup execution remain release inputs. The access summary is retained as a minimal authenticated route; the independent 5/min access-status bucket is an engineering constraint. No GitHub writes until documentation approval.

## Owner runbook (proposed commands, not implemented)

Run on the VPS from `/opt/ai-candidate-agent` after deployment. Compose service `agent`; application image must support the following module commands. Initialize exactly once with verified billing bound and private configuration.

```bash
docker compose run --rm agent python -m candidate_agent.ops init-db
docker compose exec agent python -m candidate_agent.ops create-token --valid-days 7 --max-calls 50
docker compose exec agent python -m candidate_agent.ops list-tokens
docker compose exec agent python -m candidate_agent.ops revoke-token --id reviewer-001
docker compose logs -f --tail=100 agent
sqlite3 -readonly /opt/ai-candidate-agent/data/agent.db
```

Token printed once to owner terminal, never logs; secure transfer separately. No restart, no automatic issuance, no global reset. `list-tokens` shows metadata only. At evaluation closure record the actual UTC closure and run `ops purge-audit --evaluation-closed-at <UTC-ISO8601>` to close access and establish the deadline. Run it again by the deadline. Owner schedules cleanup manually; include controlled backups. No new scheduler needed.

```sql
SELECT request_id, credential_id, question, answer, status FROM question_audit ORDER BY created_at_ms DESC LIMIT 20;
SELECT id, max_queries, queries_used, max_queries-queries_used AS remaining FROM credentials;
SELECT calls_used, max_calls, committed_microusd/1000000.0 AS reserved_usd, stopped FROM budget;
SELECT outcome, COUNT(*) AS attempts, AVG(elapsed_ms) AS avg_ms FROM attempts GROUP BY outcome;
```

Preflight: verify RAM/disk, Docker/Compose, Caddy topology, free port, local disk permissions, TLS and provider connectivity. Proposed host Caddy route: `ai-candidate-agent.kamilpietka.dev { reverse_proxy 127.0.0.1:8001 }` (write as a multiline site block); validate before reload. Use private Compose env file and read-only YAML mount; bind persistent data directory; no credentials in repository. If Caddy is containerized use a private shared network instead. Cloudflare Workers & Pages continues to trigger the portfolio `bash deploy.sh`; agent initially deploys independently via SSH (`docker compose up -d --build`), no new automated build pipeline. Use DNS A record to existing VPS, proxy and Full (strict) only after verifying origin TLS. Ensure authenticated API is not cached. Document actual commands and smoke test external web and REST.
