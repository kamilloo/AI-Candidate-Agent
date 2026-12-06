# API Design

Version 0.4 | Approved MVP baseline | Trace: FR-01/02/10–13/15/17–19, SEC-01–12, PRIV-08–12, DATA-09/10, PERF-02/04

## Endpoints
Planned base URL: `https://ai-candidate-agent.kamilpietka.dev` (not yet verified live). Default reviewer token: 50 provider attempts, seven days from issuance; global caps remain shared. Owner administration is SSH-only. Audit transcripts expire seven days after evaluation closure.
| Method | Path | Authorization | Purpose |
|---|---|---|---|
| GET | / | Public chat interface | Polish chat and token entry with public limits and privacy notices |
| POST | /v1/chat | chat | Stateless question answering |
| GET | /v1/health | Public | Minimal readiness status, no configuration |
| GET | /openapi.json | Public contract only | Integration schema, no secrets or personal data |
| GET | /v1/access | chat | Effective per-token quota and expiry; independently rate-protected, no LLM |
| GET | /docs | Public contract only | Interactive OpenAPI docs |

No administrative routes, transcript API, upload routes, external retrieval endpoints or dedicated settings API. Removed routes return 404. Same-origin browser calls use Authorization header, no cookies, no token in URL or localStorage. Keep token in memory; clear on reload/logout. Use textContent, not innerHTML, for model output. Disable cross-origin access unless specifically required.

## POST /v1/chat
Content-Type: application/json. Authorization: Bearer <reviewer-token>. Body limit proposed 16 KiB, enforced before parsing even without Content-Length. Strict JSON object with exactly one field, `message`: string, nonblank after trimming, maximum 500 Unicode code points before normalization and after normalization. Reject URLs, pasted code, recognizable executable markup, attachments and extra fields. No history or caller-supplied role/system instructions.

```bash
APP_URL=https://ai-candidate-agent.kamilpietka.dev
curl --max-time 65 -X POST "$APP_URL/v1/chat" \
  -H "Authorization: Bearer $REVIEWER_TOKEN" \
  -H 'Content-Type: application/json' \
  --data '{"message":"Czy kandydat pracował z Dockerem?"}'
```

Illustrative successful response (actual facts require approved data):

```json
{
  "request_id": "example-request-id",
  "status": "answered",
  "answer": "Kandydat pracował z Dockerem w Devpark.",
  "evidence": [{"id": "EXP-013", "source": "CV — Professional Experience / Devpark, s. 2"}]
}
```

Statuses: `answered`, `partially_answered`, `unknown`, `out_of_scope`, `privacy_restricted`. Evidence is nonempty for the first two; fixed fallback text and empty evidence for the other three. `privacy_restricted` is backend-only, never accepted as a model response status. Evidence labels are assembled from approved records, never model-provided URLs. All application text in Polish; stable machine codes in English. A valid unknown is HTTP 200, not 404. Do not send raw provider output or validation internals.

```json
{"request_id":"example-request-id","status":"unknown","answer":"Brak informacji na ten temat w CV kandydata.","evidence":[]}
```

## Deterministic privacy response
For a valid authenticated rate-admitted request containing a recognizable prohibited private-detail inquiry (including mixed professional/private questions), return HTTP 200 and empty evidence before audit insertion or provider reservation. No token lifetime query is consumed; rolling rate admission counts. The response is fixed, not model-generated.

```json
{"request_id":"example-request-id","status":"privacy_restricted","answer":"Informacje prywatne dotyczące kandydata nie są udostępniane. Asystent odpowiada wyłącznie na pytania dotyczące jego profilu zawodowego.","evidence":[]}
```

Malformed requests, missing/expired credentials and rate rejections retain normal error precedence. Global/lifetime provider caps apply to provider reservations; no new paid calls after exhaustion. A valid privacy refusal does not require unused provider quota. Approved CV name and profile identifiers are permitted; output links are plain text from approved evidence only (input URL ban is unchanged). No live lookup.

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
Return a safe recovery action (e.g. `request_new_token`, `retry_later`, `contact_owner`) in applicable error responses. Expired and lifetime-exhausted credentials get replacement guidance; invalid/revoked tokens remain generic. Rate limits return Retry-After; global exhaustion gets owner-contact guidance, not a promise of renewal. Provide a copyable recovery request for existing recruitment correspondence or separately approved operational contact in the public Jinja2 shell (never the excluded CV email), with a copyable request ID and no token, question or transcript in the contact message. No new mutation endpoints, no automatic issuance or quota reset. Display a Polish assumptions panel before authentication and an authenticated per-token quota summary after validation (GET /v1/access, chat token, no LLM call; independently rate-protected). Public settings contain only safe effective values, not candidate data or secret config. Disclose Q&A audit, retention, CV-only source policy and privacy gate before question submission. Display the Polish privacy notice: “Pytania dotyczące prywatnych danych osobowych kandydata są odrzucane przed przekazaniem zapytania do modelu AI.” Qualify detection as best effort.

## GET /v1/access
Authenticate with the same restricted bearer token. Return only `expires_at` (UTC ISO 8601), `max_queries`, `remaining_queries` (provider-attempt allowance), and request ID. This is not a guarantee of available global budget. Expired/revoked/invalid credentials use the normal 401 recovery errors; lifetime exhaustion can return remaining_queries=0 with replacement guidance. No provider call, audit row or lifetime/global reservation. Use the same rolling-window implementation with a separate access bucket (proposed 5/min per credential); disclose this active limit. Public assumptions are rendered by Jinja2 from safe validated settings, not a settings endpoint; include fixed reservation cost/no refunds and the actual assigned allowance after authentication. No sensitive configuration in HTML or schema.

## Deadline and metrics
Start a monotonic deadline at request entry. Reserve time for DB finalization and validation; pass remaining deadline to provider and cap all local waits. On timeout retain the full fixed reservation; no refunds under any outcome. Configure reverse proxy/client timeout above app limit. Cancellation cannot guarantee provider cancellation or no billing.

M3 must keep SQLite off the HTTP event loop and enforce the ingress deadline through response delivery. A committed validated answer records the audit outcome. A separate response outcome records timeouts and whether the application attempted delivery. See [M2B.1 deadline and audit behavior](DEVELOPMENT.md#deadline-audit-and-response-delivery-m01).

No metrics API or owner web session. Inspect aggregate operational information offline from structured events and SQLite records; distinguish estimates from permanently committed cost.

## Correlation and auditing
Every response includes a server-generated request ID where application handling is possible, also in X-Request-ID. Log structured stage events with request ID, pseudonymous credential ID if authenticated, timestamps, elapsed time, outcome, usage and cost metadata. Store sanitized accepted question and final validated answer separately from logs; rejected payloads (including privacy-blocked questions) and raw provider output are never stored. For privacy restrictions emit privacy_request_blocked with request_id, credential_id, status, duration, llm_called=false and cost_usd=0; no matched text, raw question, audit transcript or attempt. Audit errors are controlled 503, with fixed reservation accounting maintained. No transcript API in MVP; owner reviews offline.

## Contract tests
Test browser/API parity, exact schema, 401/403, 500 vs 501 characters (including Polish/Unicode), invalid JSON/extra fields/URLs/code, legitimate C++ and method names, timeout, all quota errors, sanitized error responses and scope isolation. Verify sixth admitted request is rejected and concurrent last-call reservations cannot both pass. Test AC-25–28 including backend-only privacy status, zero provider calls and unchanged lifetime/global counters, no raw blocked payload, approved professional profile links, output disclosure rejection and recovery channel separation.

## M3 HTTP implementation

M3 established the six routes in the endpoint table. M4 implements the Polish browser chat at `/` and adds only two fixed package-asset routes.

Chat first requires exactly one syntactically valid bearer Authorization header. Media type, identity content encoding, declared length and actual streamed bytes are checked next. The app accepts `application/json` with an optional UTF-8 charset. The default byte limit is 16,384, including JSON syntax and whitespace, and it applies with or without Content-Length. Even a small declared length cannot bypass the actual byte limit. A malformed length or an in-limit length mismatch returns `invalid_question` without admission. SQLite authenticates the extracted token and admits it to the rolling chat bucket before validation of JSON and the normalized question. Missing or malformed credentials therefore win over transport errors, while transport errors win over expiry or revocation of a well-formed credential. Only rate-admitted input undergoes semantic validation.

Every valid chat status returns HTTP 200. Answered and partially answered responses contain trusted evidence labels. The unknown, out-of-scope and backend privacy statuses have empty evidence. Chat responses omit quotations, model prompts and accounting identifiers. `GET /v1/access` uses its independent admission bucket and returns UTC expiry and effective per-credential allowance, including zero remaining when exhausted. The summary creates no provider reservation or question audit. `GET /v1/health` returns only `{"status":"ok"}` when the offline app and ledger are available during a short read-only check, including when billing is stopped or evaluation is closed. Essential storage unavailability returns a controlled 503.

The error object permits one optional `recovery_action` field. Expired and exhausted credentials get `request_new_token` with existing recruitment correspondence as the recovery channel. Invalid or revoked credentials get identical generic recovery guidance. Rolling rate limits return `retry_later` and Retry-After in seconds. Global call and cost limits return `contact_owner`. Unrecognized internal errors become `service_unavailable`. Router misses use `not_found` (404), and unsupported methods use `method_not_allowed` (405) with Allow. A 401 always includes `WWW-Authenticate: Bearer`. Correlated JSON bodies and X-Request-ID use the same server UUID. Requests that disconnect before delivery may yield no response.

OpenAPI describes the exact strict ChatQuestion schema even though the route reads bounded bytes and lets the agent validate after admission. The published response schemas cover chat statuses, evidence, expiry and recovery metadata. The docs UI authorization is nonpersistent. The [local startup and curl examples](DEVELOPMENT.md#m3-local-rest-api) exercise the API without paid execution.


## M4 browser client

The browser uses the existing Access and Chat contracts. Verification and refresh are explicit requests to `GET /v1/access`. The client displays the assigned limit, expiry in Polish local time and the exact remaining allowance from the last successful access response. A chat attempt marks that snapshot as potentially outdated. A refresh obtains a new snapshot without making a provider call.

The client uses a bearer header and same-origin fetch requests that omit cookies, avoid caching and refuse redirects. An HTTP 401 clears active access. Attempted chat requests contain one `message`. The character counter uses Unicode code points and leaves semantic validation to the backend. A separate countdown applies to each endpoint only for a valid rolling rate-limit response with a valid Retry-After value. A countdown never sends a request. The browser displays a request ID when the UUID in the body matches X-Request-ID.

Exhausted provider allowance is advisory in the browser. The Chat endpoint still makes the privacy decision before attempting a reservation. The page labels chat and access request IDs separately and uses the latest operation's verified ID in the recovery message. If a chat request times out, is cancelled, or loses its connection, its attempt may have already been reserved. The reviewer can refresh the access snapshot explicitly. Sending the question again starts a new request.

The root page links to `/static/styles.css` and `/static/chat.js`. They are the only new routes and are omitted from OpenAPI. See [the M4 browser behavior and verification](DEVELOPMENT.md#m4-polish-recruitment-chat).

## M6A paid release

The existing REST contract applies in paid mode. The service requires a
migrated ledger, single-use owner authorization and the configured Caddy
socket peer and public hostname. Client forwarding headers confer no trust.
Use the bearer credential supplied through recruitment correspondence.
The Polish documentation describes credential use, response limitations and
the applicable processing and retention notices across modes. Accounting,
provider billing and profile revision details stay in the owner documentation. Readiness does not dispatch
to Gemini or assert billing availability. [M6A release procedure](M6A_RELEASE.md)
