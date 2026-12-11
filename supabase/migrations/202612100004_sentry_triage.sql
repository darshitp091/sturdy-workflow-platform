create table public.sentry_triage_events (
    id uuid primary key default gen_random_uuid(),
    project_id text not null check (char_length(project_id) between 1 and 80),
    event_id text not null check (char_length(event_id) between 1 and 200),
    issue_id text check (issue_id is null or char_length(issue_id) <= 200),
    action text not null check (char_length(action) between 1 and 80),
    environment text check (environment is null or char_length(environment) <= 80),
    event_title text check (event_title is null or char_length(event_title) <= 1000),
    error_type text check (error_type is null or char_length(error_type) <= 300),
    error_message text check (error_message is null or char_length(error_message) <= 4000),
    culprit text check (culprit is null or char_length(culprit) <= 500),
    source_path text check (source_path is null or char_length(source_path) <= 300),
    source_line integer check (source_line is null or source_line > 0),
    status text not null default 'pending'
        check (status in ('pending', 'queued', 'triaged', 'failed', 'ignored', 'pr_created', 'staging_deployed')),
    triage_summary text check (triage_summary is null or char_length(triage_summary) <= 4000),
    patch_draft text check (patch_draft is null or char_length(patch_draft) <= 40000),
    github_pr_url text check (github_pr_url is null or char_length(github_pr_url) <= 1000),
    failure_code text check (failure_code is null or char_length(failure_code) <= 100),
    received_at timestamptz not null default now(),
    processed_at timestamptz,
    unique (project_id, event_id)
);

create index sentry_triage_pending_idx
    on public.sentry_triage_events(received_at)
    where status in ('pending', 'queued');

alter table public.sentry_triage_events enable row level security;
grant all on public.sentry_triage_events to service_role;