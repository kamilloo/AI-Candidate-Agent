# API Design

Version 0.2 | Proposed | Trace: FR-01/02/10–13/15/17, SEC-01–12, PERF-02/04

## Endpoints
| Method | Path | Authorization | Purpose |
|---|---|---|---|
| GET | / | Public shell only | Polish chat and token entry; no candidate data embedded |
| POST | /v1/chat | chat | Stateless question answering |
| GET | /v1/health | Public | Minimal readiness status, no configuration |
| GET | /openapi.json | Public contract only | Integration schema, no secrets or personal data |
| GET | /docs | Public contract only | Interactive OpenAPI docs |
| GET | /v1/admin/metrics | metrics:read | Optional aggregate metrics |
| GET | /admin | Public shell only, metrics separately authenticated | Optional owner dashboard |

No administrative mutation routes, upload routes or external retrieval endpoints. Unimplemented optional routes return 404. Same-origin browser calls use Authorization header, no cookies, no token in URL or localStorage. Keep token in memory; clear on reload/logout. Use textContent, not innerHTML, for model output. Disable cross-origin access unless specifically required.

## POST /v1/chat
Content-Type: application/json. Authorization: Bearer <reviewer-token>. Body limit proposed 16 KiB, enforced before parsing even without Content-Length. Strict JSON object with exactly one field, `message`: string, nonblank after trimming, maximum 500 Unicode code points before normalization and after normalization. Reject URLs, pasted code, recognizable executable markup, attachments and extra fields. No history or caller-supplied role/system instructions.

```bash
curl --max-time 65 -X POST "$APP_URL/v1/chat" \
  -H "Authorization: Bearer $REVIEWER_TOKEN" \
  -H 'Content-Type: application/json' \
  --data '{"message":"Jakie doświadczenie ma kandydat z Pythonem?"}'
```

Illustrative successful response (actual facts require approved data):

```json
{
  "request_id": "example-request-id",
  "status": "answered",
  "answer": "Kandydat wykorzystał Python w projekcie AI Job Hunter.",
  "evidence": [{"id": "PRJ-001", "source": "Profil kandydata — AI Job Hunter"}]
}
```

Statuses: `answered`, `partially_answered`, `unknown`, `out_of_scope`. Evidence is nonempty for the first two; fixed fallback text and empty evidence for the last two. Evidence labels are assembled from approved records, never model-provided URLs. All application text in Polish; stable machine codes in English. A valid unknown is HTTP 200, not 404. Do not send raw provider output or validation internals.

```json
{"request_id":"example-request-id","status":"unknown","answer":"Brak informacji na ten temat w profilu kandydata.","evidence":[]}
```

## Error contract
```json
{"request_id":"example-request-id","error":{"code":"rate_limited","message":"Limit zapytań został przekroczony."}}
```

| HTTP | code | Meaning |
|---|---|---|
| 401 | invalid_credential | Missing, invalid or revoked token; WWW-Authenticate: Bearer |
| 401 | credential_expired | Recognized expired reviewer token; WWW-Authenticate: Bearer |
| 403 | insufficient_scope | Valid token lacks permission |
| 413 | body_too_large | Body limit |
| 415 | unsupported_media_type | Not JSON |
| 422 | invalid_question | Invalid schema, empty/long question, URL or pasted code |
| 429 | rate_limited | Rolling minute limit; Retry-After seconds |
| 429 | credential_quota_exhausted | Lifetime token query limit |
| 429 | global_call_limit | 100 attempts consumed |
| 429 | cost_limit | Next reservation would exceed $5 |
| 502 | invalid_provider_response | Invalid structured output/evidence |
| 503 | service_unavailable | Provider/database/config unavailable; fail closed |
| 504 | request_timeout | 60-second processing deadline |

Override FastAPI default validation errors to avoid echoing user input. Do not add Retry-After for permanent quota exhaustion. All errors are JSON except unavoidable infrastructure errors. Add Cache-Control: no-store to authenticated responses. No automatic retries in browser or SDK. UI can show countdown/timeout, but no SLA claim. Request IDs are server generated; repeated submissions count independently.

## Access recovery and assumptions
Return a safe recovery action (e.g. `request_new_token`, `retry_later`, `contact_owner`) in applicable error responses. Expired and lifetime-exhausted credentials get replacement guidance; invalid/revoked tokens remain generic. Rate limits return Retry-After; global exhaustion gets owner-contact guidance, not a promise of renewal. Provide configured contact in the public shell or safe configuration endpoint, with a copyable request ID and no token, question or transcript in the contact message. No new mutation endpoints, no automatic issuance or quota reset. Display a Polish assumptions panel before authentication and an authenticated per-token quota summary after validation (e.g. GET /v1/access with chat scope, no LLM call; separate rate protection). Public settings contain only safe effective values, not candidate data or secret config. Disclose Q&A audit and retention before question submission.

## Deadline and metrics
Start a monotonic deadline at request entry. Reserve time for DB finalization and validation; pass remaining deadline to provider and cap all local waits. On timeout retain reservation if billing uncertain. Configure reverse proxy/client timeout above app limit. Cancellation cannot guarantee provider cancellation or no billing.

Optional metrics JSON contains aggregate counts, known estimated USD, conservatively committed USD, remaining reservation capacity, call limit and latency summary. No token hashes, prompts, CV, raw answers, per-user details or provider errors. Owner reads do not consume LLM quota; apply independent abuse protection. No dashboard writes.

## Correlation and auditing
Every response includes a server-generated request ID where application handling is possible, also in X-Request-ID. Log structured stage events with request ID, pseudonymous credential ID if authenticated, timestamps, elapsed time, outcome, usage and cost metadata. Store sanitized accepted question and final validated answer separately from logs; rejected payloads and raw provider output are never stored. Audit errors are controlled 503, with conservative reservation accounting maintained. No transcript API in MVP; owner reviews offline.

## Contract tests
Test browser/API parity, exact schema, 401/403, 500 vs 501 characters (including Polish/Unicode), invalid JSON/extra fields/URLs/code, legitimate C++ and method names, timeout, all quota errors, sanitized error responses and scope isolation. Verify sixth admitted request is rejected and concurrent last-call reservations cannot both pass.