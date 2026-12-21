# AI Candidate Agent — Project status and release roadmap

Reviewed 2026-12-16 against main at [d1bc85ff](https://github.com/kamilloo/AI-Candidate-Agent/commit/d1bc85ff4e6cf21da033b1c256785e3e91adfc20).
This is a documentation summary, not a new acceptance test or authorization to deploy.

## Executive summary

AI Candidate Agent implements a single-candidate, CV-grounded Polish recruitment chat and REST API. It uses a Python modular monolith, deterministic security and privacy controls, a persistent SQLite ledger and one direct Gemini integration. The most recent merged milestone is M7.1; the original M0–M6 timebox is historical, not a current completion estimate.

## Implementation and evidence

| Milestone | Delivered scope | Recorded verification |
|---|---|---|
| M0–M1 | Foundation, authentication, rate limiting, audit and atomic reservations | [PR #1](https://github.com/kamilloo/AI-Candidate-Agent/pull/1), [PR #2](https://github.com/kamilloo/AI-Candidate-Agent/pull/2): 159 tests after M1.1 |
| M2A–M2B | Approved profile loader, model adapter and evidence validation | [PR #3](https://github.com/kamilloo/AI-Candidate-Agent/pull/3), [PR #4](https://github.com/kamilloo/AI-Candidate-Agent/pull/4): 375 tests after M2B.1 |
| M3–M4 | REST API, HTTP lifecycle, browser chat and recovery | [PR #5](https://github.com/kamilloo/AI-Candidate-Agent/pull/5), [PR #6](https://github.com/kamilloo/AI-Candidate-Agent/pull/6): 469 tests |
| M5A–M5B | Restricted Gemini demo and approved candidate mode | [PR #7](https://github.com/kamilloo/AI-Candidate-Agent/pull/7), [PR #8](https://github.com/kamilloo/AI-Candidate-Agent/pull/8): 502 tests; owner-reported synthetic connectivity separately |
| M6A | Controlled paid production support and migration | [PR #9](https://github.com/kamilloo/AI-Candidate-Agent/pull/9): 534 tests according to the release runbook |
| M6B.1–M6B.3 | Safe rejection diagnostics, evidence-supported employer-name handling and simplified model response | [PR #10](https://github.com/kamilloo/AI-Candidate-Agent/pull/10)–[PR #12](https://github.com/kamilloo/AI-Candidate-Agent/pull/12): 577 tests |
| M7 | One-time evaluation accounting, retaining historical ledger | [PR #13](https://github.com/kamilloo/AI-Candidate-Agent/pull/13): 589 tests; live migration not performed in PR |
| M7.1 | Frontend navigation, privacy notice and recovery usability | [PR #14](https://github.com/kamilloo/AI-Candidate-Agent/pull/14): 589 full-suite tests, 169 focused tests and mocked Chrome checks |

Reported test counts are successive snapshots, not additive. The latest PR reports zero failures and zero skips. Offline tests do not establish live model answer quality, security completeness or real deployment health.

## Active release differences from the original baseline

- **Grounding (M6B.3):** the model returns status, bounded answer text and up to three evidence IDs. The server validates and resolves IDs against approved records, derives trusted source labels and screens answers. Exact per-claim quotes are no longer part of the internal model response. Record attribution is not proof of semantic correctness.
- **Accounting (M6A):** the owner-approved operational reservation policy superseded the earlier requirement for a verified worst-case billing bound for that release. The initial paid allocation was eight attempts with USD 0.50 reserved per attempt.
- **Accounting (M7):** a one-time approved migration allows up to 100 additional evaluation attempts at USD 0.02 each, with a USD 2.00 evaluation reservation ceiling. Historical synthetic and paid attempts remain at their original amounts. Reservations are not refunds or invoices; the documented USD 5 provider budget policy does not guarantee a hard cap on actual charges.
- **Startup:** paid operation is separate from the default fake provider. It requires the matching migrated ledger, an authorized single-worker start, trusted Caddy ingress and the owner-verified provider configuration. Do not initialize a new ledger to bypass these controls.
- **Scope:** there is no public registration, multi-candidate platform, automatic reviewer issuance or web administration. These were excluded from the recruitment MVP.

For operational details, read [M6A release](M6A_RELEASE.md) alongside the subsequent [M6B contract](DEVELOPMENT.md#m6b3-gemini-response-contract) and [M7 accounting](DEVELOPMENT.md#m7-evaluation-accounting). Historical baseline documents describe earlier decisions; contradictions should be reconciled by owner approval rather than silent reinterpretation.

## M8 — approved planning scope (2026-12-21)

M8 is planned, not implemented or deployed. The owner approved nine focused changes: A1–A4 (reviewer access and evaluation capacity), C1–C3 (approved candidate facts), D1–D2 (agent identity and REST integration). Target limits are 21-day maximum credential validity, 12 chat and 30 access requests/minute per credential, and 200 total evaluation attempts at USD 0.02 (USD 4 evaluation ceiling). Existing evaluation consumption and historical records must remain intact. Provider model, billing behavior, retry policy and other excluded changes remain unchanged. See [M8 re-evaluation plan](M8_REEVALUATION_PLAN.md) for the full decision log, acceptance gates, and unresolved provider-use constraint.

## Remaining release and evaluation checks

| Priority | Action | Completion evidence |
|---|---|---|
| P0 | Confirm authorized image, private profile, provider account policy, trusted ingress, persistent ledger and current VPS state | Owner-reviewed deployment record |
| P0 | Confirm M7 migration and accounting preservation; complete only if not already done and expressly authorized | Read-only checks of ledger identity, historical totals, safety stops and evaluation usage |
| P0 | Verify health, authenticated access and reviewer availability | External TLS and API checks; protected token handoff |
| P0 | Conduct explicitly authorized, budgeted live acceptance of the M6B.3 model contract | Human-reviewed examples: known, partial, unknown, false premise, privacy and injection cases; no published private transcripts |
| P0 | Document evaluation closure and dispose of controlled transcripts and backups by deadline | Retention and accounting verification |
| P1 | Align documentation with the approved release and publish sanitized evaluation results | Reviewed documentation-only PR |

No step in this document authorizes infrastructure changes, provider spending or credential issuance. If a live check was already completed, record its evidence rather than repeating paid or destructive operations.

## Documentation enhancement plan

1. Keep the approved baseline documents and original timebox; distinguish them from current status.
2. Maintain README and this summary as the navigation entry points and link milestone evidence.
3. Reconcile the older architecture, API, security, SQLite and AGENTS guidance with M6B.3 and M7 in a separately reviewed documentation change. Do not silently relax the historical privacy or accounting requirements.
4. Publish sanitized, human-reviewed evaluation outcomes only after actual execution.

## Reusable engineering practices

AI Job Hunter can adapt deterministic policy gates, evidence validation, structured observability, durable usage accounting and private deployment practices. Its public beta needs a separate multi-user identity and isolation design; the Candidate Agent's manually issued reviewer credentials and single-candidate ledger are not a public registration solution.
