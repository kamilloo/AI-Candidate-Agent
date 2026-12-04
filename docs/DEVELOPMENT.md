# Local development

## M0 foundation (not a deployable service)

The approved v1.4 requirements, architecture and implementation plan remain authoritative. M0 provides configuration, package setup, request-correlation primitives and an offline provider fixture. No HTTP application, credential management, database accounting, CV loader or paid provider integration exists yet. Production configuration deliberately fails closed until those controls are implemented and verified.

## Setup

Use Python 3.12 or 3.13 (3.13.5 was used for the initial verification).

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[test]'
python -m pytest -q -rs
```

All ordinary tests use synthetic data and the fake provider. Do not supply real credentials. The example profile is fictional and must never be deployed as candidate evidence. The real CV, profile, database and secrets remain outside Git.

Settings use the `ACA_` environment prefix. `.env.example` contains non-secret development settings. Local dotenv files are opt-in (`load_settings(env_file=Path('.env'))`); process environment variables take precedence. Production will use privately injected environment variables. `load_settings()` converts invalid configuration into a generic startup error without exposing validation inputs. M0 does not allow enabling paid calls even if a model, cost bound or key is supplied.

The first local verification used the already installed dependencies. Full dependency resolution and real structlog output must be verified in an environment with package access: a skipped mandatory test is not a pass. The pinned google-genai and structlog versions are provisional until installation and integration testing. No new framework was substituted.

## Early deployment checks (read-only; owner executes on existing VPS)

```sh
cat /etc/os-release
python3 --version
nproc
free -h
df -h /opt
docker --version
docker compose version
docker ps
caddy version
sudo systemctl status caddy --no-pager
sudo ss -ltnp
```

Verify available memory/disk, host vs container Caddy, free loopback port (proposed 8001), local persistent writable storage, private read-only YAML mount, secret injection, outbound provider HTTPS, Cloudflare DNS/edge/TLS, no-store behavior and proxy timeouts above the 60-second app deadline. These checks do not authorize deployment or changes to the portfolio. Follow the operational runbook in `IMPLEMENTATION_PLAN.md` during M6.

## Paid-provider release gate

Research candidate (not selected or enabled): `gemini-3.1-flash-lite`. Google publishes text input $0.25 and output including thinking $1.50 per million tokens for standard paid requests, and model limits of 1,048,576 input and 65,536 output tokens. Sources reviewed 2026-12-04: [model](https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-lite), [pricing](https://ai.google.dev/gemini-api/docs/pricing), [SDK](https://googleapis.github.io/python-genai/).

The advertised context limits are not the proposed application billing caps. As an illustrative conditional calculation, 16,384 billable input tokens and 1,000 total billable output tokens would cost 5,596 micro-USD per request at those rates, or $0.5596 for 100 attempts, assuming no additional charges. These bounds have NOT been established for the final request or endpoint. Do not write this illustrative amount into the production budget. M2B must verify model availability, full request token bounds (including system instructions and schema), thinking/output limits, all additional charges, one-attempt SDK behavior, provider privacy/retention terms and applicable current pricing. Do not perform live calls without owner authorization and the persistent M1 controls. Keep paid mode disabled if any bound is not defensible.
