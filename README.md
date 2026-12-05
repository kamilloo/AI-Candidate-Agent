# AI Candidate Agent

**Secure, evidence-grounded AI candidate representation.**

AI Candidate Agent is a recruitment-focused AI application designed to answer questions about a candidate's professional experience, CV, technical competencies, projects and limitations.

The project is developed as part of the Forward Deployed Engineer recruitment assignment for MKM Labs.

## Project goals

- Provide a browser-based chat and documented REST API.
- Generate factually grounded answers using only the approved official CV.
- Explicitly communicate uncertainty and undocumented experience.
- Enforce authentication, access expiration, query quotas and LLM spending limits.
- Mitigate prompt injection and unauthorized data disclosure.
- Provide structured observability and correlated question-and-answer audit records.
- Clearly communicate implementation assumptions and operational constraints.

## Engineering principles

- Evidence before inference.
- Deterministic controls before LLM decisions.
- Security and privacy by design.
- Minimal architectural complexity.
- Verification before delivery.
- Transparent engineering trade-offs.

## Approved MVP technology stack

| Component | Technology |
|---|---|
| Backend | Python, FastAPI |
| Data validation and settings | Pydantic, Pydantic Settings |
| Persistence | SQLite |
| Knowledge base | Private YAML, PyYAML |
| LLM | Google Gen AI SDK — exact model and billing bound pending |
| Frontend | Jinja2, HTML, CSS, JavaScript |
| Observability | structlog JSON events, protected SQLite audit |
| Testing | pytest |
| Deployment | Existing VPS, Cloudflare, Caddy, Docker Compose |

## Operational constraints

| Parameter | Value |
|---|---|
| LLM budget | $5 |
| Global LLM call limit | 100 |
| Rate limit | 5 requests/minute per credential |
| Reviewer access validity | 7 days |
| Default provider-call quota per token | 50 |
| Transcript retention | 7 days after evaluation closes |
| Maximum question length | 500 characters |
| Request timeout | 60 seconds |
| Application language | Polish |

## Documentation

- [Requirements](docs/REQUIREMENTS.md)
- [Architecture](docs/ARCHITECTURE.md)
- [API Design](docs/API_DESIGN.md)
- [Local startup and fixture token](docs/DEVELOPMENT.md#m3-local-rest-api)
- [Polish chat interface](docs/DEVELOPMENT.md#m4-polish-recruitment-chat)
- [SQLite Design](docs/SQLITE_DESIGN.md)
- [Security Design](docs/SECURITY_DESIGN.md)
- [Implementation Plan](docs/IMPLEMENTATION_PLAN.md)
- [Final Decisions, Trade-offs and Scope Exclusions](docs/DECISIONS_AND_TRADEOFFS.md)

## Project status

**Current stage: M4 offline Polish chat and REST API available for local verification.**

Implementation target: 255 minutes plus 45 minutes contingency. Planned deployment: https://ai-candidate-agent.kamilpietka.dev (not yet live). The actual CV, candidate profile, credentials and audit data remain outside public Git.

After local startup, open the application root and verify a token issued offline for the disposable ledger. Production startup and paid Gemini execution are disabled. Live acceptance and deployment remain later milestones.

## Related project

[AI Job Hunter](https://github.com/kamilloo/AI-Job-Hunter) — evidence-aware job discovery, eligibility screening and LLM-assisted technical assessment.

AI Candidate Agent builds on the engineering principles established in AI Job Hunter, applying them to candidate representation rather than job assessment.
