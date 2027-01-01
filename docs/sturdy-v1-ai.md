# Sturdy-v1 AI integration

## Provider and model configuration

Sturdy-v1 is the product name for AI-assisted features; it is not a separately trained or fixed model. AI requests use a backend-configured OpenAI-compatible provider and support both Chat Completions and Responses:

- Default API base URL: `https://bansos.gratis/v1` (provided by the project owner; confirm the provider is reachable and review its terms before enabling).
- Default model: `gpt-6.2-sol`.
- Backend-only settings: `SUPPORT_AI_API_KEY`, `SUPPORT_AI_MODEL`, `SUPPORT_AI_API_URL`, `SUPPORT_AI_API_FORMAT`, and `SUPPORT_AI_ENABLED`.
- Set `SUPPORT_AI_API_FORMAT=chat_completions` to call `/chat/completions`, or `SUPPORT_AI_API_FORMAT=responses` to call `/responses`.
- Keep `SUPPORT_AI_ENABLED=false` until the provider account, current terms, model availability, and privacy handling have been reviewed. The API key must never be placed in a browser variable or sent to the frontend.

For deployment, configure these variables in the backend service's private environment settings (Render → `sturdy-api` → Environment); do not commit a key or put it in a Vercel/browser variable. The key is never returned by the API. Confirm the URL and model against the provider account before enabling AI.

## Provider compatibility and availability

The provider must implement the selected OpenAI-compatible endpoint and return a compatible response. Chat Completions is the default; Responses uses the `/responses` route and translates the configured prompts and JSON output-format request to the Responses payload. Model availability, pricing, limits, and support for structured output depend on the configured provider and model. Sturdy does not silently switch providers or models after a request fails.

## Workflow assistant boundaries

- `GET /ai/status` requires an authenticated workspace member and reports only the actions available in the deployment.
- `POST /ai/workflow-drafts` is authenticated, workspace-scoped, limited to 2,000 prompt characters, requires explicit disclosure acceptance, and is rate-limited per user in the API process.
- The prompt may include configured app names, registered/runnable operation labels, and a workspace-level connected/not-connected flag; it never includes account names, connection IDs, integration IDs, or credentials.
- The model returns one structured proposal: `ready` with keyed nodes and typed-port connections, `needs_clarification` with focused questions, or `unsupported` with a specific limitation and no graph. Temporary model keys are replaced with server-generated UUIDs; node positions are laid out by graph depth.
- Draft calls request a JSON-object response; model output is still untrusted and must pass Sturdy's registered-node/config/port validator. Validation rejects unknown nodes or config keys, secret-like values, invalid handles, incompatible ports, cycles, disconnected graphs, and incomplete declared branch/join paths. At most one repair is allowed, and it receives only sanitized error codes plus graph structure—not config values.
- The model has no tools and cannot call Nango, providers, arbitrary URLs, code, the execution queue, or Supabase. It cannot connect accounts, save/publish versions, or run workflows. The result remains an editable draft; the user explicitly chooses account setup, save, and run.
- The composer keeps its interface focused and does not display an operation or app inventory; the drafting service still uses the authenticated workspace's current runnable capabilities. Example prompts use the manual trigger and Edit Fields, which emits one configured literal value from the empty manual-run input. Other operations may be drafted only when the backend reports them runnable for that workspace.
- When a request names an app, Sturdy uses only that app's configured, currently runnable operation. If any requested app/action or trigger is unavailable, the assistant explains the blocker and returns no partial graph; it never substitutes an app or drops a requested step.
- A supported app operation may appear in a draft while its account is disconnected. The response includes a per-node `Needs connection` or setup notice without account identifiers; the user must open Configure, initiate OAuth, choose an account, and approve provider permissions. Generation does not start authentication.
- Built-in data operations are `logic.filter` (list of records; text-based equals/not-equals/contains or field-presence checks), `data.sort` (one consistent scalar type; null/missing values last), `data.limit` (list, 0–1,000 items), and `data.rename_fields` (object or list of objects; refuses to overwrite a target field). They do not provide dynamic expressions, branching, or loops; only use them when the preceding step's output shape is known.
- Arbitrary expressions and general field references are not supported. On allowlisted node fields, a bounded JSON Pointer reference may read only from the directly connected previous node's output; malformed, unconnected, or unsupported target-field references are rejected. The AI must not invent a data source or assume an unavailable payload shape. Requests that depend on unavailable sources, ambiguous mappings, or unspecified required content receive a clarification response. The API makes one graph per request; `max_drafts` is retained only for request compatibility.
- Google Sheets and Slack nodes are offered only when restricted egress is configured. The worker must still have the private Docker network and proxy available; this guide does not certify production connected-account execution. Staging has been retired, so connected-action validation needs a separately approved test plan.

## Data, privacy, and copyright

Workflow drafting sends the user's redacted prompt, fixed Sturdy instructions, and minimized workspace app metadata (configured app names, safe operation labels, and provider-level connection status). It excludes user/account identities, connection or integration IDs, and credentials. Avoid entering customer records, payment data, confidential text, or sensitive personal information anyway. Separately, when an authorized staff member requests support assistance, message bodies from the selected ticket are sent after best-effort redaction of common email, phone, URL, and credential-assignment patterns; that redaction is not guaranteed to catch every sensitive value. The configured provider and any upstream providers may apply their own processing, logging, retention, and model-training terms; Sturdy does not promise zero retention or claim that all providers have identical policies. Review the configured provider's current privacy policy and terms before enabling real user data.

The public [`/ai-usage`](../frontend/app/ai-usage/page.tsx) notice identifies the configured third-party provider relationship, explains draft review, and states that outputs are not guaranteed original, unique, or copyright-cleared. Users remain responsible for reviewing AI output and rights before use. This disclosure is not a substitute for legal review or comprehensive Terms of Service/Privacy Policy.