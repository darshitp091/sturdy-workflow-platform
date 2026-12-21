# Sturdy-v1 AI integration

## Provider and model configuration

Sturdy-v1 is the product name for AI-assisted features; it is not a separately trained or fixed model. The workflow drafting endpoint currently calls AnyRouter's OpenAI-compatible Chat Completions API from the backend only:

- API endpoint: `https://anyrouter.dev/api/v1/chat/completions`
- Model route: `anyrouter/free` by default; this is a router alias and may select different upstream models.
- Backend-only settings: `SUPPORT_AI_API_KEY`, `SUPPORT_AI_MODEL`, `SUPPORT_AI_API_URL`, and `SUPPORT_AI_ENABLED`.
- Keep `SUPPORT_AI_ENABLED=false` until the provider account, current terms, model eligibility, and privacy handling have been reviewed. The API key must never be placed in a browser variable or sent to the frontend.

To configure a local test, create a private AnyRouter key in its dashboard and add it to the ignored `backend/.env`; set the model to `anyrouter/free` and enable the flag only after reviewing the data and model limitations below. Render requires its own separate server-side environment configuration; local `.env` values are not copied automatically. No provider key is committed by this change.

## Free model availability is not an unlimited guarantee

AnyRouter's current documentation describes `anyrouter/free` as a best-available free model route. It also says eligibility may require a qualifying account state (the current guide lists a $5 top-up, Go or higher, or a donated key); its Go guide currently describes 10,000 free requests per day. These terms, model availability, per-model behavior, and limits may change. Do not buy a top-up or subscription without explicit budget approval. AnyRouter's Terms describe free-model and shared-key-pool use as at-your-own-risk, and say upstream models produce the outputs. Draft requests require JSON output and disable reasoning, and set a zero prompt/completion price ceiling; the router must not fall back to paid or incompatible candidates. A free route can still be unavailable or rate-limited, so Sturdy surfaces a recoverable error rather than charging or fabricating a draft.

## Workflow assistant boundaries

- `GET /ai/status` requires an authenticated workspace member and reports only the actions available in the deployment.
- `POST /ai/workflow-drafts` is authenticated, workspace-scoped, limited to 2,000 prompt characters, requires explicit disclosure acceptance, and is rate-limited per user in the API process.
- The prompt may include configured app names, registered/runnable operation labels, and a workspace-level connected/not-connected flag; it never includes account names, connection IDs, integration IDs, or credentials.
- The model returns one structured proposal: `ready` with keyed nodes and typed-port connections, `needs_clarification` with focused questions, or `unsupported` with a specific limitation and no graph. Temporary model keys are replaced with server-generated UUIDs; node positions are laid out by graph depth.
- Draft calls require a JSON-object response and `reasoning_effort=none`; model output is still untrusted and must pass Sturdy's registered-node/config/port validator. Validation rejects unknown nodes or config keys, secret-like values, invalid handles, incompatible ports, cycles, disconnected graphs, and incomplete declared branch/join paths. At most one repair is allowed, and it receives only sanitized error codes plus graph structure—not config values.
- The model has no tools and cannot call Nango, providers, arbitrary URLs, code, the execution queue, or Supabase. It cannot connect accounts, save/publish versions, or run workflows. The result remains an editable draft; the user explicitly chooses account setup, save, and run.
- The composer lists the actions currently available in that workspace. Edit Fields emits one configured literal value; it does not transform or summarize incoming data. Example prompts are limited to that capability and any currently runnable app operation.
- When a request names an app, Sturdy uses only that app's configured, currently runnable operation. If any requested app/action or trigger is unavailable, the assistant explains the blocker and returns no partial graph; it never substitutes an app or drops a requested step.
- A supported app operation may appear in a draft while its account is disconnected. The response includes a per-node `Needs connection` or setup notice without account identifiers; the user must open Configure, initiate OAuth, choose an account, and approve provider permissions. Generation does not start authentication.
- Data mapping from prior nodes is not supported by the current operation set. Requests that depend on dynamic values, ambiguous mappings, or unspecified required content receive a clarification response rather than an invented mapping. The API makes one graph per request; `max_drafts` is retained only for request compatibility and does not produce multiple automations.
- Google Sheets and Slack nodes are offered only when restricted egress is configured. The worker must still have the private Docker network and proxy available; actual connected execution requires staging validation.

## Data, privacy, and copyright

Workflow drafting sends the user's redacted prompt, fixed Sturdy instructions, and minimized workspace app metadata (configured app names, safe operation labels, and provider-level connection status). It excludes user/account identities, connection or integration IDs, and credentials. Avoid entering customer records, payment data, confidential text, or sensitive personal information anyway. Separately, when an authorized staff member requests support assistance, message bodies from the selected ticket are sent after best-effort redaction of common email, phone, URL, and credential-assignment patterns; that redaction is not guaranteed to catch every sensitive value. AnyRouter and its current upstream providers may apply different processing, logging, retention, and model-training terms; Sturdy does not promise zero retention or claim that all upstreams have identical policies. Recheck the live [AnyRouter privacy policy](https://anyrouter.dev/privacy) and [terms](https://anyrouter.dev/terms) before enabling real user data.

The public [`/ai-usage`](../frontend/app/ai-usage/page.tsx) notice identifies AnyRouter and upstream routing, explains draft review, and states that outputs are not guaranteed original, unique, or copyright-cleared. Mentioning AnyRouter is transparency; attribution does not itself confer a license or prevent a copyright claim. Users remain responsible for reviewing AI output and rights before use. This disclosure is not a substitute for legal review or comprehensive Terms of Service/Privacy Policy.

## References

- [AnyRouter API overview](https://anyrouter.dev/docs/api-reference/overview)
- [AnyRouter quickstart](https://anyrouter.dev/docs/getting-started/quickstart)
- [AnyRouter model and free-route guide](https://anyrouter.dev/docs/guides/cline)
- [AnyRouter privacy](https://anyrouter.dev/privacy)
- [AnyRouter terms](https://anyrouter.dev/terms)