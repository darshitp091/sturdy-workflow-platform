begin;

create or replace function public.get_dashboard_execution_metrics(
    p_organization_id uuid,
    p_current_start timestamptz,
    p_previous_start timestamptz
)
returns table (
    current_runs bigint,
    previous_runs bigint,
    current_succeeded bigint,
    current_failed bigint,
    previous_succeeded bigint,
    previous_failed bigint
)
language sql
stable
security invoker
set search_path = public, auth, pg_temp
as $$
    select
        count(*) filter (where e.started_at >= p_current_start),
        count(*) filter (where e.started_at >= p_previous_start and e.started_at < p_current_start),
        count(*) filter (where e.started_at >= p_current_start and e.status = 'succeeded'),
        count(*) filter (where e.started_at >= p_current_start and e.status = 'failed'),
        count(*) filter (where e.started_at >= p_previous_start and e.started_at < p_current_start and e.status = 'succeeded'),
        count(*) filter (where e.started_at >= p_previous_start and e.started_at < p_current_start and e.status = 'failed')
    from public.executions e
    where e.organization_id = p_organization_id
      and e.started_at >= p_previous_start;
$$;

revoke all on function public.get_dashboard_execution_metrics(uuid, timestamptz, timestamptz) from public, anon;
grant execute on function public.get_dashboard_execution_metrics(uuid, timestamptz, timestamptz) to authenticated;

commit;