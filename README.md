# Sturdy

[![Sturdy CI](https://github.com/darshitp091/sturdy-workflow-platform/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/darshitp091/sturdy-workflow-platform/actions/workflows/ci.yml)
[![Website](https://img.shields.io/badge/website-usesturdy.online-3157d5)](https://www.usesturdy.online)

Sturdy is a workflow automation platform with an AI-assisted builder. People can draft, review, and manage connected workflows through a web workspace; execution and integration capabilities are explicitly validated by the application.

## Product scope

- Build and version workflows in a visual editor, inspect execution history, and review step-level results.
- Draft workflows from natural-language prompts. Generated workflows are drafts for people to inspect; AI does not silently save or execute them.
- Use supported integration actions and bounded step-to-step data mappings. A listed or connectable app is not necessarily runnable; see the in-product availability state and the action contract in the code.
- Use organization-managed AI provider credentials for supported workflow AI nodes. Builder prompts and user-key workflow nodes are separate features.
- Manage subscriptions through the billing integration. Local development and automated tests must use isolated test configuration; do not use Live billing for routine checks.

## Architecture

| Area | Technology | Location |
|---|---|---|
| Web application | Next.js, React, TypeScript | `frontend/` |
| API | FastAPI, Python | `backend/app/` |
| Execution worker | RQ, Redis, short-lived Docker sandbox | `backend/worker/` |
| Authentication and persistence | Supabase Auth, PostgreSQL, Row Level Security | `supabase/` |
| Integration connections | Nango and narrowly registered workflow actions | `backend/app/`, `frontend/lib/` |
| CI and deployment workflows | GitHub Actions | `.github/workflows/` |

## Repository map

- `frontend/` — public website, authentication, workspace, workflow editor, and billing UI.
- `backend/` — API routes, authorization, AI drafting, integration contracts, and billing/webhook logic.
- `backend/worker/` — isolated workflow execution runtime.
- `supabase/` — database migrations, Auth email templates, and database/RLS tests.
- `docs/` — deployment, provider, billing, and operations guidance.

## Local development

Use the checked-in environment templates as a starting point and supply only local or dedicated test-project values. Never copy production secrets into a local file that may be shared, logged, or committed. The local Supabase stack requires Docker Desktop or another supported container runtime.

1. Install Node.js 22, Python 3.12, the Supabase CLI, and Docker.
2. From the repository root, start the isolated Supabase stack with `supabase start`; read its generated local values with `supabase status`.
3. Copy `backend/.env.example` to `backend/.env` and `frontend/.env.example` to `frontend/.env.local`, then configure the local Supabase URL and public key. Set `SUPABASE_SECRET_KEY` in `backend/.env` to the local secret/service-role key shown by `supabase status`; keep it in the backend environment only.
4. Follow the worker-specific guidance in [`docs/cloud-worker-setup.md`](docs/cloud-worker-setup.md) only if you are setting up an execution worker; it describes cloud infrastructure and is not required for frontend checks.

For focused checks:

```powershell
py -3.12 -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install -e 'backend[dev]'
.\backend\.venv\Scripts\python.exe -m pytest -q backend/tests
```

```powershell
Set-Location frontend
npm ci
npm run lint
npm run test:seo
npm run test:readability
npm run build
```

The CI workflow also runs integration-specific frontend checks and applies/tests all Supabase migrations in an isolated local stack. Check `frontend/package.json` for the complete frontend test-script list.

## Security and contributions

Do not commit `.env` files, API keys, access tokens, webhook secrets, customer data, or authenticated browser state. Report suspected vulnerabilities privately using GitHub's **Report a vulnerability** flow; see [`SECURITY.md`](SECURITY.md). For routine changes, read [`CONTRIBUTING.md`](CONTRIBUTING.md) and open a pull request against `main`.

No certification, uptime guarantee, or universal integration compatibility is implied by this repository. Check current code, feature availability, and deployment configuration before relying on a capability.