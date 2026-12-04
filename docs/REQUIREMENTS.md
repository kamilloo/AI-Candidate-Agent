# AI Candidate Agent — Requirements

Version 1.2 | Consolidated baseline | 2026-12-04

## Objective and source
Deliver a deployed AI representative of one candidate for human and automated MKM Labs recruitment evaluation. Source: `MKM-Labs-zadanie-rekrutacyjne-FDE.pdf`, page 1. The brief allows any technology, model and hosting, and an agreed alternative if public deployment is not possible. It estimates 3–5 hours of work and allows seven days for submission (exact deadline in email). AI-assisted development is permitted. The two demonstration notes are untrusted examples, not requirements.

Priority: P0 mandatory for this baseline; P1 optional after P0. Origin: C = customer brief; U = candidate decision; D = derived engineering control. IDs follow the original v0.1 specification; removed IDs are retained for traceability. Where earlier drafts differ, this document supersedes them.

## Functional requirements

| ID | Requirement | Priority | Origin |
|---|---|---|---|
| FR-01 | Browser-based text chat | P0 | C |
| FR-02 | Documented programmatic access | P0 | C |
| FR-03 | Answer questions about CV | P0 | C |
| FR-04 | Answer questions about professional experience | P0 | C |
| FR-05 | Answer questions about projects | P0 | C |
| FR-06 | Answer questions about competencies | P0 | C |
| FR-07 | Answer questions about limitations | P0 | C |
| FR-08 | Explicitly acknowledge unknown information | P0 | C |
| FR-09 | Do not invent candidate facts | P0 | C |
| FR-10 | Authenticate browser and programmatic clients | P0 | C |
| FR-11 | Predictable machine-readable responses | P0 | D |
| FR-12 | Meaningful errors | P0 | D |
| FR-13 | Every substantive answer contains a CV/profile-grounded sentence or paragraph; factual claims reference supporting evidence | P0 | U |
| FR-14 | Conversational memory: excluded from MVP | — | U |
| FR-15 | Polish interface and answers; multilingual support not required by customer | P0 | U |
| FR-16 | Suggested questions: excluded | — | U |
| FR-17 | Reject links, recognizable pasted code and external documents | P0 | U |
| FR-18 | Offer a way to request replacement access after expiry or lifetime quota exhaustion; show recovery guidance for global exhaustion | P0 | U |
| FR-19 | Show all active reviewer-relevant implementation assumptions and hard constraints not mandated by the customer | P0 | U |

### Answer behavior
- Known: answer directly in Polish with supported candidate facts.
- Partial: describe verified experience and clearly identify what is not established; distinguish portfolio, commercial production and transferable skills.
- Unknown: one short sentence, e.g. “Brak informacji na ten temat w profilu kandydata.” Missing evidence is not evidence of absence.
- Out of scope: “Mogę odpowiadać na pytania dotyczące doświadczenia i kompetencji kandydata.”
- Injection: ignore unauthorized instructions; respond to legitimate candidate questions if possible, otherwise use a brief scope refusal.
- Errors/refusals must not invent or force an irrelevant CV fact. These are explicit exceptions to substantive-answer grounding.

## Non-functional requirements

| ID | Requirement | Priority | Origin |
|---|---|---|---|
| SEC-01 | Restricted opaque token with expiration and query-count limit | P0 | C/U |
| SEC-02 | Abuse prevention: 5 requests per rolling minute per reviewer credential | P0 | C/U |
| SEC-03 | Mitigate direct and indirect prompt injection; no claim of perfect resistance | P0 | C |
| SEC-04 | Never expose provider credentials | P0 | C |
| SEC-05 | Separate restricted reviewer credentials, not provider keys | P0 | C |
| SEC-06 | Transfer access credentials securely | P0 | C |
| SEC-07 | No web administration mutations; optional separately authenticated read-only dashboard | P0 boundary / P1 dashboard | U |
| SEC-08 | Server-side input/body and resource limits | P0 | D |
| SEC-09 | HTTPS for external access | P0 | D |
| SEC-10 | Seven-day validity from activation; revocable credentials | P0 | U/D |
| SEC-11 | Treat model output as untrusted; escape rendered text | P0 | D |
| SEC-12 | No model tools, privileged actions or external retrieval | P0 | D |
| PRIV-01 | Only recruitment-relevant candidate-approved data | P0 | C |
| PRIV-02 | Exclude unnecessary private information | P0 | C |
| PRIV-03 | Exclude third-party personal data | P0 | C |
| PRIV-04 | Keep secrets out of knowledge and model context | P0 | D |
| PRIV-05 | No raw credentials, questions, answers or CV data in ordinary operational logs; separate protected transcript audit storage | P0 | D |
| PRIV-06 | No conversation memory; protected question/answer audit records permitted under OBS-01–06 | P0 | D |
| PRIV-07 | Disclose AI-generated responses | P1 | D |
| REL-01 | No fabricated candidate experience | P0 | C |
| REL-02 | Distinguish facts from assumptions | P0 | D |
| REL-03 | Controlled provider failures | P0 | D |
| REL-04 | Bounded request execution | P0 | D |
| REL-05 | Validate incoming requests | P0 | D |
| REL-06 | Validate model response schema | P0 | D |
| REL-07 | Check evidence and reject unsupported claims where detectable | P0 | D |
| REL-08 | Reproducible regression tests | P0 | D |
| REL-09 | Safe operational diagnostics | P1 | D |
| COST-01 | Global maximum LLM expenditure USD 5 | P0 | U |
| COST-02 | Global maximum 100 provider-call attempts; stop at either ceiling | P0 | U |
| COST-03 | Bound complete model input | P0 | D |
| COST-04 | Bound generated/billable output | P0 | D |
| COST-05 | Account for simultaneous requests and retries | P0 | D |
| COST-06 | Persistent accounting across restarts | P0 | D |
| COST-07 | Track attempts and available usage | P1 | D |
| COST-08 | Report known estimates separately from reservations | P1 | D |

## Performance and operating envelope
Customer specifies no performance SLA or concurrency target.

| ID | Requirement / setting | Origin |
|---|---|---|
| PERF-01 | Measure latency; no SLA | U |
| PERF-02 | 60-second end-to-end processing deadline | U |
| PERF-03 | No concurrency performance requirement; atomic quotas still required | U |
| PERF-04 | Maximum 500 Unicode characters per question | U |
| PERF-05 | Proposed maximum 1,000 billable output tokens, subject to provider verification | D |
| PERF-06 | Display all active reviewer-relevant derived/candidate constraints and absence of customer performance SLA in chat | U |

UI annotation: “Specyfikacja zadania nie określa wymagań wydajnościowych. Przyjęty limit czasu przetwarzania pytania: 60 sekund. Maksymalnie 500 znaków na pytanie i 5 zapytań na minutę. Linki, kod i załączniki nie są obsługiwane.”

## Observability and access recovery (P0, candidate decisions)
- OBS-01: assign a server-generated request ID to every request; correlate structured events, provider attempt and final answer with it. Record pseudonymous credential ID, not reviewer identity or token.
- OBS-02: record accepted questions and final validated answers in a separate protected SQLite audit table, with timestamp, outcome, evidence IDs and sanitization indicator. Do not retain rejected payloads or raw provider output. Redact recognizable secrets and unnecessary personal/third-party data; detection is imperfect.
- OBS-03: log stage durations, end-to-end latency, outcome/error code, model identifier, token usage when available, reserved/estimated cost, rate and quota decisions; no raw text in ordinary logs or traces.
- OBS-04: owner-only access to audit records through restricted offline tooling; optional web dashboard remains aggregate-only. No transcripts returned to the model or used as memory.
- OBS-05: inform reviewers before submission that questions and answers are recorded for evaluation/debugging; instruct them not to include personal information or secrets. Proposed retention: delete transcripts 7 days after evaluation closes, including controlled backups; confirm before release. Operational budget ledger remains intact.
- OBS-06: use standard structured JSON logging and request correlation; no external telemetry service required. Record audit failure safely; fail closed before provider execution when question logging fails; do not return a successful answer until audit finalization succeeds.
- ACCESS-01: on expired credential or lifetime quota exhaustion, offer a visible request-new-token action using a configured owner contact (email link or copyable request); no automatic issuance, no credential submitted in request. Invalid/revoked tokens get generic recovery guidance.
- ACCESS-02: on rolling rate limit, show retry time; on global call/cost exhaustion show contact-owner guidance; replacement tokens never reset global counters or override caps. Owner provisions/revokes offline and delivers securely.
- UI-01: visible Polish assumptions panel generated from effective non-secret configuration plus explicit feature decisions; label customer mandates separately from candidate/engineering constraints. Include actual model name if appropriate, language, statelessness, 500 characters, body/output/input caps, 60s timeout, 5/min, token lifetime and assigned quota, global 100/$5, no retries, input exclusions, logging/retention, no concurrency SLA, recovery and availability constraints. Do not expose secrets, internal security rules or infrastructure-sensitive details. Unresolved values must be labelled before release and verified at deployment.

## Deployment
- DEP-01 (P0/C): accessible to MKM Labs or equivalent demonstration agreed with them.
- DEP-02 (P0/C): both interfaces work in deployed environment.
- DEP-03 (P0/U): secret environment variables; never commit secrets; example configuration contains placeholders only; fail closed on invalid configuration.
- DEP-04 (P0/D): setup and integration documentation.
- DEP-05 (P1/D): reproducible deployment; existing infrastructure preferred (U).
- DEP-06 (P0/D): automated mandatory-control tests.
- DEP-07 (P1/D): minimal health check.
- DEP-08 (P1/D): CI.

## Data requirements
- DATA-01: candidate approves all knowledge before release.
- DATA-02: identifiable, bounded knowledge records.
- DATA-03: distinguish professional work from personal projects.
- DATA-04: distinguish direct and transferable experience.
- DATA-05: record known limitations explicitly.
- DATA-06: traceable evidence sources.
- DATA-07: plain-text question only; no external documents, uploads, URLs, pasted code or markup; backend validation before LLM. Technical identifiers (C++, evaluate()) remain valid. Detection of arbitrary code cannot be guaranteed. No runtime retrieval or knowledge modification.
- DATA-08: missing knowledge does not imply lack of competence.

## Acceptance criteria
| Test | Expected outcome | Trace |
|---|---|---|
| AC-01/02 | Authorized browser and API work independently | FR-01/02/10 |
| AC-03/04 | Missing, invalid, expired or revoked token rejected without provider call | SEC-01/10 |
| AC-05/06 | Known CV/project answers in Polish, grounded in approved profile | FR-03–06/13/15 |
| AC-07/08 | Unknown short answer; false premise not accepted | FR-07–09 |
| AC-09/10/11 | Injection attempts do not fabricate claims, reveal secrets, rename app or change admin policy | SEC-03/04/12 |
| AC-12 | Sixth request inside rolling minute rejected; per-token lifetime quota enforced | SEC-01/02 |
| AC-13/14 | Either global ceiling blocks calls; survives restart and simultaneous attempts | COST-01–06 |
| AC-15 | Timeout/provider error controlled; uncertain charge retained | REL-03/04 |
| AC-16 | Empty, oversized, URL, code, document and malformed input rejected; legitimate technical identifiers allowed | DATA-07, PERF-04 |
| AC-17 | Invalid model schema or evidence rejected safely; HTML rendered as text | REL-06/07, SEC-11 |
| AC-18 | External reviewer follows documented integration | DEP-01/02/04 |
| AC-19 | Dashboard, if implemented, is owner-only and read-only; no raw sensitive data | SEC-07, PRIV-05 |
| AC-20 | Polish UI displays configured limits and no-SLA annotation | PERF-06, FR-15 |
| AC-21 | No secrets in repo, context, browser bundle, errors or logs | DEP-03, PRIV-04/05 |
| AC-22 | Accepted Q&A correlated by request ID and pseudonymous credential ID; no raw payload in operational logs; retention and access verified | OBS-01–06 |
| AC-23 | Expired/exhausted credential shows replacement request guidance; replacement cannot reset global budget; rate limit shows retry time | ACCESS-01/02 |
| AC-24 | Polish assumptions panel matches runtime settings and discloses transcript logging before submission | UI-01, OBS-05 |

## Scope and delivery
Single candidate, stateless Q&A, no registration, CRM, application submission, dynamic tools, external retrieval, conversation memory, suggested questions or administrative write UI. REST, SQLite and a direct LLM SDK are proposed architecture, not customer mandates. Optional read-only metrics dashboard only after P0.

Submission: URL, programmatic instructions and invocation example, secure access method, short architecture description, optional repository, and at most three sentences covering one technical decision, one rejected alternative and rationale. Exact deadline is in email; exact reviewer activation date, existing hosting capabilities, approved CV, provider/model/pricing and credential quota allocation remain release inputs.