# AI Candidate Agent

**Secure, evidence-grounded AI candidate representation.**

AI Candidate Agent is a recruitment-focused application that answers questions about a candidate's professional experience, CV, technical competencies, projects and limitations. It was developed for the MKM Labs Forward Deployed Engineer recruitment assignment.

## What it does

- Provides a Polish browser chat and a documented REST API.
- Uses approved CV evidence, narrowly approved supplementary facts in the evaluation release, and a fixed response for undocumented information.
- Authenticates users with expiring bearer credentials and enforces rolling rate limits and persistent usage reservations.
- Applies deterministic privacy checks before model execution, validates model output, and attributes answers to approved evidence records.
- Correlates safe operational events and protected audit records.

The application is a single-candidate evaluation tool, not a public registration platform or a candidate suitability scorer. The private CV profile, secrets, credentials and audit records stay outside public Git.

## Architecture and technology

| Component | Technology |
|---|---|
| Backend | Python, FastAPI, Uvicorn |
| Validation and settings | Pydantic, Pydantic Settings |
| Persistence | SQLite (stdlib sqlite3) |
| Knowledge base | Approved private YAML; synthetic fixture for tests |
| LLM | Google Gen AI SDK, Gemini 3.1 Flash-Lite; injectable fake by default |
| Frontend | Jinja2, HTML, CSS, JavaScript |
| Observability | structlog JSON events and protected SQLite audit |
| Testing | pytest, mocked provider and browser smoke checks |
| Deployment | Linux VPS, Docker Compose, Caddy, Cloudflare |

## Current implementation status

**M7.1 — recruitment frontend polish merged on 6 December 2026.**

The code includes an offline fake-provider workflow, a restricted Gemini demonstration, controlled paid production support and a one-time evaluation accounting migration. The latest merged PR reports **589 offline tests passed**, with zero failures and zero skips. M7.1 also reports headless Chrome checks at 320px and 960px.

The deployment target is [ai-candidate-agent.kamilpietka.dev](https://ai-candidate-agent.kamilpietka.dev). Repository evidence establishes implementation and reported offline verification, not the current health of the VPS, a completed M7 migration, active reviewer credentials or live acceptance of the latest model response contract.

**M8 — implemented for owner review.** Reviewer access, evaluation capacity and supplemental evidence are available in the branch. Deployment awaits separate authorization. See the [M8 reviewer release runbook](docs/M8_RELEASE.md).

See [Project status and release roadmap](docs/PROJECT_STATUS.md) for milestones, verification evidence, current policies and remaining acceptance checks.

## Operating controls

| Parameter | M8 evaluation release |
|---|---|
| Reviewer credential validity | Up to 21 days at issuance |
| Chat rate | 12 requests per rolling minute per credential |
| Access-status rate | 30 requests per rolling minute per credential in a separate admission bucket |
| Question length | 500 Unicode characters |
| Processing deadline | 60 seconds |
| Evaluation allocation | Up to 200 attempts in the existing evaluation period and up to 200 per evaluation credential |
| Evaluation reservation | USD 0.02 per reserved attempt with a USD 4.00 evaluation ceiling |
| Provider budget | Documented USD 5 project cap and prepaid balance policy; actual billing is separate and not guaranteed by application reservations |
| Transcript retention | 7 days following evaluation closure for application-controlled copies |
| Automatic model retries or reservation refunds | Disabled |

M8 reuses the existing M7 evaluation ledger and requires fresh paid startup authorization. Historical reservations, prior evaluation use and legacy release limits carry forward.

## Documentation

- [Project status and release roadmap](docs/PROJECT_STATUS.md) — current summary and release checks
- [Requirements](docs/REQUIREMENTS.md) — original approved baseline
- [Architecture](docs/ARCHITECTURE.md) — modular design baseline
- [API design](docs/API_DESIGN.md) — public contract
- [SQLite design](docs/SQLITE_DESIGN.md) — original ledger design
- [Security design](docs/SECURITY_DESIGN.md) — threats and controls
- [Implementation plan](docs/IMPLEMENTATION_PLAN.md) — historical milestones and original timebox
- [Decisions and trade-offs](docs/DECISIONS_AND_TRADEOFFS.md) — approved design choices
- [Development guide](docs/DEVELOPMENT.md) — local setup, implementation history, M6B and M7 updates
- [M6A release runbook](docs/M6A_RELEASE.md) — controlled paid deployment, subject to later M7 updates

## Local verification

Use Python 3.12 or 3.13 and SQLite 3.37 or later. See the [development setup](docs/DEVELOPMENT.md#setup-and-verification) and [local REST API instructions](docs/DEVELOPMENT.md#m3-local-rest-api). Ordinary tests use synthetic profiles, disposable ledgers and mocked network calls.

Do not enable paid mode, transmit the actual CV, or modify a production ledger for local testing.

## Related project

[AI Job Hunter](https://github.com/kamilloo/AI-Job-Hunter) applies similar engineering principles to evidence-aware job discovery, eligibility screening and technical matching.
