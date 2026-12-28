# Paddle sandbox and live billing

Each backend deployment uses exactly one Paddle environment. `PADDLE_ENVIRONMENT` defaults to `sandbox`; live checkout additionally requires `PADDLE_LIVE_CHECKOUT_ENABLED=true`, matching live credentials and price IDs, and owner-approved execution caps. Paddle stores payment methods. The Sturdy backend stores only customer, subscription, transaction, and refund metadata; never collect or store card details in Sturdy. Keep private API and webhook secrets in Render only; Vercel receives only the public Paddle client token.

## Price setup

Create four distinct monthly recurring prices for each Paddle environment. To offer yearly billing, also create four distinct yearly recurring prices in that same environment:

- Trial Standard and Trial Pro (monthly, and yearly if offered): set `trial_period.interval=day`, `trial_period.frequency=7`, `trial_period.requires_payment_method=true`, and `trial_period.unit_price=null` for a free trial. Paddle collects a payment method, creates a `trialing` subscription, and charges the displayed recurring amount at trial end unless the customer cancels.
- Paid Standard and Paid Pro (monthly, and yearly if offered): use the plan's matching billing interval and recurring amount, with no `trial_period`. The backend selects these prices after the organization has used its one trial.
- For yearly prices, charge 80% of twelve monthly payments. At the current monthly prices, that is `$470.40/year` for Standard and `$1,238.40/year` for Pro; the effective monthly rates are `$39.20` and `$103.20`.

Paddle determines whether a subscription is trialing and its billing interval from the price used. The four monthly IDs must be different; when yearly billing is enabled, all four yearly IDs must also be distinct from each other and the monthly IDs. All configured IDs must belong to the same environment. Annual checkout remains unavailable until all four annual IDs are set. The in-trial plan/interval switch updates the existing Paddle subscription with no proration; it does not create another checkout. The UI previews the recurring amount before asking for confirmation.

## Sandbox configuration

Use the Paddle sandbox account and products for non-charging checks:

- Backend: `PADDLE_ENVIRONMENT=sandbox`, `PADDLE_API_URL=https://sandbox-api.paddle.com`, a sandbox API key beginning `pdl_sdbx_apikey_`, sandbox monthly `PADDLE_STANDARD_TRIAL_PRICE_ID`, `PADDLE_PRO_TRIAL_PRICE_ID`, `PADDLE_STANDARD_PRICE_ID`, and `PADDLE_PRO_PRICE_ID`, plus the sandbox notification destination's `PADDLE_WEBHOOK_SECRET`. To test annual billing, also set all four `PADDLE_*_ANNUAL*_PRICE_ID` variables.
- The backend API key needs `transaction.write` for checkout, `subscription.read` and `subscription.write` for previews/plan changes/cancellation, and `adjustment.write` for refund requests.
- Frontend: set `NEXT_PUBLIC_PADDLE_ENVIRONMENT=sandbox` and the public sandbox client token beginning `test_`.
- Configure the notification destination to `POST` to `https://<backend-host>/billing/webhook`; subscribe to all applicable subscription lifecycle events, `transaction.completed`, `adjustment.created`, and `adjustment.updated`. Use Paddle's webhook simulator; no live checkout or refund is needed for code tests.

## Live configuration — do not enable until approved

Live configuration requires completed Paddle review and owner-approved plan prices, monthly execution caps, policies, and support operations. The current offer is Standard at `$49/month` and Pro at `$129/month`; yearly billing is 20% off the corresponding twelve-month total.

1. Create/confirm the four monthly Live prices described above and copy their Live price IDs. To offer yearly billing, create and copy the four annual Live price IDs too, at the approved 20%-discounted annual totals. Choose positive monthly execution caps for each plan, with Pro strictly higher than Standard; the backend requires the four monthly IDs and, independently, will enable annual billing only when all four distinct annual IDs are configured.
2. In Render's backend `sturdy-api` Environment, set `PADDLE_ENVIRONMENT=live`, `PADDLE_API_URL=https://api.paddle.com`, the private Live `PADDLE_API_KEY` (`pdl_live_apikey_...`) with the permissions above, the Live notification destination's `PADDLE_WEBHOOK_SECRET`, all four monthly price IDs, and, if offering yearly billing, `PADDLE_STANDARD_ANNUAL_TRIAL_PRICE_ID`, `PADDLE_PRO_ANNUAL_TRIAL_PRICE_ID`, `PADDLE_STANDARD_ANNUAL_PRICE_ID`, and `PADDLE_PRO_ANNUAL_PRICE_ID`. Also set `PADDLE_STANDARD_EXECUTION_LIMIT` and `PADDLE_PRO_EXECUTION_LIMIT`. Keep `PADDLE_LIVE_CHECKOUT_ENABLED=false` until the deployment and account are ready.
3. In the matching Vercel frontend environment, set `NEXT_PUBLIC_PADDLE_ENVIRONMENT=live` and the public Live client token beginning `live_`. Never add the Paddle API key or webhook secret to Vercel or any `NEXT_PUBLIC_*` variable. Redeploy Vercel after changing public build-time variables.
4. Configure the Paddle Live notification destination to `POST` to `https://sturdy-api.onrender.com/billing/webhook`, with its Live secret. Subscribe to subscription lifecycle events, `transaction.completed`, `adjustment.created`, and `adjustment.updated`; monitor delivery and retry status.
5. Apply `supabase/migrations/202612230001_paddle_live_safety.sql` followed by `supabase/migrations/202612240001_trial_signup_refunds.sql` to the intended project only after explicit approval and successful database-test validation. Deploy matching backend/frontend code before enabling checkout.
6. During an owner-led manual checkout, inspect Paddle's displayed plan, trial end, amount, currency, billing interval, and taxes before confirming. Verify the subscription and webhook delivery in Paddle and Settings. Do not use real customer accounts or initiate refunds as agent validation.

## Cancellation, refunds, and entitlement safeguards

Trial cancellation is immediate and prevents conversion. Paid cancellation stops the next renewal while access normally continues through the paid period. Cancellation within 48 hours of any successful charge, including a renewal, automatically submits one full refund request for that transaction. Paddle may leave a Live refund `pending_approval`, approve it, or reject it. Sturdy pauses workflow execution only after an approved refund event; a rejected request leaves the scheduled cancellation in effect. The voluntary two-day policy does not limit mandatory consumer rights.

Paid transaction events are recorded idempotently; refund requests are reserved against the exact transaction before calling Paddle, and duplicate/out-of-order adjustment webhooks cannot replay a refund. Keep the Render API available and monitor webhook delivery: Paddle retries failed notifications, while the handler processes them synchronously. Verify the production service's current plan/idle behavior before relying on Live billing.

No live credentials, checkout, charge, or refund were used in code-level tests. Local Supabase testing remains unavailable while Docker/Podman are missing; both Paddle migrations must pass the database test suite before any hosted application. Do not switch production between Sandbox and Live to test; use local or dedicated isolated Sandbox resources.