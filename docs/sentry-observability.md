# Sentry observability and remediation gates

## Runtime instrumentation

Next.js initializes Sentry on the client, server, edge runtime, request-error hook, and root error boundary. FastAPI and the RQ worker initialize the Python SDK when `SENTRY_DSN` is present; the restricted egress proxy uses the same server-side DSN. No SDK sends events when the DSN is empty. Source-map upload is enabled only during a build with `SENTRY_AUTH_TOKEN`, `SENTRY_ORG`, and `SENTRY_PROJECT` present.

The before-send scrubbers remove request bodies, cookies, query strings, user PII, common email/credential patterns, URL query/fragment data, and stack-frame local variables. Do not put customer payloads or credentials in custom Sentry tags. Sentry remains an external prerequisite and no live DSN was configured during local verification.

## Signed event intake

`POST /sentry/webhook` accepts only a valid raw-body HMAC-SHA256 `Sentry-Hook-Signature`, an allowlisted Sentry project ID, and a bounded event body. It stores a small scrubbed event record rather than the raw payload, de-duplicates by project and event ID, and enqueues it to the separate `sentry-triage` RQ queue. The worker must be running and listening on that queue. `SENTRY_WEBHOOK_ENABLED=false`, an empty signing secret, or an empty project allowlist keeps intake closed.

`AI_REMEDIATION_ENABLED` defaults to false. When enabled with the AI credentials and GitHub App installation settings, the worker may read one allowlisted backend Python file from the configured repository's `staging` branch, generate a replacement, reject detected credentials/PII or invalid Python syntax, write only to an `ai/sentry-*` branch, and open a **draft** PR targeting `staging`. It never writes to the production branch. This path requires GitHub App `Contents: read/write` and `Pull requests: write` permissions scoped to the Sturdy repository; the PR must pass CI and receive human review before it is merged to staging. No live AI or GitHub App credentials were available to exercise this branch/PR path.

## CI, staging, and production

`.github/workflows/ci.yml` runs backend tests/compilation plus frontend lint/build. The staging preview workflow is gated by the `STAGING_DEPLOY_ENABLED` repository variable and Vercel staging credentials. Production deployment is a separate manual workflow restricted to the `staging` branch and `PRODUCTION_PROMOTION_ENABLED`; configure GitHub’s `production` environment to require a human reviewer. No workflow pushes an AI-generated change to the production branch.