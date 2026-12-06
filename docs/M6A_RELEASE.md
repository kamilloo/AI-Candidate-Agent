# M6A controlled paid Gemini release

The owner approved an operational reservation policy for Gemini 3.1 Flash-Lite
Standard. A migrated ledger, an authorized single-worker start and trusted Caddy
ingress are required for paid requests. Offline and owner-only loopback modes
retain their original ledger format. The reviewed application base is
`686ce81e88348a5a0ec0ecc21454f1fe3ce9e98d`.

## Cost policy and provider findings

| Control | Initial approved value |
| --- | --- |
| Permanent paid reservation | 500,000 micro-USD per attempt |
| Application lifetime monetary reservation budget | 5,000,000 micro-USD |
| Paid attempts | 8 total, regardless of credential issuance, replacement, revocation or restart |
| All lifetime attempts | 100, including the reported historical synthetic attempt |
| Initial allocation | 3 owner live acceptance attempts and 5 reviewer attempts, using separate bearer tokens |
| Dedicated Google project | Active Paid Services, USD 5 prepaid balance, auto reload disabled, USD 5 project cap |

Eight paid attempts reserve USD 4.00 and leave USD 1.00 unallocated. The system
does not refund reservations or increase either allowance. Local timeout,
cancellation, invalid output and missing usage may leave billing uncertain.
The USD 0.50 reservation is an operational amount; it provides no guarantee of
Google's actual per-request or lifetime bill. Prepay and the project cap have
provider reporting delays and may allow overages. The project cap is monthly.
Provider usage estimates and actual charges are distinct from the application
reservation. Only the owner sees ledger metadata. Resolve any discrepancy in
AI Studio and Cloud Billing before issuing a new authorization. [Google billing](https://ai.google.dev/gemini-api/docs/billing)

The previous review established Standard text rates of USD 0.25 per million
input tokens and USD 1.50 per million output tokens including thinking. The
published model limits are 1,048,576 input and 65,536 output tokens. Multiplying
those limits by the rates gives USD 0.360448 before considering gaps in applying
the published limits to the exact billable request. The earlier review could
not verify complete coverage for provider framing, system instructions, compiled
schema or hidden thinking under unary `generateContent`. The thinking guide's
combined limit refers to Interactions, and the unary REST API describes candidate
output and thought usage separately. The production request still uses one
non-streaming text candidate, minimal thinking, structured JSON and no tools,
grounding, media, explicit cache or retries. Existing observed input and
output-plus-thinking thresholds are 16,384 and 1,000. They detect anomalies
after dispatch. These findings are preserved for review under the superseding
operational policy. [Model](https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-lite)
[Standard pricing](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.1-flash-lite)
[Token counting](https://ai.google.dev/gemini-api/docs/tokens)
[Thinking](https://ai.google.dev/gemini-api/docs/thinking)
[REST API](https://ai.google.dev/api/generate-content)

## Implementation and accounting continuity

- `config.py` and `.env.example` distinguish paid production from the previous
  modes and validate the model, fixed policy, observed limits and trusted
  private IPv4 Caddy peer.
- `paid.sql`, `pyproject.toml` and `storage.py` implement an explicit one-way
  SQLite transition. The legacy schema and expected baseline totals are
  checked inside the migration's writer transaction. The new tables record
  ledger identity, startup state, paid-authorized credentials and paid
  reservations keyed to their attempts. A trigger blocks legacy reservations.
  The original attempt, credential, audit, closure, SQLite stop and filesystem
  stop indicators are preserved. The baseline's 50,000 synthetic units stay in
  the historical total. Every paid reservation commits an audit row, attempt,
  paid reservation and both credential and lifetime consumption in one SQLite
  transaction. After eight paid attempts, lifetime consumption is nine.
- `ops.py`, `app.py` and `agent.py` implement owner-only startup authorization,
  single-worker startup, direct socket peer and Host checks, and paid execution
  through the approved-profile loader and existing adapter. The CLI requires
  four explicit owner attestations. It does not query Google account state.
  Startup validates the approved profile before atomically consuming the
  five-minute authorization. A digest binds it to the ledger UUID and file
  identity, provider key digest, effective configuration and fixed paid policy.
  A Linux file lock excludes concurrent workers; the database records the live
  worker until clean drain. After an unclean exit the worker flag stays set,
  so issuing another authorization is blocked. There is no automatic clearing
  path. Preserve the ledger and investigate before an owner-approved recovery.
- On observed billing anomalies the existing latch closes dispatch immediately,
  peer operations are cancelled, and separate executors attempt the SQLite
  flag and a synced filesystem marker. If neither mechanism confirms durability
  within two seconds, the process exits with status 70. Shutdown also terminates
  a paid worker with unfinished work beyond the drain window. These paths preserve
  reservations even if the answer audit cannot finalize. The infrastructure must
  disable automatic container restarts.
- The Polish browser and API presentation uses the same recruitment wording
  for owner demonstrations and reviewers. It describes the limits of answers,
  credential use, external processing and separate retention. Test runs display
  a short indicator. Accounting, provider billing and profile revision details
  stay in the owner documentation.
- `Dockerfile` and `.dockerignore` package the app for a non-root Linux
  container and exclude the private inputs and artifacts from its build context.
  The added offline tests exercise paid configuration, ledger transition,
  startup, ingress, provider dispatch and stop controls.

## External prerequisites

Complete provider account and project verification, confirm the applicable
processing terms and account logging or sharing settings, and issue credentials
only to eligible adult professionals in supported regions. Google describes
Paid Services as using a Cloud project with active billing, applies its data
processing addendum, and retains prompts and responses for a limited period
for safety and legally required disclosures. The application's seven-day
post-closure deadline applies to its own transcripts and controlled copies.
[Gemini terms](https://ai.google.dev/gemini-api/terms)
[Google data processing addendum](https://business.safety.google/processorterms/)

Verify on the VPS that the Docker bridge subnet is unused, the agent has no
host port bindings, Caddy has the sole trusted peer address, the profile and
durable local SQLite directory have the correct mapped permissions, DNS and
TLS work, and existing services have sufficient CPU and memory. Confirm
Google HTTPS egress without submitting CV evidence or generating inference
before the authorized acceptance window. Prepare a reviewer contact and
retention procedure. The local DevOps reference was
`kamilloo/kamilpietka-devops@e828329b6d4f1336e8f9e7b6128a9ae10d1f703f`.

## Owner runbook

Commands below are proposed for the owner after approval. Keep the agent
stopped until the billing, ledger and deployment checks pass. Use the existing
candidate-specific DevOps runbook for host layout, mapped ownership, encrypted
storage, log rotation and the initial DNS/TLS preflight.

### Verify provider billing

From an owner workstation with an authenticated browser:

```bash
xdg-open https://aistudio.google.com/billing
xdg-open https://aistudio.google.com/spend
xdg-open https://console.cloud.google.com/billing/reports
```

Select the dedicated project and its billing account. In **Billing**, verify
Paid Services and Prepay, USD 5.00 available and auto reload disabled. In
**Spend**, verify the project-specific **Monthly spend cap** is USD 5.00.
In Cloud Billing Reports, filter to that project and Gemini API to reconcile
existing charges. Verify the key belongs to that project and is restricted to
Gemini where supported. Keep that key separate from the Free-tier demo key.
The owner should record the project identity and date of verification privately.
The release has no inference-based billing probe. [Google billing](https://ai.google.dev/gemini-api/docs/billing)

### Build and stage the reviewed image

On the VPS from a checkout at the approved application revision, after
verifying its architecture and the approved base image:

```bash
release_rev=$(git rev-parse --verify HEAD)
test -z "$(git status --porcelain --untracked-files=no)"
image="ai-candidate-agent:m6a-${release_rev}"
docker build --label "org.opencontainers.image.revision=$release_rev" -t "$image" .
docker image inspect --format 'id={{.Id}} arch={{.Architecture}} user={{.Config.User}}' "$image"
docker run --rm --network none --entrypoint python "$image" -m candidate_agent.ops --help
```

Pin the reviewed image identity in the deployment record and set `ACA_IMAGE`
in `/opt/ai-candidate-agent/private/compose.env` to that unique tag.
Use `ACA_UID=10001`, `ACA_GID=10001` and the verified bridge name
(`ACA_PROXY_NETWORK=aca-reviewer` in the example below). Confirm host ownership
under any Docker user namespace mapping. Use the runtime `.env` file with mode
0600, literal values and a privately provided `ACA_PROVIDER_API_KEY` entry.
The Compose binds provide the two container paths.

```dotenv
ACA_ENVIRONMENT=production
ACA_PROVIDER=gemini
ACA_PAID_CALLS_ENABLED=true
ACA_GEMINI_RELEASE=paid_candidate_standard
ACA_GEMINI_PROFILE=candidate
ACA_GEMINI_CANDIDATE_DATA_AUTHORIZED=true
ACA_MODEL=gemini-3.1-flash-lite
ACA_CADDY_PEER_IP=172.30.114.2
ACA_FIXED_COST_MICROUSD=500000
ACA_GLOBAL_MAX_COST_MICROUSD=5000000
ACA_GLOBAL_MAX_CALLS=100
ACA_MAX_BILLABLE_INPUT_TOKENS=16384
ACA_MAX_BILLABLE_OUTPUT_TOKENS=1000
```

Preserve the read-only profile at `/app/private/candidate.yaml` and the durable
directory at `/app/data` for the database, sidecars and authorization file.
Use the default ceilings for chat, access, validity, body, question and
deadline. The runtime binding must match the configuration used by all owner
CLI containers.

### Prepare trusted ingress

In the candidate Compose service set `restart: "no"`,
`stop_grace_period: 80s`, `read_only: true`, and `tmpfs: ["/tmp"]`. Retain
non-root UID/GID, capability drop, no-new-privileges, private mounts, log
rotation and no `ports` entry. Remove `WEB_CONCURRENCY` to avoid suggesting
that the production process can scale. The built-in launcher always uses
one worker with proxy-header interpretation and access logging disabled.
Use only the dedicated bridge, with HTTPS egress enabled. Preserve the
candidate DNS alias `ai-candidate-agent`. Verify headroom before adopting
the existing 256 MiB and 0.5 CPU limits.

In the main DevOps Compose definition, attach only Caddy to the same external
bridge in addition to its existing `web` membership. Use
`ipv4_address: 172.30.114.2` for Caddy on the bridge and declare it external
with `name: aca-reviewer`. Use a different subnet and matching application
peer if the example conflicts. Apply the following to the existing Caddy
container during the approved change window if it is not already attached.
The declarative Compose change is still needed for a future recreation.

```bash
caddy_container=kamilpietka-devops-caddy-1
docker network ls
ip route
docker network create --driver bridge --subnet 172.30.114.0/28 aca-reviewer
docker network connect --ip 172.30.114.2 aca-reviewer "$caddy_container"
docker network inspect aca-reviewer
```

Stage only this candidate site block in the complete Caddyfile. Keep the
existing service blocks and use Full (strict) and hostname-scoped cache bypass
at Cloudflare.

```caddyfile
ai-candidate-agent.kamilpietka.dev {
    header Strict-Transport-Security "max-age=31536000"
    reverse_proxy ai-candidate-agent:8000 {
        header_up -Forwarded
        header_up -X-Forwarded-*
        transport http {
            response_header_timeout 75s
        }
    }
}
```

The app bases ingress on the real socket peer and an exact Host value. It
does not consult client forwarding headers for identity or trust. Direct
requests from other peers are rejected even with a spoofed Host and forwarding
headers. Keep Caddy access logs free of sensitive headers and bodies.
[Caddy reverse proxy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy)

### Inspect, back up and transition the stopped ledger

From the DevOps checkout after applying the reviewed Compose changes:

```bash
unset ACA_IMAGE ACA_PROXY_NETWORK ACA_UID ACA_GID
aca() {
  docker compose --env-file /opt/ai-candidate-agent/private/compose.env \
    -f ai-candidate-agent/compose.yml -p ai-candidate-agent "$@"
}
owner_ops() {
  aca run --rm --no-deps -T --entrypoint python agent -m candidate_agent.ops "$@"
}
aca config --quiet
aca stop agent
owner_ops inspect-ledger --legacy
```

Verify one lifetime attempt, 50,000 synthetic units, no stop and no paid
reservations. Require a second review before executing the transition. Make
a unique, protected consistent snapshot using the SQLite backup API. The
snapshot includes transcript content and is subject to the same disposal
deadline. Record the stop marker separately if present and halt rollout if
either stop indicator is set.

```bash
backup_name="agent-pre-m6a-$(date -u +%Y%m%dT%H%M%SZ).db"
aca run --rm --no-deps -T --entrypoint python agent -c '
import os, sqlite3, sys
from contextlib import closing
name = "/app/data/" + sys.argv[1]
os.close(os.open(name, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
with closing(sqlite3.connect("file:/app/data/agent.db?mode=ro", uri=True)) as src:
    with closing(sqlite3.connect(name)) as backup:
        src.backup(backup)
        assert backup.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
' "$backup_name"

owner_ops transition-paid --expected-calls 1 --expected-synthetic-units 50000
owner_ops inspect-ledger
```

The post-transition summary must show a ledger ID, one lifetime attempt,
one synthetic attempt, 50,000 historical units, zero paid attempts, zero paid
micro-USD, stop false and inactive worker. The CLI validates schema, integrity,
foreign keys and accounting reconciliation under the selected mode. To
independently compare preserved history on the stopped database:

```bash
aca run --rm --no-deps -T --entrypoint python agent -c '
import sqlite3, sys
from contextlib import closing
with closing(sqlite3.connect("file:/app/data/agent.db?mode=ro", uri=True)) as db:
    db.execute("ATTACH DATABASE ? AS old", ("file:/app/data/" + sys.argv[1] + "?mode=ro",))
    for table in ("attempts", "credentials", "question_audit", "budget", "rate_events"):
        assert not db.execute(f"SELECT * FROM main.{table} EXCEPT SELECT * FROM old.{table}").fetchall()
        assert not db.execute(f"SELECT * FROM old.{table} EXCEPT SELECT * FROM main.{table}").fetchall()
    assert db.execute("SELECT count(*) FROM paid_attempts").fetchone() == (0,)
    print("history preserved")
' "$backup_name"
```

### Authorize, start and check ingress

Use a fresh authorization on every deployment or clean restart. Clear an old
protected nonce file only after stopping the service. When the CLI issues a
new authorization the old digest is replaced. A saved nonce file is inert
after successful startup and can be removed then.

```bash
sudo rm -f /opt/ai-candidate-agent/data/paid-startup
owner_ops authorize-paid-start --active-paid-billing --prepaid-usd-5 \
  --automatic-reload-disabled --project-cap-usd-5 --output /app/data/paid-startup
aca up -d --no-build --pull never agent
agent_id=$(aca ps -q agent)
test -n "$agent_id"
docker inspect --format 'restart={{.HostConfig.RestartPolicy.Name}} ports={{json .HostConfig.PortBindings}}' "$agent_id"
docker port "$agent_id"
owner_ops inspect-ledger
```

Require restart `no`, empty host port bindings, worker active and unchanged
usage. Verify the bridge contains only Caddy and this agent. On the VPS,
confirm the mounted Caddyfile source and set `live_caddyfile` to that
verified absolute path. Stage the complete approved configuration as
`./Caddyfile.m6a` with unrelated blocks preserved. Use a protected copy of the
current file for rollback and verify there were no concurrent config changes.

```bash
umask 077
caddy_work=$(mktemp -d)
sudo cat "$live_caddyfile" > "$caddy_work/previous"
docker exec "$caddy_container" cat /etc/caddy/Caddyfile | cmp - "$caddy_work/previous"
diff -u "$caddy_work/previous" ./Caddyfile.m6a
docker exec -i "$caddy_container" sh -c 'umask 077; cat > /tmp/aca-m6a.Caddyfile' < ./Caddyfile.m6a
docker exec "$caddy_container" caddy validate --config /tmp/aca-m6a.Caddyfile --adapter caddyfile
sudo tee "$live_caddyfile" < ./Caddyfile.m6a >/dev/null &&
  docker exec "$caddy_container" caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile &&
  docker exec "$caddy_container" caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile
```

After DNS and TLS preflight, run only read-only verification:

```bash
host=ai-candidate-agent.kamilpietka.dev
curl -fsS --max-time 15 --resolve "$host:443:$origin_ip" "https://$host/v1/health"
curl -fsS --max-time 15 "https://$host/v1/health"
test "$(curl -sS --max-time 15 -o /dev/null -w '%{http_code}' "https://$host/v1/access")" = 401
docker inspect --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$agent_id"
docker network inspect aca-reviewer
./scripts/health-check.sh
owner_ops inspect-ledger
```

From an authorized external machine confirm `curl --max-time 5
"http://$origin_ip:8000/v1/health"` cannot connect. From the VPS, a direct
request to the inspected container bridge IP with the correct Host and a
spoofed `X-Forwarded-For: 172.30.114.2` must get 503 or be unreachable.
The TLS health check through Caddy must succeed. Verify cache bypass and
`Cache-Control: no-store`. Inspect memory, CPU and OOM behavior without
running inference.

### Credentials and teardown

Issue only the initial allocation and transfer the respective files securely.
Stay within three separately authorized owner acceptance attempts before
releasing the five-attempt reviewer credential. Credential replacement does
not extend the global eight-attempt ceiling.

```bash
umask 077
owner_ops create-token --valid-days 7 --max-calls 3 > owner-token.json
owner_ops create-token --valid-days 7 --max-calls 5 > reviewer-token.json
owner_ops list-tokens
owner_ops inspect-ledger
```

For rollback, stop only this service and remove the candidate route or
restore the saved full file when no unrelated change has intervened. Restore
only candidate DNS and edge settings. Keep the latest ledger plus sidecars and
stop marker. Legacy images cannot open this migrated schema. Leave the service
stopped until an approved compatible image, trusted ingress and fresh
authorization are available. Never reinitialize or roll back the database to
a stale copy.

```bash
aca stop agent
sudo tee "$live_caddyfile" < "$caddy_work/previous" >/dev/null &&
  docker exec "$caddy_container" caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile &&
  docker exec "$caddy_container" caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile
./scripts/health-check.sh
owner_ops inspect-ledger
```

At actual evaluation closure stop the service and record the time in UTC.
Revoke credentials using IDs from `list-tokens`. Repeat the purge at or
before the seven-day disposal deadline. For databases that may retain rows in
free pages or WAL, checkpoint and compact while stopped, then verify both
zero due transcripts and unchanged ledger totals. Securely dispose of
controlled backups, exports, snapshots and credential handoff files by the same
deadline in accordance with the storage medium. Google retention is separate.

```bash
aca stop agent
owner_ops revoke-token --id "$owner_credential_id"
owner_ops revoke-token --id "$reviewer_credential_id"
owner_ops purge-audit --evaluation-closed-at "$closed_at_utc"
# At the recorded disposal deadline, run both commands below while stopped.
owner_ops purge-audit --evaluation-closed-at "$closed_at_utc"
aca run --rm --no-deps -T --entrypoint python agent -c '
import sqlite3
from contextlib import closing
with closing(sqlite3.connect("file:/app/data/agent.db?mode=rw", uri=True)) as db:
    assert db.execute("SELECT count(*) FROM question_audit").fetchone() == (0,)
    assert db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] == 0
    db.execute("VACUUM")
    assert db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] == 0
'
owner_ops inspect-ledger
```

## Verification

The final focused run passed 268 tests with zero failures and zero skips.
The single corrected full run passed 534 tests with zero failures and zero
skips. Both emitted the existing Starlette warning for a deprecated AnyIO
alias. Earlier focused runs found startup, mock request and legacy SQLite
lock regressions, which were corrected before these final runs.

The tests used Ubuntu 22.04.5 LTS on Linux 6.8.0-149-generic x86_64,
CPython 3.13.18, SQLite 3.54.1, pytest 9.0.2, FastAPI 0.128.2,
Starlette 0.50.0, AnyIO 4.16.0, Uvicorn 0.48.0, Pydantic 2.13.5 and
google-genai 3.7.0. Runs used synthetic profiles and disposable ledgers with
mocked Gemini networking. The managed sandbox stalls TestClient's local
event loop, so completed runs used the same virtual environment outside that
sandbox. Termination was verified using a mocked exit.

The isolated offline wheel contained both SQLite schemas and the UI assets.
All 12 shell blocks passed Bash syntax checks. Docker Compose v5.8.1 resolved
the proposed candidate settings with a synthetic environment and verified
no published ports, no restart, the dedicated bridge and mount isolation.
The local Docker daemon denied access, so the Docker image build, engine
network behavior and Caddy validation remain deployment checks. The provider
account, actual VPS, TLS and application startup against the real ledger were
outside this implementation. The actual profile and ledger were left untouched.
