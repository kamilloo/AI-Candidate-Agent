# Local development

The M6A owner-approved operational reservation policy supersedes the earlier
paid billing gate for this release. Historical milestone notes below describe
the behavior at the time. See [the M6A release runbook](M6A_RELEASE.md) for
the active policy, paid startup requirements and deployment steps.

## M0 baseline and M1 scope

M0 was approved and merged through PR #1 at `065ce80067a0df2e283f987876e0a812ad4e36f3`. Dependency installation, `pip check`, package build and offline smoke verification passed during that review. The M0 suite was rerun from a local export of that commit, with 29 passed and zero skipped.

M1 adds offline credentials and token administration, strict question validation and privacy screening, SQLite rate limits and permanent reservations, protected audit and structured events. The approved requirements v1.4, designs v0.4 and plan v0.3 remain authoritative. Production startup and paid calls are disabled through M1.

## Setup and verification

Use Python 3.12 or 3.13 with SQLite 3.37 or later for strict tables. M1 verification used Python 3.13.18 and SQLite 3.54.1. Initialization and startup explicitly reject older SQLite runtimes.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[test]'
python -m pytest -q -rs
python -m pip check
python -m pip wheel --no-deps . --wheel-dir dist
```

All ordinary tests use synthetic data and the fake provider. Keep the real CV, approved private profile, database and secrets outside Git. Settings use the `ACA_` prefix. Local dotenv files are opt-in through `load_settings(env_file=Path('.env'))`. Process environment variables take precedence.

M1 verification built the source distribution and wheel with the cached build dependencies, installed the wheel in a temporary directory, read the packaged `schema.sql` through `importlib.resources`, and initialized and reopened a disposable ledger from that installed package. `pip check` reported no broken requirements.

The full M0 + M1 suite passed with 127 tests, zero failures, and zero skipped. It reported one upstream Starlette/AnyIO `BlockingPortal` deprecation warning. The sandboxed M0 TestClient case stalled, and the complete suite passed with the sandbox lifted. An initial focused M1 run exposed two defects, a missed Polish inflection and a CLI test that parsed an earlier log event as command output. Both were corrected before the final run.

M1.1 verification passed 159 tests, 32 more than M1, with zero failures and zero skipped. The same upstream deprecation warning remains. Dependency check, wheel and source builds, and installed-schema checks passed. The installed wheel initialized all five STRICT tables on SQLite 3.54.1. A separate fresh-process smoke check confirmed that a marker blocked reservations after a SQLite stop-write failure and that owner recovery persisted the stop without changing accounting.

The closure fields change the pre-release ledger schema. Startup rejects the older M1 schema. Use the corrected schema for a new disposable test ledger. Preserve any existing ledger and obtain an approved preservation plan before using it with this version.

| Implementation-plan acceptance criteria | M1 component verification |
|---|---|
| AC-03/04, AC-12 | Credential validity and scope, revocation between admission and reservation, independent rolling windows and lifetime exhaustion (SEC-01/02/05/07/10). |
| AC-13/14/15 | Synthetic call and cost ceilings, one winning concurrent reservation at each final boundary, atomic rollback, persistent accounting, stop and finalization outcomes (COST-01/02/05–08). The actual provider deadline and verified billable bounds remain later gates. |
| AC-16 | Schema, normalization and byte and character limits, recognizable input rejection and allowed technical identifiers (SEC-08, DATA-07). Streaming body enforcement and HTTP errors belong to M3. |
| AC-17 | Safe error finalization accepts a controlled outcome and stores no raw output. Actual provider schema, evidence validation and safe browser rendering remain later gates (SEC-11). |
| AC-21/22 | Metadata-only operational logs, hashed credentials, audit correlation, retention and purge (PRIV-05/06, OBS-01–06). Credential transfer, HTTPS, browser handling and deployed access controls remain later gates (SEC-06/09). |
| AC-25/26 | Fixed backend privacy refusal, unchanged provider budgets, no transcript or attempt, and allowed professional questions (PRIV-08–12). Full HTTP and live acceptance remain later gates. |

See the M2B verification below for the implemented prompt and provider controls. The original demonstration examples require the M3/M4 interfaces and are scheduled for M5 regression testing.

## M2A knowledge profile validation

`load_profile(settings.profile_path)` validates local development fixtures. The existing `data/candidate.example.yaml` contains two fictional records and is suitable for offline tests. `load_approved_profile(settings.profile_path)` verifies the same bytes it later parses against the code-pinned approved YAML fingerprint, then checks the exact CV source URL, original CV fingerprint, and 39 approved ID/category pairs. Both paths strictly require version `0.3` and language `pl`. The YAML fingerprint identifies the reviewed mapping and the CV fingerprint identifies the source document. The loader never fetches a source URL or reads the original CV.

The defensive limits are 64 KiB, 100 records, 32 characters per ID, 1,000 per evidence text, 200 per source label, and 20,000 total evidence characters. These limits accommodate the owner-reported artifact and are separate from M2B billable-token bounds. The loader accepts UTF-8 regular files, rejects duplicate mapping keys and evidence IDs, and excludes aliases, anchors, explicit tags, and deep nesting. Pydantic rejects extra fields and incompatible types. Ordered records and their source labels retain the parsed evidence text exactly. An omitted experience classification remains unspecified.

### Verify the approved private artifact offline

In the existing Python environment, set `ACA_PROFILE_PATH` to the private YAML on its read-only mount. Run the following in a protected owner terminal with the application settings available. The invocation loads only the profile and prints four fields on success. A failure exits nonzero with a controlled diagnostic.

```sh
ACA_PROFILE_PATH='/private/path/to/candidate.yaml' python - <<'PYPROFILE'
import json

from candidate_agent.agent import ProfileError, load_approved_profile
from candidate_agent.config import ConfigurationError, load_settings

try:
    profile = load_approved_profile(load_settings().profile_path)
except (ConfigurationError, ProfileError) as error:
    raise SystemExit(str(error)) from None

print(json.dumps({
    "profile_version": profile.profile_version,
    "language": profile.language,
    "record_count": len(profile.records),
    "approved_fingerprint_match": True,
}))
PYPROFILE
```

The expected result is version `0.3`, language `pl`, record count `39`, and approved fingerprint match `true`. The owner independently checked both fingerprints and the record inventory. The actual loader smoke test against the private file remains outstanding. The ordinary suite uses fictional data, including a test-only approval snapshot.

### M2A verification and traceability

The full M0 through M2A suite passed 211 tests, 52 more than the merged M1.1 baseline, with zero failed or skipped. The existing upstream Starlette/AnyIO `BlockingPortal` deprecation warning remains. Dependency check and offline source and wheel builds passed. The installed wheel loaded the fictional fixture and rejected it under the real approval check.

| Requirements | M2A component coverage |
|---|---|
| DATA-01–10 | Pin the approved mapping and provenance, bound and identify records, retain explicit experience classification, preserve evidence and unknowns, and keep the private artifact outside Git on the read-only deployment mount. M1 retains question input validation. |
| FR-03–09/13 | Provide ordered CV evidence, exact text, approved source labels and ID lookup for M2B grounding and answer behavior. |
| PRIV-01–04/08/11 | Preserve the owner-approved privacy-filtered mapping byte for byte, with safe loader errors and no evidence logging, automatic rewriting or inference from professional locations. |
| AC-21/27 | Synthetic tests exercise malformed and unapproved profile rejection, provenance and safe errors. Private-artifact loading, provider context, and end-to-end grounding and privacy remain release checks. |

Production startup and paid calls remain disabled. M2B implements prompt and provider-output validation and exact quotation checks. Verified complete billable-token bounds remain a release gate. Deployment must verify the read-only mount and execute the owner check against the actual private artifact.

## Offline owner CLI

For a disposable local ledger, set an explicit **synthetic** reservation amount. The following amount has no connection to provider pricing.

```sh
umask 077
mkdir -p private
export ACA_DATABASE_PATH=private/m1-dev.db
export ACA_FIXED_COST_MICROUSD=50000
python -m candidate_agent.ops init-db
python -m candidate_agent.ops create-token --valid-days 7 --max-calls 50
python -m candidate_agent.ops list-tokens
python -m candidate_agent.ops revoke-token --id '<credential-uuid>'
python -m candidate_agent.ops purge-audit --evaluation-closed-at '<actual-UTC-ISO8601-timestamp>'
```

Run the commands from a protected owner terminal. `create-token` prints the bearer once. Transfer it using a separately authenticated secure channel and keep the output out of saved terminal logs. Listings show metadata only. Initialization fails if the database path exists. The schema, limits, and cost are fixed for the ledger. Open the database for offline inspection using `sqlite3 -readonly "$ACA_DATABASE_PATH"`. Keep the parent directory and all SQLite files owner-protected on a durable local volume.

Run `purge-audit` at evaluation closure with the actual UTC timestamp, then again by the recorded deadline. The first successful closure transaction blocks authenticated chat, access-status admissions, reservations, and new token issuance. Closure and its deadline live in the budget row and survive transcript deletion. A later invocation can shorten the deadline and cannot extend it or reopen the evaluation. If cleanup fails after closure, fix the storage issue and rerun the same command with the actual closure timestamp. Include controlled backups in the same deadline. SQLite row deletion can leave old pages, WAL content or backups. Use encrypted storage and an appropriate disposal policy. Credentials, attempt rows and committed accounting survive transcript removal.

## Storage and service boundaries

- `Storage.prepare_chat` is the only supported pre-provider entry point. It authenticates and admits the request, validates the body, screens privacy, sanitizes the question, then commits the reservation and pending audit. Only a returned `PreparedChat` permits dispatch. Chat and access status have independent rolling buckets of up to five admissions per 60 seconds per credential. The access-status limit is an engineering constraint.
- Refusal tests verify the admitted rate event and safe operational metadata, with no attempt, transcript or usage. M2B verifies provider invocation through the application service. HTTP integration remains M3.
- Successful audit finalization accepts only output from the M2B evidence and privacy validation pipeline. The caller must wait for finalization to commit before delivering success. M2B tests verify that rejected provider payloads never reach successful finalization. A failed write preserves the reservation. Pending attempts remain consumed across restart.
- Privacy screening, input rejection and audit redaction are best effort. M3 owns HTTP body streaming, deadline integration, error mapping and request correlation on controlled errors. The M0 review also flagged framework and server access-log hygiene for M3. Verify that access and error logs omit credentials, query strings and payloads.

## Billing-stop recovery

A detected bound violation marks the ledger stopped in all current-process storage instances, creates and syncs an empty `<ledger>.billing-stop` marker beside the database, and attempts to persist the SQLite stop flag. Either durable record blocks new reservations across restart. Keep the marker and SQLite files together on the protected local volume. A failed write to both durable locations leaves only the in-process block. Before paid mode can be enabled in a later milestone, the worker must fail closed on that error, and any paid restart must require explicit owner reauthorization. The dispatch integration must honor the stop for work already prepared and cancel outstanding work where possible. Paid startup and calls remain disabled through M2B.

For owner recovery, keep the service offline, restore database and directory writability, and record the stop against the original ledger using its existing private settings.

```sh
python - <<'PYRECOVERY'
from candidate_agent.config import load_settings
from candidate_agent.storage import Storage

Storage(load_settings()).stop_for_bound_violation()
PYRECOVERY
sqlite3 -readonly "$ACA_DATABASE_PATH" 'SELECT stopped FROM budget WHERE id=1;'
```

A successful query returns `1`. Recovery records the stop for inspection and preserves every reservation. Keep the marker and ledger intact. Any future paid reactivation requires separate approval and a verified billing bound.

## Owner-verified VPS preflight

The existing host runs Ubuntu 22.04 LTS with Python 3.10.12, one vCPU, 971 MiB RAM (approximately 476 MiB available at inspection), and 11 GB available disk space. Docker 29.8.2 and Docker Compose v5.6.0 are installed. Caddy runs in Docker and publishes ports 80 and 443.

The candidate agent should join an appropriate shared proxy network without publishing a host port. Keep the Portfolio and Vouchers services unaffected. The actual proxy network name, runtime resource consumption, persistent storage permissions, DNS and TLS remain pending. A Python 3.12 slim image, one Uvicorn worker, 256 MiB memory limit and 0.5 CPU limit remain proposed pending runtime verification.

Before deployment, verify durable local storage, private read-only YAML and secret injection, outbound provider HTTPS, Cloudflare DNS and validated origin TLS, and proxy timeouts above the 60-second app deadline. Follow the operational runbook in `IMPLEMENTATION_PLAN.md` during M6.

## M2B candidate agent and provider adapter

`CandidateAgent.chat` uses `Storage.prepare_chat` for authentication, rolling rate admission, question normalization, deterministic privacy screening and the atomic reservation and pending audit. M2B follows the requested post-reservation prompt construction order. The earlier architecture lifecycle placed prompt construction before reservation. Prompt construction failures now consume the committed reservation and finalize a controlled failure when the audit is writable. The dispatch claim uses the pending attempt's existing `elapsed_ms` field, so the existing ledger schema stays compatible. A committed claim cannot be reused after a crash. Finalization replaces the field with the elapsed time measured before the audit write. The service uses a monotonic deadline capped at 60 seconds and sets aside up to two seconds for validation and finalization. M3 owns the ingress deadline and streaming body limit. A completed audit is required for delivery.

The selected offline integration is the Gemini Developer API, `gemini-3.1-flash-lite`, and `Client.aio.models.generate_content` from `google-genai==3.7.0`. It sends one non-streaming `POST /v1beta/models/gemini-3.1-flash-lite:generateContent`. It requests one candidate, Standard service, 1,000 output tokens, minimal thinking and JSON structured output. It sends no thinking summaries, tools, cached-content reference or continuation data. The SDK's `automatic_function_calling.disable=True` is client-side. `HttpRetryOptions(attempts=1)` counts the initial HTTP request. The transport disables redirects and has a timeout bounded by the remaining processing time. Version 3.7.0 emits `thinking_level` and `include_thoughts` inside the JSON `thinkingConfig` object. The mocked request asserts these wire names. [Model](https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-lite), [generateContent reference](https://ai.google.dev/api/generate-content), [SDK documentation](https://googleapis.github.io/python-genai/).

`GeminiProvider` requires an injected HTTPX `MockTransport` and uses an explicit synthetic key. Ambient Google API keys and provider selection are ignored. `Settings` and the application operation reject paid or production execution. Any future live adapter must obtain the profile directly through `load_approved_profile()` during validated startup and obtain the restricted key from the private `Settings.provider_api_key` field. The private file loader smoke test remains outstanding.

### Prompt and response contract

The Polish system instruction is separate from the user content. The user content contains two JSON text parts, one with the complete ordered evidence inventory and one with the sanitized question. Evidence includes IDs, categories, text and applicable experience classification. Source labels and CV provenance metadata stay server-side. The conservative UTF-8/JSON preflight includes system text, evidence serialization, the bounded 500-character question and the response schema. The offline transport also checks the actual SDK body against 64 KiB before handing it to the mock. An oversized request fails as a whole with a retained reservation.

Model output is a strict object with `status` and `claims`. The latter accepts up to three claims, each with a nonblank `text` of up to 240 characters, `evidence_id` of up to 32 characters and exact `quote` of up to 200 characters. The raw structured JSON limit is 8 KiB. The SDK response must contain one candidate and one complete text part. An opaque thought signature on that part is discarded. Only `answered` and `partially_answered` can carry claims, and both require at least one. Unknown and out-of-scope use fixed Polish responses. Partial answers append the fixed unknown sentence to the supported claims. The server verifies exact contiguous quotations, checks the claim and assembled text for recognizable private details and links, and deduplicates evidence in first-use order using labels from the verified records. Approved GitHub and LinkedIn links can appear as plain text when supported by the cited record. Validation rejects malformed JSON, duplicate keys, unexpected properties, truncated results and tool calls. [Structured output schema support](https://ai.google.dev/gemini-api/docs/structured-output).

Exact quotes establish provenance. Related quotes can still accompany unsupported paraphrases, and deterministic privacy rules can miss disclosures or reject legitimate text. Synthetic tests verify policy placement, status handling and deterministic checks. Actual false-premise answers, commercial-usage distinctions, unsupported skill inferences and prompt-injection behavior require human-reviewed live evaluation. M5 also verifies the application title and the absence of an unauthenticated admin route for the two assignment examples.

### Billing verification and remaining bound

Official documents reviewed **2026-12-05**. Google lists the stable identifier `gemini-3.1-flash-lite`, 1,048,576 input and 65,536 output model limits, structured output and minimal thinking. The Standard text rates are USD 0.25 per million input tokens and USD 1.50 per million output tokens including thinking. [Model and limits](https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-lite), [Standard pricing](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.1-flash-lite), [thinking levels](https://ai.google.dev/gemini-api/docs/thinking).

| Check | Finding |
|---|---|
| Full billable input, evidence serialization, worst-case question, schema and provider framing | The byte bound covers the complete application request. A contractual bound of 16,384 billable input tokens, including provider-side framing and exact schema treatment, remains unverified. Neither a characters-per-token ratio nor the model context limit establishes the proposed application ceiling. |
| Local counting | The installed 3.7.0 source maps the exact model to the Gemma 4 tokenizer family and fetches a Hugging Face tokenizer. The experimental `LocalTokenizer` uses optional dependencies and only counts text and supported SDK schema objects. Its implementation provides no guarantee matching the billable framing and JSON-schema treatment of this Developer API request. No tokenizer was downloaded or added. |
| Remote counting | The billing FAQ describes token counting as nonbillable and outside inference quota. REST `countTokens` accepts a nested generation request, and the token guide includes system instructions in input accounting. The official references reviewed do not guarantee schema and provider framing coverage for this exact request. Calling it would send question and CV evidence to Google and introduce an additional provider contact. A runtime pre-reservation count would violate the approved pipeline. Any separate validation would require owner approval and a compatible accounting and privacy decision. The adapter makes no count request. |
| Visible plus thinking | The REST API reports candidate and thought counts separately. The current `generateContent` thinking guide describes `max_output_tokens` as a combined output and thinking cutoff. The documented parameter is stronger evidence than the Interactions-only reference used in the initial M2B review. The effective cap and billing treatment for the exact non-streaming SDK request, model, account and interrupted calls remain release gates. Minimal thinking can still consume tokens. |
| Charges and interruptions | The wire request omits tools, explicit caches, media, streaming and continuations. The FAQ lists no token charge for HTTP 4xx/5xx and certain blocked results, input charges for a unary SAFETY finish, and distinguishes MAX_TOKENS from nonstandard finishes. A client timeout or disconnection cannot establish the provider's final outcome or billable amount. Retain the full reservation throughout, including rejected or truncated output and loss of usage metadata. |
| Cost and estimation | Hypothetical 16,384 input and 1,000 combined output tokens would cost `ceil((16384 + 6 × 1000) / 4) = 5,596` micro-USD, or USD 0.5596 for 100 attempts, assuming no additional charges. This figure is conditional and must not initialize a paid ledger. Report measured input and combined output when available, using validated numeric counts and checking their consistency. Incomplete usage leaves the cost unknown. Estimates use undiscounted Standard text rates and never change committed reservations. Unexpected tool usage or an observed bound violation trips the stop. |

Billing and token references. [Token guide](https://ai.google.dev/gemini-api/docs/tokens), [countTokens REST reference](https://ai.google.dev/api/tokens), [generateContent usage and limits](https://ai.google.dev/api/generate-content), [Interactions output limit](https://ai.google.dev/gemini-api/docs/thinking#token-limits), [billing FAQ](https://ai.google.dev/gemini-api/docs/billing#am-i-charged-for-failed-requests).

A minimal release decision needs provider confirmation or an equivalent enforceable upper bound for complete billable input, visible plus thinking output, and a single request's charges in completed and interrupted cases. Reconfirm exact account/model/tier access. If the confirmation applies to Interactions only, review that endpoint's complete billing and privacy contract before replacing the adapter. Keep the existing M2B execution gate closed until a verified positive fixed amount matches the initialized ledger.

### Paid data handling and restart authorization

Google requires Paid Services when API clients are made available in the EEA, Switzerland or the United Kingdom. Poland is in the EEA. An eventual release requires an owner-approved dedicated restricted Gemini project with an active billing account. Under the paid terms Google processes prompts and responses under its data processing addendum and does not use them to improve its products. Google may log submitted prompts, context and responses for policy enforcement, security and required disclosures. Its abuse-monitoring policy specifies 55 days. The application's seven-day deletion deadline after evaluation closes applies to application-controlled transcripts and backups. Google documents delayed billing data and around ten minutes of potential project-cap overage. Prepaid balances and provider caps are supplementary controls alongside SQLite. [Gemini API terms](https://ai.google.dev/gemini-api/terms), [abuse monitoring](https://ai.google.dev/gemini-api/docs/usage-policies), [billing and spend caps](https://ai.google.dev/gemini-api/docs/billing#spend-caps).

The process-wide stop, SQLite flag and synced marker all participate in stop enforcement. The service rechecks the stop immediately before provider entry, including previously prepared requests. On violation it requests cancellation of outstanding provider tasks in the service instance. Provider work or billing may continue after cancellation. Dual persistence failure emits a safe `durable_stop_failed` event and leaves that ledger dispatch-blocked in the current process. The independent settings/adapter gate prevents paid start even in a fresh process with the paid toggle set.

Before enabling paid startup, the deployment contract requires a fresh, single-use authorization from the owner for each worker start. The owner inspects the original ledger and any stop report before granting it. The launch mechanism must consume that authorization before making the key or outbound execution available, bind it to the ledger and approved model/bound, and leave no reusable authorization after exit or container recreation. A paid worker must go out of service on dual persistence failure. The supervisor must not auto-restart it into paid mode. An owner-approved Compose change must disable paid auto-restarts or ensure every unattended restart starts without paid authorization. Integration tests must demonstrate manual authorization, consumed authorization, worker termination on dual-write failure and a fresh unattended restart denied even with a paid toggle and intact ledger. The M2B fresh-process test verifies the closed gate; the deployment mechanism and its tests remain required before release.

### Verification and traceability

The public GitHub `main` ref advertised `5dcec91be334183086ff77dd6e4946e65c806dfd`. Its clean isolated clone matched the working checkout's pre-change tree `fa560f3e2fbb70e51a2156a8faf729f396b8e2a1`. The local checkout remained on `m2a-profile-validation` with unrelated IDE files present. Verification used Linux, Python 3.13.18, SQLite 3.54.1, the pinned dependencies from `pyproject.toml`, and disposable synthetic ledgers. Dependency consistency passed. The baseline `python -m pytest -q -rs` reproduced 211 passes and one upstream Starlette/AnyIO warning. The sandboxed baseline stalled at the known TestClient case. The completed baseline run used the same isolated environment outside the sandbox.

The M2B full suite passed **336 tests**, with zero failures, zero skips and the same upstream warning. The 22 SDK transport tests covered seven one-request outcomes (success, HTTP 400, 429, 503, and 307, connect failure, and read timeout), invalid envelopes without continuation, and refusal of a live transport or expired dispatch. Initial focused runs exposed test expectations for the existing `rate_limited` code and the SDK's nested snake-case thinking fields. Both expectations were corrected against the observed contracts. The source and wheel built successfully, and a wheel smoke test initialized the packaged SQLite schema and completed one fake-provider chat. No live Gemini calls were made.

| Trace | Component verification |
|---|---|
| FR-03–09/13/15, REL-01/02/06/07, DATA-01–06/08–10, AC-05–08/17/27 | Polish CV-only prompt, approved profile loader boundary, strict status/claims, quote provenance, fixed fallbacks, first-use labels and synthetic fact, false-premise and technology cases. Semantic and private-artifact acceptance remain release gates. |
| REL-03–05/08, DATA-07, COST-03–05, AC-15 | Real storage admission and permanent reservations, prompt/wire size controls, deadline and cancellation, billed-usage estimate and stop validation, one HTTP attempt through SDK mock transport, and committed audit required for delivery. Verified complete billing, M3 ingress deadline and HTTP error mapping remain open. |
| SEC-03/04/11/12, PRIV-08/11, AC-09–11/17/28 | Separate instruction channel and data, no tool or key exposure to model, deterministic output privacy rejection and approved link handling. Browser rendering and recovery, assignment-level HTTP regressions and independent live evaluation are pending. |

Release gates include actual approved private-profile loading, dedicated restricted paid project and exact account availability, complete billing bound and matching SQLite ledger, approved paid restart authorization, M3 HTTP deadline/body limits and safe framework/server logging, M5 end-to-end acceptance, M6 infrastructure verification, and explicit owner authorization for live calls. The six planned live evaluations and any deployed smoke calls share the original ceiling unless the owner approves a separate budget.


## M2B.1 hardening

### Output privacy (H01)

The deterministic output check now recognizes common Polish and English declarations of marital status, parenthood, family relationships, birthplace and registered or current residence. Synthetic tests exercise each category through the application service and audit path. The validator checks each claim and the assembled answer. Employment and education locations, company addresses and years of professional experience remain permitted. Rejected answers produce a controlled error with no answer body in the audit. Detection remains best effort.

### Usage conflicts (H02)

Consistent complete counts can produce an estimate. Missing or incomplete usage stays unknown where it cannot be derived from consistent available fields. Malformed counts invalidate the provider response. Contradictions between independently usable counts also activate the billing stop even when both interpretations fit the configured limits. This quarantine is exercised offline and is required for any eventual paid mode. An independent bound violation takes precedence over metadata validity, including when a valid total minus prompt and tool tokens implies output above the configured ceiling. For 100 prompt tokens, one candidate token, zero thinking tokens and a total of 10,000, the conflicting total implies 9,900 output tokens against the proposed limit of 1,000. The attempt records a bound violation. The independently bounded input count is retained, and the reported total, reported combined output and potential output enter safe structured diagnostics. Output and cost estimates stay unknown. The reservation stays permanently committed. [GenerateContent usage fields](https://ai.google.dev/api/generate-content#v1beta.GenerateContentResponse).

### Deadline, audit and response delivery (M01)

SQLite is synchronous in the M2B.1 service. Each connection has a busy timeout capped at one second per SQLite lock wait. The service checks a monotonic deadline at provider entry, before writing a successful audit answer and before returning it. A storage availability failure observed after the deadline is returned as a timeout. If the audit transaction reaches its write checkpoint after the deadline, it records a timeout with no answer. If the write starts before the deadline and commit finishes late, the verified answer may remain in a committed success audit. That audit records validation and persistence. The service withholds the answer and emits `answer_withheld`. If finalization cannot commit, the attempt remains pending and its reservation stays consumed. Tests exercise actual SQLite lock contention and controlled delays on both sides of the audit write checkpoint.

The service cannot preempt synchronous SQLite calls or guarantee a hard response time. M3 must run blocking database work away from the HTTP event loop, budget busy waits from one ingress deadline, and enforce the remaining deadline through response serialization and delivery. A timed-out caller must never receive late success. Cancellation while a worker is in a database operation may still permit its transaction to commit. M3 must preserve mandatory atomicity, reservations and audit, and track HTTP response outcome separately from audit outcome.

### SDK and REST compatibility (M02)

Documentation reviewed **2026-12-05**. The official Developer API REST reference lists `thinkingConfig.thinkingLevel` and `thinkingConfig.includeThoughts`. SDK 3.7.0 emits `thinkingConfig.thinking_level` and `thinkingConfig.include_thoughts` in the captured request. The ProtoJSON format accepts original proto field names alongside their JSON names. Google's public v1beta proto exposes `include_thoughts`. The available proto does not establish `thinking_level` for the deployed model. Based on the REST reference and the serializer alone, acceptance of the exact mixed-case request by the deployed endpoint remains unconfirmed. The mock still asserts the SDK's actual bytes. [GenerateContent REST reference](https://ai.google.dev/api/generate-content), [GenerateContent thinking guide](https://ai.google.dev/gemini-api/docs/generate-content/thinking), [public v1beta proto](https://github.com/googleapis/googleapis/blob/master/google/ai/generativelanguage/v1beta/generative_service.proto), [ProtoJSON field names](https://protobuf.dev/programming-guides/json/#field-names-as-json-keys).

For structured output, the captured request includes the full Pydantic-generated `responseJsonSchema` with `application/json`. The public proto documents `$defs`, a standalone `$ref`, `type`, `title`, `enum`, `items`, `maxItems`, `properties`, `required` and `additionalProperties`. Google documents stripping `minLength` and `maxLength` during normalization. The application still enforces those limits and status/claim combinations. Actual acceptance of the complete schema and configuration by the selected endpoint remains a release gate. No live request was made. [Response JSON schema contract](https://github.com/googleapis/googleapis/blob/master/google/ai/generativelanguage/v1beta/generative_service.proto), [structured output limitations](https://ai.google.dev/gemini-api/docs/structured-output#limitations).

### M2B.1 verification and release state

Reproduced 336 passing tests at the reviewed commit `bd0faf88f45f1629681ee10264149807aa14336d`. The final `python -m pytest -q -rs` run passed **375 tests**, 39 more than the baseline, with zero failures and zero skips. The existing Starlette/AnyIO deprecation warning remains. All 22 mocked SDK transport cases still execute. Dependency consistency passed for all 45 installed packages. The source distribution and wheel built offline from the project manifest. Tests ran on Python 3.13.18 and SQLite 3.54.1 with synthetic records. The first focused run used a cross-claim example that the existing privacy rule already rejected in isolation. The final regression uses fragments that each pass on their own and are rejected when assembled.

Paid execution and production startup remain disabled. The private-profile smoke test, exact account and model availability, complete defensible input and combined output billing bounds, matching approved SQLite reservation, paid restart authorization and dual persistence failure recovery, M3 HTTP deadline/body limits and logging, M5 grounding/security/functional evaluation, M6 infrastructure verification, and explicit owner approval for live calls remain release gates. Live compatibility of the SDK serialization and complete schema is also outstanding.

## M3 local REST API

### Startup and programmatic use

Use the repository root and an installed project environment. Create a disposable ledger and issue the synthetic review token offline. The fixed cost below is solely for offline accounting tests.

```sh
umask 077
export ACA_ENVIRONMENT=development
export ACA_PROVIDER=fake
export ACA_PAID_CALLS_ENABLED=false
export ACA_PROFILE_PATH="$PWD/data/candidate.example.yaml"
export ACA_DATABASE_PATH="$(mktemp -d)/agent.db"
export ACA_FIXED_COST_MICROUSD=50000
python -m candidate_agent.ops init-db
python -m candidate_agent.ops create-token --valid-days 7 --max-calls 50
python -m uvicorn candidate_agent.app:create_app --factory --host 127.0.0.1 --port 8000 \
  --workers 1 --no-access-log --no-proxy-headers --log-level warning --timeout-graceful-shutdown 5
```

In a second terminal assign the synthetic token without putting it into shell history. These requests use the loopback address and omit the credential from the URL.

```sh
read -rs REVIEWER_TOKEN
APP_URL=http://127.0.0.1:8000
curl -fsS --max-time 65 "$APP_URL/v1/chat" \
  -H "Authorization: Bearer $REVIEWER_TOKEN" -H 'Content-Type: application/json' \
  --data '{"message":"Czy kandydat zna Pythona?"}'
curl -fsS --max-time 65 "$APP_URL/v1/access" -H "Authorization: Bearer $REVIEWER_TOKEN"
curl -fsS --max-time 65 "$APP_URL/v1/health"
curl -fsS --max-time 65 "$APP_URL/openapi.json"
unset REVIEWER_TOKEN
```

The factory loads validated settings, validates the pre-existing ledger and loads the local profile during lifespan startup. One storage instance, worker and agent serve the lifespan. The fake provider is the default. Tests inject synthetic providers into the factory directly. Missing, invalid or inconsistent dependencies prevent startup. Shutdown stops new admissions, requests cancellation of outstanding endpoint work and gives database jobs a bounded drain window. Explicit offline initialization and token issuance remain owner operations. The [HTTP contract](API_DESIGN.md#m3-http-implementation) documents the routes, stream validation precedence, errors and recovery actions.

### SQLite, deadlines and delivery

The request context records one monotonic ingress deadline, bounded by the validated timeout of at most 60 seconds. It covers receiving the body, queueing, provider work, mandatory audit, serialization and the ASGI send attempt. SQLite connections are created and closed in their worker threads. Four normal jobs may be active with four additional jobs waiting. A full normal admission queue returns 503, and waiting past the ingress deadline returns 504. A separate single-worker lane protects mandatory billing-stop persistence under normal queue saturation. Its work comes only from already reserved attempts, with a ceiling of 100 jobs. Request IDs follow the copied async context into workers. Busy waits are capped by the remaining database-job budget and the configured maximum of one second per wait. Abandoned unfinished work retains its slot until the thread returns. Admission workers check the abandoned flag and remaining time before starting a transaction and before committing. A transaction already committing may still finish.

Provider execution stays on the application event loop. Dispatch claims stay atomic. The agent rechecks the persistent billing state in a worker and immediately checks the process latch again on the event loop before provider entry. On a violation it latches the stop and cancels peers before scheduling persistent writes. This protects work whose earlier SQLite check completed before the stop. Error audit writes get a separate bounded cleanup budget of one second. Critical stop work follows the [M3.1 persistence contract](#m31-critical-persistence-and-http-lifecycle). An audit commit already in progress may finish after timeout. A committed validated answer records the audit outcome and can coexist with a 504 or client disconnect. A cancelled request whose reservation is still being committed may leave a consumed pending attempt. These transactions cannot dispatch a provider on their own, and no committed reservation is refunded.

The ASGI boundary buffers one received message and the application's single start/body response. It handles disconnects and suppresses late success. If the deadline expires before starting a response, a short error-send window attempts a 504. If ASGI send has already started, the application cancels the send at the deadline and does not start a second response. Python cannot force interruption of a blocked SQLite syscall or of a server send that disregards cancellation. Application-side send completion does not confirm client receipt.

### Logs and response security

Use the documented `--no-access-log` flag. Startup also suppresses Uvicorn access and ordinary HTTPX, HTTPCore and Google SDK logs. The request boundary handles application exceptions before FastAPI or Uvicorn can log their raw tracebacks. Framework debug is disabled. Control and completion events contain IDs, counts, durations, safe outcome codes and the ASGI delivery state. They omit URLs, query strings, bearer data, request payloads and private exception details. Operational sink failures do not override a response or change mandatory SQLite audit gating.

All application responses use `Cache-Control: no-store`, `nosniff` and a restrictive policy. The public shell runs no scripts. Only the documentation page permits a nonce-bearing initializer, version-pinned Swagger UI assets with SHA-384 integrity checks from jsDelivr, same-origin API calls and inline Swagger styles. It needs browser access to those public assets. OpenAPI and programmatic access remain usable without the assets. The validator URL is disabled and Swagger authorization is nonpersistent. No session cookies, permissive CORS or debug routes are installed. [Swagger UI 5.31.0 release](https://github.com/swagger-api/swagger-ui/releases/tag/v5.31.0).

### Coverage and release gates

| Trace | M3 HTTP component coverage |
|---|---|
| FR-02/10–12, AC-02/03/04/16/18 | Bearer-only authentication, controlled transport and question validation, public OpenAPI and local integration. External reviewer access remains pending deployment. |
| FR-18, ACCESS-01/02, AC-12/13/14/23 | Credential expiry and quota recovery, independent access rate, rolling Retry-After, no retry header on permanent exhaustion, atomic concurrent final-slot admission and restart persistence. |
| OBS-01–06, PERF-02/04, AC-15/17/22 | Correlated ingress/worker/audit and ASGI outcomes, bounded reads and waits, deadline and cancellation handling, required audit gating and no late success. M4 owns pre-submission UI audit controls. |
| AC-19/21/25/28 | Removed route checks, logging and response secret checks, exact privacy refusal without a provider call or transcript, and provider output privacy validation. M4 owns browser rendering and visible recovery controls. |

The milestone request says evidence should be empty for all valid answer statuses. The same request and the approved API design require trusted evidence for answered and partially answered results. M3 follows that explicit distinction and preserves the component contract.

Production startup and paid calls remain disabled. Release still requires the actual private profile smoke test, account and model availability, complete defensible billable input and combined output bounds, real endpoint and SDK wire/schema compatibility, a matching approved ledger reservation, single-use paid restart authorization, dual persistence failure recovery, owner approval for paid execution, M4 browser privacy and audit controls, M5 grounding/security/functional evaluation and M6 infrastructure and external verification. The conditional 5,596 micro-USD figure remains illustrative.

### M3 verification results

The isolated public `main` baseline at `bd80ee28e3fe383c6a4d523618995e3f654b0367` reproduced 375 passing tests. Its tracked tree matched the local M2B branch before edits. The complete M3 suite passed **453 tests**, with zero failures and zero skips, including all 22 offline SDK transport cases. The suite retained the existing Starlette/AnyIO deprecation warning. The first HTTP-focused run expected two spaces in the bearer separator to be rejected by the parser. The regression now uses embedded whitespace in the credential itself and verifies controlled rejection.

Verification used Python 3.13.18, SQLite 3.54.1 and the pinned dependency environment. `python -m pip check` reported no broken requirements. The source distribution and wheel built offline. The initial isolated wheel install selected the host Python 3.10 and was rejected by the project's Python constraint. Installing with the supported Python 3.13 interpreter succeeded. An installed-wheel smoke test initialized a disposable ledger, issued a fixture token offline, launched Uvicorn on loopback and verified health, chat, access, OpenAPI and the docs route. It also checked request correlation, the consumed chat allowance and the absence of synthetic credentials, URLs and questions in the server logs. The full suite used no real profile or provider.


## M3.1 critical persistence and HTTP lifecycle

### Billing stop and shutdown

A detected violation or usage conflict immediately latches the ledger stop in the current process and cancels peer provider tasks. The agent submits stop and audit work synchronously to the dedicated lane before waiting for a response. The lane accepts at most 100 jobs and runs one at a time. Accepted work remains queued after the caller times out, disconnects or cancels. Its two-second SQLite budget starts inside the worker thread, after queueing. The worker attempts the synced marker and the SQLite stop flag before audit finalization. A late stop or failed audit write never changes the original reservation.

A full or closed lane reports `billing_stop_work/not_accepted`. Cancellation before the worker is dispatched reports `not_executed`. Cancellation after dispatch reports `completion_unconfirmed`. A worker exception reports `failed`. Storage reports marker write failure, SQLite stop write failure and dual durability failure separately. Those events contain safe correlation IDs and outcomes. If neither durable guard can be confirmed, the in-process latch remains closed and the owner must inspect and recover the original ledger before authorizing any future paid start.

Shutdown stops new HTTP work, requests cancellation of active endpoints and gives database work a bounded grace period. Unfinished endpoint work and normal database operations have separate pending counts. Each unfinished critical stop emits a correlated `shutdown_unfinished` event. Lifespan does not cancel accepted stop jobs or claim they completed. Python cannot force a synchronous SQLite transaction or filesystem call to end. Pending work may complete while the process remains running. A process exit can lose unexecuted in-memory work. A success audit that commits during the drain still records validation and persistence. It does not establish HTTP delivery. Every committed reservation remains charged to the ledger. Verify the durable stop and original ledger if shutdown reports unfinished work. The single-use paid restart gate and dual persistence failure recovery remain mandatory.

Operational diagnostics still depend on the configured logging sink. A sink exception is swallowed to avoid changing an HTTP response or masking a storage operation. There is no recursive logger or secondary output sink. The stop latch and mandatory SQLite audit rules are independent of operational logging.

### Owner changes at the dispatch boundary

The dispatch worker checks billing and closure state and looks up the reserved credential in the same SQLite read snapshot. Revocation, expiry, loss of scope or evaluation closure in that snapshot stops dispatch and preserves the reservation. An owner commit after the snapshot can race with an already authorized dispatch, even if the provider coroutine has not started yet. New admissions still authenticate and check closure on their own transactions. The process latch closes the in-process billing race after an offloaded read. It does not make administrative updates in another process atomic with provider entry.

For a closure that must prevent further provider starts, first take the application's ingress out of service or stop the service with graceful shutdown. Wait for active requests, audit writes and critical stop work to drain. If shutdown reports unfinished work, verify its outcome and the persisted stop state before proceeding. Record the actual evaluation close time and run the [offline audit closure and purge procedure](#offline-owner-cli) on the original ledger. Keep that ledger and its marker intact. If revocation must also exclude already authorized work, stop and drain before revoking. Cancellation cannot guarantee a provider has stopped work or billing on an earlier submission. Keep subsequent startup subject to the existing release gates.

### Swagger verification boundary

The installed-wheel HTTP smoke checks HTML delivery for `/docs`. Tests check the pinned Swagger UI version, SHA-384 integrity attributes, docs-only CSP, disabled persistent authorization and disabled external validation. Actual browser asset loading, CSP compatibility, browser integrity verification and an authenticated Swagger request remain M5 acceptance checks. No frontend build pipeline was added.

### M3.1 verification and release state

The isolated reviewed commit `0a3ed80bba9354286cf9db647ef7dba1d088d2d0` reproduced 453 passing tests. The final `python -m pytest -q -rs` run passed **463 tests**, ten more than the baseline, with zero failures, zero skips and the existing Starlette/AnyIO warning. All 22 mocked SDK transport cases remain covered. The first focused run exposed an incorrect argument in the synthetic revoke subprocess invocation. The corrected test uses `revoke-token --id` and verifies the owner process's exit status.

`pip check` passed. The source distribution and wheel built offline with Python 3.13.18. The installed-wheel smoke test used a disposable synthetic ledger and verified health, chat, access, OpenAPI and Swagger HTML over loopback. Both SHA-384 values matched the pinned asset bytes saved during M3 verification. Actual browser execution remains a separate M5 gate.

All M3 release gates remain in force. Paid execution and production startup remain disabled, and no real provider requests were made.

## M4 Polish recruitment chat

Start the local offline app and issue a synthetic reviewer token using [the M3 setup](#m3-local-rest-api). Open `http://127.0.0.1:8000/`, enter the token and select **Sprawdź dostęp**. The Polish interface includes a privacy and audit disclosure before the question editor, a responsive single-question form, the latest result and evidence, quota status, recovery and an expandable public assumptions panel. English is used for source and technical documentation.

### Runtime assumptions and assets

| Displayed information | Source |
|---|---|
| Polish language, question/body limits, server deadline, rates, default token lifetime and allowance, global ceilings and retention | Explicit allowlist from validated Settings. The browser receives the question limit, rolling-window length and effective deadline with a three-second response margin as scalar attributes. |
| Assigned allowance, remaining attempts and expiration | Last successful access response. Expiry is formatted in Poland's local time zone. The snapshot becomes potentially outdated when chat submission starts. Deliberate refresh has its own rate limit. |
| Fixed per-attempt amount | Validated SQLite startup ledger. The page labels this amount as a synthetic reservation for offline testing. |
| Serialized request and response bytes, structured JSON and claim bounds, generation setting | Agent constants and the claim schema. The separate SDK limits belong to the offline adapter under test. The generation setting is not a verified billable-token ceiling. |
| Current mode and intended model | Production startup and paid execution are gated. The interface describes a simulated provider and names the future model. The conditional 5,596 micro-USD calculation is never rendered as an approved cost. |

The template uses Jinja2 package loading with HTML autoescaping. Lifespan pre-renders the public HTML and reads the two fixed package assets. The three files are included in the source distribution and wheel and load independently of the working directory. Fixed CSS and JavaScript routes send complete response bodies through the M3 boundary. There is no directory mount or business endpoint. Root CSP permits only same-origin scripts, styles and connections in addition to the restrictive defaults. It allows neither inline nor evaluated chat scripts. Swagger retains its existing route-specific CSP, integrity values and authorization settings.

### Browser security and interaction

The password form has no named token field and uses a blocked native form action. A successful access check clears the original field. The active bearer remains in the JavaScript closure; requests omit cookies, reject redirects and use same-origin mode and no-store. Clearing access, a 401, a new page load and back-forward restoration invalidate the credential and clear sensitive UI state. A session generation and request-specific controller discard stale results. App code does not write tokens to persistent browser storage. Browser or password-manager persistence remains outside the application's control.

The editor counts Unicode code points and sends the current question only. It suppresses repeated submissions and supports aborting the current browser wait. An abort cannot guarantee that the server or provider stopped work or billing. Answers and evidence are inserted as text, including approved profile URLs. A privacy refusal retains the exact API message and explains the provider-attempt and rolling-rate distinction. Error copy is selected from known codes. Invalid responses and network errors get safe general messages. The request ID is visible only when the server's JSON UUID and response header agree. Copy actions use the Clipboard API with a selectable-text fallback. Recovery uses the existing recruitment correspondence and includes at most that UUID.

The notice distinguishes protected application transcripts from operational accounting and explains the effective deletion deadline for application storage and controlled backups. Offline requests are handled within the application. Provider-side data processing and retention must be reviewed and disclosed before any real activation.

### Requirement coverage and release limits

| Trace | M4 component coverage |
|---|---|
| FR-01/10/15/17, AC-01/17/25/26/28, SEC-11 | Polish browser form, authenticated REST requests, code-point counter, unchanged backend validation/privacy, text-only answers and evidence. |
| FR-18/19, UI-01, PERF-06, ACCESS-01/02, AC-20/24 | Runtime-derived presentation, quota snapshots, independent rate countdowns, recovery guidance and a copyable request ID. |
| OBS-05, AC-19/21/24 | Privacy and audit notice before submission, offline retention and owner access disclosure, no administrative route, no persistent application token storage or public profile data. |

All existing production gates remain required, including approved profile verification, exact account/model availability, complete billing bounds and compatible ledger, SDK wire/schema verification, single-use paid restart authorization, critical executor and dual persistence recovery, provider disclosure, actual Swagger browser execution, M5 acceptance, M6 external verification and explicit owner authorization. No production service or provider request is needed to verify the M4 interface.

### M4 verification results

The isolated public `main` baseline at `284b650c1136247f9a7f64957366d3c29460bf39` reproduced 463 passes. The final `python -m pytest -q -rs` run passed **469 tests**, six more than the baseline, with zero failures, zero skips and the existing Starlette/AnyIO warning. All 22 mocked SDK transport cases still execute. The earlier full run exposed a prompt preflight regression caused by caching a derived limit. The final code derives both enforcement and presentation from the same runtime cap, and the original reservation/finalization regression passes without changes.

Dependency consistency passed with `pip check`. The source and wheel built offline with Python 3.13.18. The source archive includes the template, CSS and JavaScript. An installed wheel started under Uvicorn from a different working directory and verified the root template, packaged CSS/JS and CSP, health, authenticated chat, access, OpenAPI and Swagger HTML. No live provider requests were made.

Browser checks ran against localhost in disposable Chrome 158.0.8127.88 using DevTools interactions, a synthetic profile, an offline fake provider and a disposable ledger. Actual browser execution covered:

- CSS and JavaScript under the chat CSP, a 1240 by 900 desktop viewport and a 375 by 812 mobile viewport without horizontal overflow, keyboard navigation and Enter submission, and disclosures shown before typing a question.
- Valid, invalid, expired, zero-allowance and exhausted token flows, explicit access refresh, assigned allowance, stale snapshots and separate rate-limit countdowns without retries.
- Loading and duplicate-submission protection, all five answer statuses, exact privacy refusal, evidence labels, literal HTML-looking answer text and plain profile links. A 500-emoji question reached the API, and a 501-emoji question was blocked by the form.
- Actual browser cancellation and simulated offline delivery, a non-JSON response and inconsistent request IDs, late access and chat responses after logout, reload and browser Back navigation, request and recovery copying, and the selectable-text fallback.
- Empty application-controlled local and session storage, IndexedDB, Cache API and cookies, no token in requested URLs, and no application console output or chat CSP errors.

Chrome did not perform a native back-forward cache restore during the Back check. A synthetic persisted `pageshow` event exercised the clearing handler inside Chrome. Native cache restoration and cross-browser checks remain M5 acceptance items. Swagger HTML delivery was verified; actual Swagger browser execution remains an independent M5 gate.

## M4.1 Browser quota and request lifecycle

A verified reviewer can still submit a question after provider allowance is exhausted. The browser displays replacement-token or shared-budget guidance. The API decides whether to return a privacy refusal without a provider reservation or reject a professional question at the applicable provider ceiling. Both requests still go through rolling chat admission.

Chat timeout, cancellation and uncertain delivery explain that an attempt may already be consumed and that manual resubmission starts a new request. The allowance snapshot may be stale until the reviewer selects **Odśwież limit**. Chat and access continue to use independent rate buckets.

The answer retains its chat request ID after an access refresh. The access panel shows the latest access request ID. Recovery copying uses the ID of the latest operation when its JSON UUID agrees with the response header. The generated recovery text contains generic guidance and at most that UUID.

The full suite passed 472 tests with zero failures and zero skips, up from 469 at the reviewed M4 baseline. The existing Starlette/AnyIO deprecation warning remains. Three HTTP regressions cover lifetime, global call and global cost exhaustion. They verify privacy refusal without an extra provider call, audit transcript or reservation, followed by the applicable professional-question rejection.

Headless Chrome 158.0.8127.88 ran against a disposable localhost instance with a synthetic profile and a fake provider. It verified the zero-allowance flow, duplicate submission protection, manual refresh, separate request IDs, mismatched access ID rejection, clipboard copying and fallback. It also verified cancellation, an accelerated browser timer, and simulated offline delivery. Cancellation and timeout retained attempts that were already reserved. The checks observed no automatic retry or refresh.

`pip check` passed. The source distribution and wheel built, and the installed-wheel HTTP smoke passed from a different working directory. It checked the packaged interface and asset headers, health, authenticated access and chat, OpenAPI and Swagger HTML. The production gates above still apply, including native back-forward cache, cross-browser and authenticated Swagger verification in M5.

## M5A owner-only Gemini demonstration

The fake provider remains the default. The real adapter requires development mode, the exact `gemini-3.1-flash-lite` model, an explicit API key, and both owner attestations shown in `.env.example`. Confirm in Google AI Studio that the dedicated key's project is on the Free tier and is not associated with active Cloud Billing. Configuration only records the attestation. The application cannot determine the tier or prevent charges if the project or key changes outside the application. Paid execution and production startup remain disabled.

**Accounting proposal requiring explicit owner approval.** Permanently reserve 50,000 synthetic units for each admitted provider attempt. SQLite stores this in its existing integer micro-USD field and enforces the configured ceilings on the original initialized ledger. For example, the default 5,000,000-unit ceiling allows at most 100 reservations. This is a proposed exception to the verified worst-case reservation requirement for the owner-only Free-tier test. The amount is not a forecast or verified financial bound. Keep the original demo ledger and stop marker across runs and never reset counters. The observed 16,384 input and 1,000 combined output token thresholds and existing Standard-price comparison remain anomaly checks. Contradictions and detected bound violations continue to stop subsequent dispatch and trigger critical persistence.

The adapter sends the byte-pinned public synthetic fixture and a single fixed test question. Privacy refusals still run before reservation. Other questions fail validation without a provider call. The regular authenticated chat route retains rolling admission, permanent reservation, dispatch claim, audit and output validation. The outbound transport verifies TLS, ignores environment proxies, checks the exact HTTPS endpoint and serialized byte size, refuses redirects and compressed bodies, and bounds response bytes before SDK parsing. SDK retries and transport retries are disabled. The live boundary translates the SDK's nested thinking fields to the documented REST spellings. Live API acceptance of the full schema and actual model availability remain unverified. [Gemini REST ThinkingConfig](https://ai.google.dev/api/generate-content#ThinkingConfig).

Use the development app only on direct IPv4 loopback with proxy headers disabled. The app checks loopback peer, server and Host and refuses forwarded headers. Keep the listener off tunnels and reverse proxies, and retain sole owner access to its machine and bearer token. Independent reviewer deployment remains blocked pending resolution of the regional Paid Services requirement. Google separately describes data use for unpaid quota and the Paid Services data treatment for users in the EEA, Switzerland and United Kingdom. Send only the approved synthetic fixture and fixed question. Provider processing is separate from application transcript retention. An actual candidate profile requires the approved private loader and separate authorization. Future paid activation still requires verified billing bounds, a matching ledger, paid restart authorization, durable stop recovery and provider disclosure. [Gemini API Additional Terms of Service](https://ai.google.dev/gemini-api/terms).

### Owner setup and connectivity command

After separate authorization for synthetic accounting **and** one real request, configure a private owner-readable dotenv file using `.env.example` and the existing key. Set absolute paths for the public `data/candidate.example.yaml` fixture and the original demo ledger. Initialize that ledger explicitly once and issue an owner token using the offline CLI with matching nonsecret settings and fake mode. Keep the key and token out of command history. Supply the private file explicitly to Uvicorn, with any conflicting inherited `ACA_` settings removed since process settings take precedence.

```bash
uvicorn candidate_agent.app:create_app --factory --env-file "$ACA_DEMO_ENV_FILE" \
  --host 127.0.0.1 --port 8000 --no-proxy-headers --no-access-log
```

In another Bash terminal, use one authenticated POST through the normal application pipeline. The hidden token is passed to curl over standard input. Invoke the command once and inspect the protected audit after the response. A timeout may already have consumed the attempt.

```bash
(
  read -rsp 'Owner token: ' aca_demo_token
  printf '\n' >&2
  printf 'header = "Authorization: Bearer %s"\n' "$aca_demo_token" |
    curl --disable --config - --noproxy '*' --fail-with-body --silent --show-error \
      --max-time 65 --header 'Content-Type: application/json' \
      --data '{"message":"Co opisuje fikcyjny profil testowy?"}' \
      http://127.0.0.1:8000/v1/chat
)
```

### M5A offline verification

The local development branch started at `a971b84ffd422955ff27a425424f42647de61dff` from `origin/main`, with 472 passing tests reported for the baseline. Verification used Python 3.13.18, SQLite 3.54.1 and the pinned project dependencies. The focused run passed 70 tests, including the 22 existing offline SDK transport tests. The single full run passed 490 tests with zero failures and zero skips. The existing Starlette/AnyIO warning remains. `pip check` passed and both the source distribution and wheel built offline. The HTTPS boundary, privacy refusal, accounting and audit checks used mocked networking and disposable ledgers. The owner connectivity command remains unexecuted.

## M5B approved candidate profile

The M5B baseline is `e4da06f5aaaf62f9834f3a0e82f8b14bd73a464d` on `main`. The owner reported successful synthetic Gemini connectivity before M5B, with HTTP 200, 492 input and 84 output tokens, and a matching audit and permanent 50,000-unit reservation.

Gemini still defaults to the pinned synthetic fixture and fixed question. Candidate mode additionally requires `ACA_GEMINI_PROFILE=candidate` and `ACA_GEMINI_CANDIDATE_DATA_AUTHORIZED=true`. Startup uses the approved-profile loader, which checks the exact byte fingerprint, CV provenance, version 0.3 and all 39 evidence IDs and categories. Candidate mode accepts ordinary validated professional questions through the same authenticated and audited route. Its Polish notice explains that accepted questions and approved CV evidence are sent to Google.

Leave the candidate flags disabled until the owner separately authorizes candidate-data transmission and confirms it is permitted for the exact project, location and use. Google's unpaid terms restrict sending personal information and separately specify regional data-use treatment. Free-tier confirmation and the earlier synthetic request cover the synthetic mode only. Paid execution, production and independent reviewer access remain disabled. [Gemini API Additional Terms of Service](https://ai.google.dev/gemini-api/terms).

Once separately authorized, stop the running local demo, set the two candidate flags and the absolute path of the approved private profile in the same private dotenv file, and use the explicit loopback Uvicorn command above. Keep the existing database path, limits, and stop marker. Do not initialize a new ledger or alter the existing counters. Existing valid owner credentials remain usable within their original allowance. To return to synthetic mode, restore `ACA_GEMINI_PROFILE=synthetic`, remove the candidate authorization or set it to `false`, and restore the public fixture path before restarting.

The focused suite passed 137 tests after registering the shared synthetic profile fixture. The single full run (`python -m pytest -q -rs`) passed 502 tests with zero failures and zero skips, up from 490 reported at baseline. It included all 22 offline Gemini SDK transport tests. The existing Starlette/AnyIO warning remains. Verification used Python 3.13.18, fixture profiles, disposable ledgers and mocked Gemini networking. The mode-switch test retained the original synthetic attempt and checked privacy refusal, grounded output and audit correlation. Actual candidate-profile loading and candidate-mode Gemini calls were outside this verification.

## M6B.1 provider response diagnostics

The Polish system instruction asks Gemini to select the most relevant documented facts, use at most three claims with up to 240 characters each and copy a single exact substring of up to 200 characters from each cited record.

When validation rejects a response, the `provider_response_rejected` operational event carries the request, credential and attempt IDs, elapsed time, outcome and one fixed `rejection_reason`. The codes are `provider_envelope`, `provider_usage`, `model_json`, `model_schema`, `evidence_mismatch` and `output_privacy`. The event contains no response content or exception details. Existing public errors and permanent reservations still apply, including the billing stop for contradictory usage counts or bound violations.

## M6B.2 employer name validation

The output validator allows the exact plain-text employer name `companyhouse.de` with ordinary sentence punctuation when the cited evidence text contains the name. Trusted source labels may contain the name independently. Other domain-like names and link forms continue through the existing output controls. Exact quotation matching and the existing diagnostic codes still apply.

## M6B.3 Gemini response contract

Gemini now returns a strict JSON object with `status`, `answer` (up to 720 characters), and `evidence_ids` (up to three IDs of 1–32 characters each). This supersedes the earlier internal `status` and `claims` contract, which required `text`, `evidence_id`, and an exact `quote` for each claim. The four model statuses are unchanged. Answered and partially answered require nonblank text and cited IDs. Unknown and out-of-scope require an empty ID list and use fixed Polish responses. Partial answers still append the fixed unknown sentence.

The server resolves IDs against the approved profile and returns trusted source labels in first-citation order. It screens generated and assembled answers against the combined text of the cited records and checks labels separately. The M6B.2 plain employer-name allowance still requires supporting cited text for generated answers. Record-level citations reduce the burden on Gemini and preserve attribution while removing per-claim quotation checks. An existing ID confirms that a record exists. Whether the record supports the answer remains a semantic judgment for human-reviewed evaluation.

These changes are internal to model response handling. Public REST responses, diagnostic reason codes, provider limits and permanent accounting reservations follow the existing contract. Mocked SDK tests inspect the serialized schema. Live Gemini acceptance of the new schema remains unverified.

## M7 evaluation accounting

This section records the historical M7 transition. Use the [M8 reviewer release runbook](M8_RELEASE.md) for the updated policy on an existing M7 evaluation ledger.

The one-time evaluation policy admits up to 100 new paid inference attempts.
Each permanently reserves 20,000 micro-USD, including failed, cancelled and
timed-out attempts. The evaluation ceiling is 2,000,000 micro-USD. Historical
synthetic and paid reservations remain recorded at their original amounts.
The legacy budget row retains its pre-evaluation call count. The lifetime
total reported by `inspect-ledger` adds the count of new evaluation attempts.
The new table records which existing attempt rows belong to the evaluation.
Each reservation updates that table, the attempt, the credential and the
pending audit in the same SQLite transaction. Credential expiry and rate limits
are unchanged, and an evaluation credential can allow up to 100 attempts.

Gemini 3.1 Flash-Lite Standard text costs USD 0.25 per million input tokens
and USD 1.50 per million output tokens including thinking. At the existing
observed thresholds, 16,384 input tokens cost 4,096 micro-USD and 1,000 combined
output and thinking tokens cost 1,500 micro-USD. The combined estimate is
5,596 micro-USD, below the 20,000 micro-USD operational reservation. The $5
provider budget and existing billing anomaly stop still apply. Reservations
track the application allowance. Actual provider charges remain subject to
provider billing, including any reporting delay or work after a local timeout.
[Google Standard pricing](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.1-flash-lite)
[Google billing](https://ai.google.dev/gemini-api/docs/billing)

### Owner migration after release approval

Run only after review, using the existing Compose and operator functions in
[the M6A runbook](M6A_RELEASE.md). Keep owner output and secrets in protected
storage. Stop on any failed command or unexpected verification result.

1. Build the reviewed wheel offline with cached build dependencies. For an
   offline container build, use the locally available reviewed M6B.3 image
   containing the pinned runtime dependencies. Set `m6b3_image` to that
   immutable local image reference and `m7_image` to the approved new tag.

   ```bash
   build_dir=$(mktemp -d)
   uv build --offline --wheel --out-dir "$build_dir"
   cat > "$build_dir/Dockerfile" <<'DOCKER'
   ARG BASE_IMAGE
   FROM ${BASE_IMAGE}
   USER root
   COPY *.whl /tmp/m7/
   RUN python -m pip install --no-index --no-deps --force-reinstall /tmp/m7/*.whl \
       && rm -rf /tmp/m7
   USER 10001:10001
   DOCKER
   docker image inspect "$m6b3_image" --format '{{.Id}} {{.Config.User}}'
   docker build --network none --pull=false --build-arg "BASE_IMAGE=$m6b3_image" -t "$m7_image" "$build_dir"
   docker run --rm --network none --entrypoint python "$m7_image" -c '
   from importlib.resources import files
   import candidate_agent.app
   assert files("candidate_agent").joinpath("evaluation.sql").is_file()
   '
   ```

2. Stop the worker using `aca stop agent`. Confirm the service is stopped.
   Select the reviewed M7 image in the private Compose image setting, but
   retain the old M6B.3 runtime configuration for inspection and migration.
   Run `owner_ops inspect-ledger` and `owner_ops list-tokens`. Match the
   reported ledger UUID to the privately verified live baseline, record it as
   `expected_ledger_id`, and record the existing reviewer credential ID as
   `old_reviewer_id`. Verify five lifetime attempts, one synthetic attempt
   with 50,000 units, four paid attempts with 2,000,000 micro-USD reserved,
   an inactive worker and no stop. Confirm that the old reviewer credential
   has four attempts and zero consumed.

3. Create and verify a protected, WAL-aware SQLite backup using the Python
   backup command in the [M6A stopped-ledger procedure](M6A_RELEASE.md#inspect-back-up-and-transition-the-stopped-ledger).
   Keep the resulting filename in `backup_name`.

4. Apply the migration with the old runtime settings still in place.

   ```bash
   owner_ops transition-evaluation --expected-ledger-id "$expected_ledger_id" \
     --expected-calls 5 --expected-paid-calls 4
   ```

   The command acquires the worker file lock and checks the ledger identity,
   accounting, completed attempt and audit state, and both safety stops in a
   writer transaction. The schema transition and invalidation of any unused
   startup authorization commit together. The old schema cannot be used to
   start or migrate this ledger again.

5. In the private runtime environment set
   `ACA_GEMINI_RELEASE=paid_candidate_evaluation` and
   `ACA_FIXED_COST_MICROUSD=20000`. Leave `ACA_GLOBAL_MAX_CALLS=100` and
   `ACA_GLOBAL_MAX_COST_MICROUSD=5000000` for the historical ledger and provider
   budget validation. Run `owner_ops inspect-ledger`. Require the same UUID,
   baseline lifetime and historical totals, and zero evaluation attempts and
   reservations. Compare the historical rows with the backup before revocation.
   The unused nonce fields in `paid_release` were deliberately cleared.

   ```bash
   aca run --rm --no-deps -T --entrypoint python agent -c '
   import sqlite3, sys
   from contextlib import closing
   with closing(sqlite3.connect("file:/app/data/agent.db?mode=ro", uri=True)) as db:
       db.execute("ATTACH DATABASE ? AS old", ("file:/app/data/" + sys.argv[1] + "?mode=ro",))
       for table in ("attempts", "paid_attempts", "budget", "credentials", "paid_credentials", "question_audit"):
           for left, right in (("main", "old"), ("old", "main")):
               assert db.execute(f"SELECT * FROM {left}.{table} EXCEPT SELECT * FROM {right}.{table}").fetchone() is None, table
       assert db.execute("SELECT count(*) FROM evaluation_attempts").fetchone() == (0,)
       print("historical rows preserved")
   ' "$backup_name"
   ```

6. Revoke the old reviewer credential. Verify revocation using the protected
   output from `owner_ops list-tokens`.

   ```bash
   owner_ops revoke-token --id "$old_reviewer_id"
   owner_ops list-tokens
   ```

7. With the new configuration, attest the existing provider billing controls
   and issue a fresh single-use startup authorization, then restart explicitly.

   ```bash
   sudo rm -f /opt/ai-candidate-agent/data/paid-startup
   owner_ops authorize-paid-start --active-paid-billing --prepaid-usd-5 \
     --automatic-reload-disabled --project-cap-usd-5 --output /app/data/paid-startup
   aca up -d --no-build --pull never agent
   aca ps
   ```

8. Create the seven-day credential and verify its metadata without sending a
   chat request. Store and transfer the secret through the approved protected
   channel.

   ```bash
   umask 077
   owner_ops create-token --valid-days 7 --max-calls 100 > reviewer-token.json
   owner_ops list-tokens
   ```

9. Check health, authenticated access and the ledger without paid inference.
   Supply the bearer header via standard input so the token stays out of
   command arguments. Require 100 remaining attempts, zero evaluation
   consumption and an active worker.

   ```bash
   host=ai-candidate-agent.kamilpietka.dev
   curl --disable -fsS --max-time 15 "https://$host/v1/health"
   jq -er '"header = \"Authorization: Bearer " + .token + "\""' reviewer-token.json |
     curl --disable --config - -fsS --max-time 15 "https://$host/v1/access"
   owner_ops inspect-ledger
   ```

If rollout fails, stop the worker and keep the migrated ledger, sidecars and
stop marker. Use only a compatible reviewed image for any later restart.
Restoring a stale backup would invalidate reservations and revocations.
