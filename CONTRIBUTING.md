# Contributing

Thanks for helping improve Sturdy. Keep changes focused, evidence-based, and consistent with the safety boundaries of a workflow automation product.

## Before you start

- Search existing issues and pull requests before opening a duplicate.
- For a larger change, open an issue or discussion first so scope and acceptance criteria are clear.
- Do not include production credentials, customer information, session data, or private logs in issues, pull requests, screenshots, or commits.
- Report suspected vulnerabilities privately as described in [`SECURITY.md`](SECURITY.md), not in a public issue.

## Branch and pull request workflow

- Start from an up-to-date `main` branch and use a descriptive branch name such as `feat/<short-name>`, `fix/<short-name>`, `docs/<short-name>`, or `chore/<short-name>`.
- Keep each pull request focused on one change. Separate unrelated fixes and documentation work so each can be reviewed and reverted independently.
- Explain the problem, the approach, user-visible impact, and any migration, deployment, or configuration requirements.
- Include tests for changed behavior and document checks you could not run. Do not claim browser, provider, billing, or deployment validation unless it was actually performed.
- Do not run real workflows, contact third-party services, mutate hosted data, or initiate Live billing as part of routine validation.
- Do not merge a pull request until required CI checks pass and any applicable review is complete. Merging to `main` may trigger production deployments.

## Local checks

Follow the setup in the root [`README.md`](README.md) and [`frontend/README.md`](frontend/README.md). Run the relevant focused tests, plus the backend suite or frontend lint/build when your changes affect those areas. Database changes should include migration/RLS coverage and must never be tested by applying them to production without explicit authorization.

Before requesting review, inspect the complete diff and verify that it contains only the intended files. Do not commit generated output, runtime `.env` files, credentials, or local session/tooling data.