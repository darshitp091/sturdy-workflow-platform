# Paddle sandbox billing

Sturdy uses the Paddle sandbox API only. The backend refuses non-sandbox API URLs and API keys, and every billing status response reports `live_checkout_enabled: false`. Do not add a production Paddle key, production price ID, or production client token to this preview.

## Configuration

Set these values only after the Paddle sandbox account and products exist:

- Backend: `PADDLE_ENVIRONMENT=sandbox`, `PADDLE_API_URL=https://sandbox-api.paddle.com`, a sandbox `PADDLE_API_KEY`, the Paddle notification destination's `PADDLE_WEBHOOK_SECRET`, and `PADDLE_STANDARD_PRICE_ID` / `PADDLE_PRO_PRICE_ID`.
- Frontend: `NEXT_PUBLIC_PADDLE_CLIENT_TOKEN` must be a sandbox client token beginning with `test_`; the Settings page initializes Paddle.js with the sandbox environment.
- Configure the Paddle sandbox notification destination to `POST` to `/billing/webhook` and subscribe to Paddle subscription lifecycle events. Store the destination secret only in the backend.

The API creates a sandbox transaction for the selected tenant and plan and returns only its transaction ID to Paddle.js. It does not expose Paddle customer IDs, provider API keys, or the webhook secret to the browser. Subscription events are verified against the raw request body and a five-minute timestamp window; a service-role-only Postgres function atomically records each event, upserts its subscription entitlement, updates the organization plan, writes an audit entry, and marks the event processed.

## Entitlement and approval gates

Workflow starts and replays increment the organization/month usage counter in the same transaction that queues the execution. A non-null approved subscription `execution_limit` is enforced before a run is created. Trial and plan limits remain `NULL` until the owner approves numeric caps; the UI labels this as pending and does not invent a quota. The current `$99` / `$199` prices remain preview copy, and live charging has no enable path in this build.

No Paddle sandbox credentials, product IDs, client token, or live payment methods were used during local verification. The forward-only billing migration must be validated on the dedicated Supabase project before enabling the sandbox variables.