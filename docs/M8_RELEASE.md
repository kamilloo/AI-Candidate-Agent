# M8 reviewer release

The original implementation follows [the approved M8 plan](M8_REEVALUATION_PLAN.md). The [M6A runbook](M6A_RELEASE.md) documents trusted ingress, restricted storage, startup authorization and retention.

## M8.1 — grounding and reviewer rate limit

The owner reported HTTP 200 on all 12 live M8 recruitment questions. Several answers still omitted available declarations, misclassified API integration questions, or drew an unsupported conclusion about commercial AI work. M8.1 directs the model to use DEC-001 through DEC-003 for motivation, salary and availability, and to cover supported parts of compound questions within the three-citation limit. APP-001 covers agent identity and purpose. APP-002 covers connecting other agents and using the REST API, including endpoint, bearer authentication and documentation. The instruction distinguishes documented personal and demonstration projects from verified commercial production experience and calls for qualified language when evidence is incomplete.

The owner reported that the provider project moved to Tier 1. M8.1 sets both chat and access to 30 admissions per rolling minute per credential in independent buckets. The browser renders these effective settings directly. Provider throttling and failures remain possible. The controls below still apply for credential validity, reservations and the provider budget. The model remains `gemini-3.1-flash-lite`, with the same REST and internal response contracts and all 51 approved records.

### Proposed M8.1 deployment after separate owner authorization

1. Review the M8.1 image and verify the existing provider/startup requirements, including billable-token bounds with the expanded prompt, protected mounts, single worker and trusted Caddy ingress. Retain the private environment, approved CV, supplement and digest. Keep `ACA_GEMINI_RELEASE=paid_candidate_evaluation` and the ledger bindings below.
2. Stop and drain only the agent. Record the ledger ID, historical and evaluation usage, closure and stop state, and current reviewer credential ID, expiry and remaining allowance through owner-only inspection. Follow the existing protected backup and retention procedure. Keep the current SQLite volume, sidecars and any billing-stop marker. Use the same ledger and reviewer credential. Skip initialization, migration, quota resets and all credential operations that write data.
3. Inspect the ledger with the approved M8.1 image and compare it with the recorded state. If the deployment gates are satisfied, obtain fresh single-use paid startup authorization and start the worker through the existing runbook. Any closure, billing stop or ledger mismatch blocks this procedure.
4. With ingress limited to the deployment check until verification is complete, check TLS health, the rendered 30/30 policy, unauthenticated access (401), and authenticated `GET /v1/access` with the current reviewer credential (200 and `Cache-Control: no-store`). Use the existing secure credential handling. Compare accounting and credential metadata again before returning reviewer traffic. These checks use no chat attempts. Any live chat validation requires separate authorization.
5. To roll back, stop and drain the service, preserve the latest ledger and validate it with the previously approved M8 image. Apply fresh startup authorization and confirm access with the same credential. The M8 image restores the 12/30 rate policy. Preserve all reservations, stops and closure state.

### M8.1 offline verification

The starting revision was `91c224a5e43ba8e718c535681cfca85703d35af5` on local
`main` and `origin/main`, with no local tag or tracked license notice at that
revision. Baseline tests used a clean Git export. M8.1 tests ran on
`fix/m8.1-grounding-and-rate-limit` with pre-existing untracked IDE and
virtual environment directories. Verification used Linux, CPython 3.13.18,
SQLite 3.54.1 and the existing virtual environment. Direct dependencies
are pinned in `pyproject.toml`. There is no tracked lockfile.

| Check | Result |
|---|---|
| Baseline `python -m pytest -q -rs` | 598 passed |
| Focused suite | 269 passed, 334 deselected |
| Complete M8.1 `python -m pytest -q -rs` | 603 passed, no skips |
| `uv --no-cache pip check --python .venv/bin/python` | 45 packages checked, all compatible |
| `uv build --offline` | Built the M8.1 wheel and source distribution from tracked files in a temporary directory |
| `node --check src/candidate_agent/static/chat.js` and `git diff --check` | Passed |

The focused command was:

```sh
python -m pytest -q -rs -k 'test_paid_release or test_candidate_execution or test_chat_ui or test_gemini_transport or test_concurrent_rate_admission'
```

The tests used synthetic profiles, disposable SQLite ledgers and mocked
provider transport. TestClient exercised startup, access, chat responses
and the rendered policy. Baseline and focused attempts in the sandbox
stalled and were interrupted. The completed runs used the local Python
outside the sandbox and each reported the existing Starlette/AnyIO
deprecation warning. The first offline build was blocked by the sandbox's
read-only uv cache and passed when rerun outside the sandbox.

Mocked responses establish contract compatibility. Actual Gemini reasoning quality requires separately authorized live evaluation.

## Original M8 evaluation policy

| Control | Evaluation release |
|---|---:|
| Maximum reviewer credential validity | 21 days, set explicitly for replacement credentials |
| Chat admissions | 12 per rolling minute per credential |
| Access-status admissions | 30 per rolling minute per credential |
| Shared evaluation cap | 200 attempts across the existing evaluation period |
| Permanent reservation | 20,000 micro-USD per attempt |
| Evaluation reservation ceiling | 4,000,000 micro-USD |
| Existing provider budget policy | 5,000,000 micro-USD |

The evaluation release uses fixed 12/30 admission limits. The existing `ACA_CHAT_RATE_PER_MINUTE` and `ACA_ACCESS_RATE_PER_MINUTE` settings still apply in legacy modes. The token defaults remain seven days and 50 attempts. Owner-issued evaluation credentials can allow up to 200 attempts. The documented USD 5 provider policy governs startup eligibility separately from evaluation reservations. Historical paid and synthetic counters and reservations retain their original values. Failed attempts retain their reservations.

The schema and the legacy budget row stay as they are. In particular, keep `ACA_GLOBAL_MAX_CALLS=100` for the legacy ledger binding and `ACA_GLOBAL_MAX_COST_MICROUSD=5000000` for the budget binding. Set `ACA_GEMINI_RELEASE=paid_candidate_evaluation` and `ACA_FIXED_COST_MICROUSD=20000`. M8 uses the existing M7 tables and performs no migration.

## Approve the private supplement

1. Review the separately supplied YAML against the approved cover-letter facts and declarations. Keep the approved `candidate.yaml` v0.3 unchanged. The loader independently verifies the existing CV fingerprint, provenance and 39-record inventory.
2. Review all ten YAML keys and their text. The supplement is a flat mapping of `SUP-001` through `SUP-006` (cover-letter facts), `SUP-007` (the candidate's declaration about designing and deploying AI Candidate Agent), and `DEC-001` through `DEC-003` (motivation, salary and availability, in that order). The server assigns categories and source labels. The application supplies `APP-001` and `APP-002` for identity and REST integration.
3. Compute `sha256sum /protected/path/candidate-supplement.yaml` after reviewing the exact bytes. Compare it with the companion digest when using the supplied artifact. Record approval of the artifact and digest privately. Mount the approved file read-only with restricted host permissions. Set `ACA_SUPPLEMENT_PATH` to the in-container path and `ACA_SUPPLEMENT_SHA256` to the approved 64-character digest in the private environment. Include both settings for reviewer release. An evaluation startup with both settings omitted uses CV evidence and the two application facts. A missing, changed or invalid configured artifact blocks startup.
4. Repeat review and integrity approval whenever the artifact changes. Keep the file and digest outside public Git, image layers and logs. The candidate-data authorization and notices cover the approved supplement sent to Gemini.

The prompt identifies source types and separates personal or demo work from commercial experience. The backend checks evidence IDs, sets trusted source labels and permits the three approved project URLs and API documentation URL only as exact plain text supported by the corresponding cited record. Existing CV link controls still apply. Citations establish attribution. Reviewers assess whether an answer is semantically supported.

## Original M8 deployment and reviewer replacement procedure

1. Verify the approved image, VPS resources, Docker/Caddy topology, private mounts, DNS, TLS and provider configuration. Confirm the provider account is eligible for the public deployment and that the existing paid-startup attestations are true. The owner's Gemini Free Tier preference remains unresolved against the production startup contract. Leave production stopped if the required approvals or attestations cannot be satisfied.
2. Stop only the agent service. Record the ledger ID, historical and evaluation totals, stops, closure state and credential metadata through the approved owner workflow. Use a protected SQLite backup consistent with the retention deadline. Preserve the current ledger, sidecars and stop marker. Confirm the existing M7 evaluation schema with the M8 image and run `owner_ops inspect-ledger`. Skip all initialization and migration commands. Confirm the ledger identity and totals match the recorded values. A closed or billing-stopped ledger requires owner review.
3. Use the existing runbook's fresh startup authorization and start the single worker. Confirm health through TLS and inspect the ledger. Verify that unauthenticated `GET /v1/access` returns 401. With an authorized current credential, verify authenticated `GET /v1/access` and its no-store behavior. These checks do not invoke Gemini. The service stays behind Caddy, with the existing portfolio deployment untouched.
4. Re-read `evaluation_attempts` and `evaluation_reserved_microusd`. Set the replacement allowance within both `200 - evaluation_attempts` and `(4000000 - evaluation_reserved_microusd) / 20000`, rounded down to whole attempts. For example, 23 consumed attempts and 460,000 micro-USD reserved leave 177. Existing credentials keep their expiry and usage. Other active credentials share the same pool.
5. On the owner SSH session, use the existing `owner_ops` helper and a fresh protected file. Choose validity within 21 days and only the allowance needed for review.

   ```bash
   umask 077
   reviewer_file=$(mktemp /opt/ai-candidate-agent/private/m8-reviewer.XXXXXX)
   owner_ops create-token --valid-days "$review_days" --max-calls "$review_allowance" > "$reviewer_file"
   owner_ops list-tokens
   ```

6. Confirm the new expiry, allowance and authenticated access without making a chat request. Keep the token out of command arguments, screenshots, transcripts and logs. Use the approved private handoff channel. Revoke the old credential with `owner_ops revoke-token --id "$old_reviewer_id"` once the replacement is verified and ready for handoff. Dispose of temporary credential files under the existing owner procedure.
7. For rollback, stop the agent and preserve the latest ledger. An older image can reject consumption above 100 and can apply old limits to M8 credentials. Verify rollback compatibility before startup and use fresh authorization. Keep the service stopped if the old image cannot safely continue. Never restore stale counters or remove a billing stop to recover capacity.
8. At evaluation closure, use the existing closure and purge procedure. Delete application transcripts and controlled copies within seven days. Preserve credentials and permanent accounting per the existing retention policy.

Health and access checks establish deployment and authentication behavior. Any live chat acceptance requires separate authorization and shares the evaluation allowance. Gemini 429/503 responses and Free Tier eligibility remain open operational risks.

## Offline verification record

The baseline was a clean export of `kamilloo/AI-Candidate-Agent` at
`f3a45d7100a7908b5fb63ab104a4aead429780d6`, originally checked out on
`main`, with no local tag at that revision. The tracked baseline has no
standalone license or notice file. The M8 working tree is on
`fix/m8-reevaluation-readiness`. Verification used Linux, CPython 3.13.18,
SQLite 3.54.1 and the existing virtual environment. Direct dependencies
are pinned in `pyproject.toml`. There is no tracked dependency lockfile.

| Check | Result |
|---|---|
| Baseline `python -m pytest -q` | 589 passed, 1 upstream Starlette/AnyIO deprecation warning |
| M8 focused `python -m pytest -q -k 'm8 or evaluation or test_chat_ui or test_candidate_execution'` | 207 passed, 391 deselected, same warning |
| M8 complete `python -m pytest -q` | 598 passed, same warning, no skips |
| `uv --no-cache pip check --python .venv/bin/python` | 45 installed packages checked, all compatible |
| `uv build --offline` | Baseline and M8 wheel and source distribution built from cached dependencies |
| `node --check src/candidate_agent/static/chat.js` and `git diff --check` | Passed |
| Private supplement | Owner proposal parsed and each of the 12 supplemental and application records passed local evidence/output checks using a synthetic base profile |

The first sandboxed pytest invocations stalled on the TestClient event-loop
wakeup. The recorded passing runs used the local Python outside that sandbox
with temporary ledgers, synthetic profiles and mocked provider transport.
TestClient exercised startup, health, authenticated and unauthenticated
access, REST responses and the rendered frontend. The M8 tests also covered
rolling bucket boundaries, prior consumption, final-slot concurrency,
retained failure reservations, prior billing stops, evaluation closure,
grounded source labels, exact links, privacy refusals and rejected output.
The original suite covers the remaining security and prompt injection
regressions. A real CV mount, live answer quality, production state and
browser interaction were outside this verification run.
