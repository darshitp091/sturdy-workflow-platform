# Nango setup for Sturdy

Sturdy reads the provider catalog, creates short-lived Connect sessions, verifies completed connections, and disconnects accounts through the Nango server API. The Nango environment API key belongs only in the backend environment; never add it to a `NEXT_PUBLIC_*` variable, the browser, a workflow definition, or a connection record.

## Server configuration

Set these backend variables in local development and the API host:

```text
NANGO_API_KEY=<environment API key>
NANGO_API_URL=https://api.nango.dev
```

Create an environment API key with these least-privilege scopes:

- `environment:integrations:list` to show the integrations configured in the Nango environment.
- `environment:connections:list` to verify connection IDs and their tags without retrieving credentials.
- `environment:connect_sessions:write` to create short-lived end-user Connect sessions.
- `environment:connections:delete` to revoke a connection when a workspace admin disconnects it.
- `environment:proxy` to let the restricted egress proxy call Nango’s credential-aware provider proxy.

Nango documents the Connect session lifetime as 30 minutes. The browser receives only this short-lived session token; the backend environment key is never returned.

## Provider configuration and status

Add the desired provider integrations in the same Nango environment as the API key. Sturdy joins Nango provider metadata to the environment’s configured integration keys. The integrations page labels a provider `Connectable` only when a matching configuration exists; it labels operations `Workflow-ready` only when Sturdy has explicitly registered them in the tested workflow runner. Merely connecting a Nango account does not make its operations executable.

## Tenant and connection checks

The API creates each session with `end_user_id`, `organization_id`, and `workspace_id` tags, and permits only the selected Nango integration key. After the Connect UI reports success, the API re-reads the Nango connection and verifies the connection ID, provider, integration key, and all three tags before storing the local reference under organization-scoped RLS. Disconnect checks the workspace membership and local organization row, revokes the Nango connection, then removes the local reference.

If the catalog returns an error, the page keeps existing accounts read-only and explains that Nango must be restored before managing connections. OAuth completion against a real provider requires a credentialed Nango staging environment and is not simulated by the backend unit tests.

## Restricted provider execution

`backend/docker-compose.egress.yml` describes the Docker-capable staging worker, persistent Redis replay store, and non-public Nango egress proxy. The runner joins only the internal `sturdy-jobs` network; the proxy is the only service on that network and builds fixed Google Sheets append-row and Slack post-message calls. The proxy’s Nango API key and signing key are not passed into the job container. Non-provider runs retain Docker `--network=none`.

Keep `EXECUTION_EGRESS_ENABLED=false` until the worker host, Docker image, Nango environment, proxy, Redis, and `sturdy-jobs` network are configured and tested together. From `backend`, build the restricted runner image with `docker build -t sturdy-runner:local -f worker/Dockerfile worker`; configure `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `NANGO_API_KEY`, and a random `EGRESS_PROXY_SIGNING_KEY` of at least 32 characters in the backend environment file, then start `docker compose -f docker-compose.egress.yml up --build`. Do not share the service-role key, Nango key, or signing key in chat or browser configuration.

To enable connected execution in a non-production staging environment, set `EXECUTION_EGRESS_ENABLED=true` on both the API and worker, use the same strong `EGRESS_PROXY_SIGNING_KEY` for the API, worker, and proxy, and set `EXECUTION_DOCKER_NETWORK=sturdy-jobs`. The worker checks Docker’s network metadata and refuses provider jobs unless that network is marked internal. The worker mounts the host Docker socket and is therefore a trusted, root-equivalent service; run it only on a dedicated Docker-capable host, never in the provider job container. This deployment is not available on the current $0 Render API service and has not been exercised against live Google Sheets or Slack credentials.