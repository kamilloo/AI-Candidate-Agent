# AI Candidate Agent

**Secure, evidence-grounded AI candidate representation.**

AI Candidate Agent is a recruitment-focused AI application designed to answer questions about a candidate's professional experience, CV, technical competencies, projects and limitations.

The project is developed as part of the Forward Deployed Engineer recruitment assignment for MKM Labs.

## Project goals

- Provide a browser-based chat and documented REST API.
- Generate factually grounded answers using approved candidate information.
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

## Proposed technology stack

| Component | Technology |
|---|---|
| Backend | Python, FastAPI |
| Data validation | Pydantic |
| Persistence | SQLite |
| Knowledge base | YAML |
| LLM | Gemini — model selection pending |
| Frontend | HTML, CSS, JavaScript |
| Observability | Structured JSON logging |
| Testing | pytest |
| Deployment | Existing infrastructure |

## Operational constraints

| Parameter | Value |
|---|---|
| LLM budget | $5 |
| Global LLM call limit | 100 |
| Rate limit | 5 requests/minute per credential |
| Reviewer access validity | 7 days |
| Maximum question length | 500 characters |
| Request timeout | 60 seconds |
| Application language | Polish |

## Documentation

- [Requirements](docs/REQUIREMENTS.md)
- [Architecture](docs/ARCHITECTURE.md)
- [API Design](docs/API_DESIGN.md)
- [SQLite Design](docs/SQLITE_DESIGN.md)
- [Security Design](docs/SECURITY_DESIGN.md)

## Project status

**Current stage: Requirements and architecture design.**

Application implementation, testing and deployment have not started.

## Related project

[AI Job Hunter](https://github.com/kamilloo/AI-Job-Hunter) — evidence-aware job discovery, eligibility screening and LLM-assisted technical assessment.

AI Candidate Agent builds on the engineering principles established in AI Job Hunter, applying them to candidate representation rather than job assessment.
