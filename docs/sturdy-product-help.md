# Sturdy product-help corpus

Sturdy-v1 product answers use the curated, versioned corpus in `backend/app/product_knowledge.py`. Update that corpus and this guide in the same reviewed release whenever product behavior, supported workflow operations, or navigation changes.

## Content rules

- Describe only features that exist in the current product. The workflow runner and the capability API are authoritative for runnable operations; a Nango catalog entry or connected account is not proof that an action can execute.
- Keep each help article short, factual, and identifiable by a stable `id`. Retrieval sends at most three matched articles, plus a safe workspace capability summary when the member asks from a signed-in workspace.
- Increment `PRODUCT_HELP_VERSION` when the curated content or route allowlist changes. Tests verify article retrieval, citation IDs, app-context minimization, and route allowlisting.
- Add internal destinations to both `backend/app/product_knowledge.py` (`ROUTE_ALLOWLIST`) and `frontend/components/product-copilot.tsx` (`allowedRoutes`), keeping their keys and paths aligned. The backend remains authoritative, while the separate UI allowlist prevents arbitrary API response paths from becoming links. Add or update route-allowlist parity coverage when either map changes; the model returns a route key, never a URL, and the UI presents a user-controlled `Open page` action. Authentication and role checks remain in the destination page.
- A support prefill is a local draft only. It must not create a ticket or send a message until the user reviews and submits the existing Support form.
- Keep public product-help context separate from workspace context. Workspace help may receive configured app names, safe operation labels, and provider-level connected status; never include connection/account IDs, account names, ticket history, credentials, or workflow payloads.
- Preserve the external-AI disclosure, prompt redaction/length controls, rate limits, output validation, and no-tools boundary. Do not claim model self-training, perfect answers, copyright clearance, or rights to generated output.

## Validation checklist

- Verify every answer cites only sources returned by retrieval; unknown source IDs and external URLs are rejected.
- Verify suggested route keys resolve to an allowlisted internal path, including public-to-authenticated destinations.
- Verify prompt injection cannot request arbitrary navigation, provider actions, workflow execution, account access, ticket submission, or secret disclosure.
- Verify a support-prefill button only opens a populated form and never submits it.
- Review the corpus against the latest capability manifest and release notes before changing its version.