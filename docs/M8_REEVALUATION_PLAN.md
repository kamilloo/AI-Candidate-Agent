# M8 — Recruitment re-evaluation readiness

Decision date: 2026-12-21. Status: owner-approved scope. The M8 branch is implemented for owner review. M7.1 remains the most recent merged release. See the [M8 reviewer release runbook](M8_RELEASE.md) for effective branch behavior and deployment gates. This addendum applies only to M8 and supersedes conflicting original baseline requirements only for the specific approved changes below. Do not treat target values as active runtime policy.

The decisions below describe the original M8 scope. The owner-approved M8.1 follow-up supersedes A2 with 30 chat admissions per rolling minute per credential and refines the grounding instructions for C2, C3, D1 and D2, including how to describe incomplete experience evidence. See [M8.1 release notes](M8_RELEASE.md#m81--grounding-and-reviewer-rate-limit) for effective branch policy and verification.

## Purpose

Make the existing application usable for a manual recruitment re-evaluation: provide sufficient reviewer access and improve factual answers to the missing candidate and integration topics, without introducing new infrastructure or changing inference behavior.

The owner-reported review found frequent rate rejections and provider/service errors, along with missing knowledge on AI projects, motivation, availability and integration. Application logs confirm local rate-admission rejections (429) before provider reservation. Provider/service errors (503) are a separate issue; this milestone does not claim to resolve them.

## Approved backlog and priority

| ID | Priority | Decision and target |
|---|---|---|
| A1 | P0 | Maximum reviewer credential validity 21 days; expiry explicitly set by owner at issuance and long enough for the evaluation. |
| A2 | P0 | Evaluation chat: 12 requests per rolling minute per credential. |
| A3 | P0 | Evaluation access-status: 30 requests per rolling minute per credential, independent of chat. |
| A4 | P0 | 200 total attempts in the existing evaluation period; USD 0.02 per attempt; USD 4 evaluation reservation ceiling. Preserve the USD 5 documented provider budget policy. |
| C1 | P1 | Incorporate approved candidate AI projects, AI-assisted engineering practice and portfolio examples. Distinguish personal/demo work from commercial production experience. |
| C2 | P1 | Incorporate the owner-approved motivation for the Forward Deployed Engineer role. |
| C3 | P1 | Incorporate the owner-approved salary response and availability. |
| D1 | P1 | Explain the agent's identity and purpose from trusted application facts. |
| D2 | P1 | Explain existing REST integration, bearer authorization and API documentation from trusted application facts. |

A2 deliberately retains headroom against the owner-reported provider quota of 15 requests/minute. Multiple credentials can still collectively hit a provider limit; a higher local access rate does not change Gemini capacity. Do not claim the upstream 503/429 risk is eliminated.

## Explicitly rejected / not in M8

| ID | Scope excluded |
|---|---|
| B1 | Provider availability changes, retries or fallback |
| B2 | Expanded provider diagnostics |
| B3 | Generic error-handling redesign |
| B4 | Model change or reliability overhaul |
| B5 | Provider tier/billing redesign |
| C4 | New candidate limitations or weaknesses |
| C5 | Broader competency-answer improvements |
| D3 | New security refusal behavior |
| D4 | Ambiguous-question handling |
| D5 | General knowledge / unrestricted scope |
| D6 | Language detection or multilingual redesign |
| D7 | Conversation history or memory |

Retain existing security, privacy, audit, inference, public REST schemas and status codes, one direct Gemini adapter, no retries, no refunds, no new dependencies or endpoints. No candidate suitability scoring, unapproved factual enrichment, or production credential administration by the implementation task.

## Policy differences

| Control | M7.1 | M8 target |
|---|---:|---:|
| Maximum token validity | 7 days | 21 days |
| Chat rate (rolling/per credential) | 5/min | 12/min |
| Access rate (rolling/per credential) | 5/min | 30/min |
| Shared evaluation attempts | 100 | 200 |
| Evaluation reservation per attempt | USD 0.02 | USD 0.02 |
| Evaluation reservation ceiling | USD 2 | USD 4 |
| Documented provider budget | USD 5 | USD 5 |
| Transcript retention after evaluation closure | 7 days | 7 days |

Do not alter historical paid or synthetic limits/counters or replay the M7 migration. Do not reopen a closed evaluation or lift a billing stop. Increase the existing evaluation cap rather than create a new period. For example, 23 already consumed attempts leave 177 of the new total, not 200 fresh attempts. Re-read the live ledger before calculating actual remaining capacity. Existing token expirations and balances do not change automatically. The owner provisions a new reviewer credential after deployment; its allowance must respect remaining shared capacity. Legacy/non-evaluation release limits remain unchanged unless an explicit compatibility requirement is reviewed. Preserve the startup authorization and effective policy binding.

## Knowledge and attribution

Keep all 39 original approved CV records, their source metadata and fingerprint safeguards. Add only owner-approved supplementary knowledge, using the existing evidence model where practical; a private candidate supplement may be preferable if it avoids altering the CV fingerprint. Preserve fail-closed validation of approved sources, IDs and profile integrity. Obtain approval for the real private artifact and its integrity metadata before live use. Use synthetic fixtures in public Git.

The supplement is limited to the approved cover-letter facts, candidate declarations about motivation/salary/availability and trusted facts about the deployed agent (identity, purpose and REST API). Keep private statements, real candidate YAML, source documents and reviewer transcripts out of public Git. Candidate-owned AI experiments do not establish commercial AI experience. Do not invent a salary, candidate code or unsupported qualification. Public project/documentation URLs may appear only if explicitly approved, exactly grounded and validated; do not broaden link or privacy rules generally.

Keep the simplified internal response contract (status, bounded answer, up to three evidence IDs) and the existing public REST contract. Resolve citations and source labels server-side. Distinguish CV, candidate-provided supplement and application documentation; use minimal source-neutral wording in prompt, fallback and frontend labels so supplemental information is not presented as CV evidence. Evidence validation is not a guarantee of semantic support. Existing privacy refusals remain unchanged.

## Implementation and offline acceptance gates

One focused milestone, with P0 access/accounting first and P1 knowledge second, followed by one review and deployment if authorized.

- Verify actual code/schema first. Existing evaluation-specific limits should be increased without changing historical schema/counters; no new migration is anticipated, but verify compatibility and report any required migration before proceeding.
- Credential tests: 21-day issuance accepted, 22-day rejected; expiration, revocation, scope and unchanged old credential validity; owner-only issuance.
- Rate tests: exactly 12 chat and 30 access admissions in their respective rolling windows; next rejected, correct Retry-After, reset after window, independent buckets; access checks do not invoke the provider or reserve attempts.
- Accounting tests: existing migrated ledger with usage preserved, final attempt 200 accepted and 201 rejected, USD 4 ceiling, cross-credential/concurrent last-slot protection, restart and prior stops/closure; unsuccessful provider attempts retain their reservations; no reset/refund.
- Knowledge tests: approved AI project facts with no invented commercial production experience; motivation, salary and availability individually and together; agent identity and existing REST integration; unknown candidate facts and missing candidate code remain unknown; rejected injection, private-detail and unsupported URL cases; trusted citations and source distinctions.
- Run focused and complete offline suites with fake/mocked provider, synthetic profiles and no real networking. Verify frontend and REST compatibility. Report actual results and deviations, inspect diff for confidential data, and seek explicit owner approval before committing/pushing.
- No live provider calls, token creation, production changes, or deployment as part of implementation. Later owner-authorized deployment must preserve accounting, check health and authenticated access without inference, and verify credential expiry and remaining allowance before secure handoff.

## Known constraint

The owner prefers to retain the Gemini Free Tier. The deployed release has an existing paid-startup authorization contract and the provider account/tier eligibility for externally accessible use remains unresolved. M8 does not change the provider model or tier, misrepresent billing status, or bypass existing provider/startup requirements. Confirm the applicable provider terms and actual project configuration before authorizing any live provider use. Rate-limit changes cannot guarantee a successful provider response.

## Documentation maintenance

This planning addendum records approved scope. Keep historical requirements/designs intact and mark target policies as pending until implementation and verification are complete. Update current operating documentation, effective settings examples, frontend wording and source-policy guidance when implemented. No milestone is complete until offline verification, review and owner approval; live re-evaluation is separate.
