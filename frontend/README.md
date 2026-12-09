# Sturdy web app

Next.js and TypeScript product UI for Sturdy, including public pages, Supabase authentication, the workspace dashboard, workflow list/editor, run history, integrations, and settings.

## Configure local services

Start Supabase from the repository root (Docker Desktop must be running):

```powershell
supabase start
```

For a fresh local database, run `supabase db reset` after `supabase start` to apply the project migrations. This resets local database data. Read the local public keys from `supabase status`. Copy `.env.example` to `.env.local`, then set `NEXT_PUBLIC_SUPABASE_URL` and `NEXT_PUBLIC_SUPABASE_ANON_KEY` to the values reported by Supabase. Never put a service-role key in the frontend.

Copy `backend/.env.example` to `backend/.env`. Set the Supabase URL, anon key, service-role key (backend/worker only), and Redis URL from your local services. The API uses the anon key with each user’s bearer token, so Postgres RLS remains active.

Install the backend package and worker dependencies from the repository root:

```powershell
.\backend\.venv\Scripts\python.exe -m pip install -e 'backend[dev]'
```

Build the restricted execution image and start Redis from the repository root:

```powershell
docker build --tag sturdy-runner:local backend/worker
docker run --detach --name sturdy-redis --publish 6379:6379 redis:7-alpine
```

In a separate terminal, start the worker from `backend`:

```powershell
.\.venv\Scripts\python.exe -m app.worker
```

Start the API from the repository root:

```powershell
.\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload
```

Then, in `frontend`, install dependencies and start the web app:

```powershell
npm install
npm run dev
```

Open `http://localhost:3000`. Email/password signup and Google OAuth are available when enabled in Supabase; configure Google credentials in the Supabase Auth provider settings to use Google sign-in.

For a browser smoke check, keep the production frontend running, install Playwright for Python with Chromium available, then run `python scripts/smoke_ui.py` from `frontend`.

Workflow records and immutable versions are stored through FastAPI and Supabase. The manual-run path uses RQ and one short-lived Docker container per execution with no network, a read-only root filesystem, a non-root user, and CPU/memory/PID/time limits. This first runner supports only `Manual trigger` → `Set a value`; failed runs can be replayed against the original version and trigger payload, but single-step replay and streaming batches are not implemented yet. Other integrations, custom code, Nango credential connections, Stripe billing, scheduled/webhook triggers, and Electron are also pending. SOC 2/GDPR certification is not claimed.