alter table public.organizations
    add column billing_provider text check (billing_provider is null or billing_provider in ('stripe', 'paddle')),
    add column billing_customer_id text;

alter table public.subscriptions
    add column billing_provider text check (billing_provider is null or billing_provider in ('stripe', 'paddle')),
    add column billing_customer_id text,
    add column billing_subscription_id text,
    add column price_id text,
    add column execution_limit integer check (execution_limit is null or execution_limit >= 0);

update public.organizations
set billing_provider = 'stripe', billing_customer_id = stripe_customer_id
where stripe_customer_id is not null;

update public.subscriptions subscription
set billing_provider = 'stripe',
    billing_customer_id = organization.billing_customer_id,
    billing_subscription_id = subscription.stripe_subscription_id
from public.organizations organization
where organization.id = subscription.organization_id
  and subscription.stripe_subscription_id is not null;

create unique index organizations_billing_customer_unique
    on public.organizations(billing_provider, billing_customer_id)
    where billing_customer_id is not null;
create unique index subscriptions_billing_subscription_unique
    on public.subscriptions(billing_provider, billing_subscription_id)
    where billing_subscription_id is not null;

create table public.organization_usage (
    organization_id uuid not null references public.organizations(id) on delete cascade,
    period_start date not null,
    executions_started integer not null default 0 check (executions_started >= 0),
    updated_at timestamptz not null default now(),
    primary key (organization_id, period_start)
);

create index organization_usage_period_idx
    on public.organization_usage(period_start desc);

create table public.billing_webhook_events (
    id uuid primary key default gen_random_uuid(),
    provider text not null check (provider in ('paddle', 'stripe')),
    event_id text not null check (char_length(event_id) between 1 and 200),
    event_type text not null check (char_length(event_type) between 1 and 120),
    organization_id uuid references public.organizations(id) on delete set null,
    processing_error_code text check (processing_error_code is null or char_length(processing_error_code) <= 80),
    received_at timestamptz not null default now(),
    processed_at timestamptz,
    unique (provider, event_id)
);

create index billing_webhook_events_pending_idx
    on public.billing_webhook_events(received_at)
    where processed_at is null;

alter table public.organization_usage enable row level security;
alter table public.billing_webhook_events enable row level security;

grant select on public.organization_usage to authenticated;
grant all on public.organization_usage to service_role;
grant all on public.billing_webhook_events to service_role;

create policy organization_usage_read_admin on public.organization_usage
    for select to authenticated using (public.has_org_role(organization_id, array['owner', 'admin']));

create or replace function public.reserve_workflow_execution(p_workflow_id uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, auth, pg_temp
as $$
declare
    organization_row public.organizations%rowtype;
    subscription_status text;
    execution_cap integer;
    current_period_start date;
    executions_started integer;
begin
    select organization.* into organization_row
    from public.organizations organization
    join public.workflows workflow on workflow.organization_id = organization.id
    where workflow.id = p_workflow_id;

    if organization_row.id is null
       or not public.has_org_role(organization_row.id, array['owner', 'admin', 'member']) then
        raise exception 'Workflow not found or access denied' using errcode = '42501';
    end if;

    if organization_row.plan = 'trial' and organization_row.trial_ends_at <= now() then
        raise exception 'The trial has expired' using errcode = 'P0001';
    end if;

    select subscription.status, subscription.execution_limit
        into subscription_status, execution_cap
    from public.subscriptions subscription
    where subscription.organization_id = organization_row.id;

    if found then
        if subscription_status not in ('active', 'trialing') then
            raise exception 'The billing subscription is not active' using errcode = 'P0001';
        end if;
    elsif organization_row.plan <> 'trial' then
        raise exception 'An active billing subscription is required' using errcode = 'P0001';
    end if;

    current_period_start := date_trunc('month', now() at time zone 'utc')::date;
    insert into public.organization_usage as usage_record (organization_id, period_start, executions_started)
    values (organization_row.id, current_period_start, 1)
    on conflict (organization_id, period_start) do update
        set executions_started = usage_record.executions_started + 1,
            updated_at = now()
    returning usage_record.executions_started into executions_started;

    if execution_cap is not null and executions_started > execution_cap then
        raise exception 'The plan execution limit has been reached' using errcode = 'P0001';
    end if;

    return jsonb_build_object(
        'organization_id', organization_row.id,
        'period_start', current_period_start,
        'executions_started', executions_started,
        'execution_limit', execution_cap
    );
end;
$$;

create or replace function public.create_workflow_execution(p_workflow_id uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, auth, pg_temp
as $$
declare
    org_id uuid;
    version_id uuid;
    execution_row public.executions%rowtype;
begin
    select workflow.organization_id, workflow.current_version_id
        into org_id, version_id
    from public.workflows workflow
    where workflow.id = p_workflow_id;

    if org_id is null or not public.has_org_role(org_id, array['owner', 'admin', 'member']) then
        raise exception 'Workflow not found or access denied' using errcode = '42501';
    end if;
    if version_id is null then
        raise exception 'Workflow has no saved version' using errcode = '23514';
    end if;

    perform public.reserve_workflow_execution(p_workflow_id);
    insert into public.executions (
        organization_id, workflow_id, workflow_version_id, status, triggered_by, trigger_payload
    ) values (
        org_id, p_workflow_id, version_id, 'queued', auth.uid(), '{}'::jsonb
    ) returning * into execution_row;
    return to_jsonb(execution_row);
end;
$$;

create or replace function public.create_workflow_replay(p_execution_id uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, auth, pg_temp
as $$
declare
    source_execution public.executions%rowtype;
    replay_row public.executions%rowtype;
begin
    select * into source_execution
    from public.executions
    where id = p_execution_id;

    if source_execution.id is null
       or not public.has_org_role(source_execution.organization_id, array['owner', 'admin', 'member']) then
        raise exception 'Execution not found or access denied' using errcode = '42501';
    end if;
    if source_execution.status <> 'failed' then
        raise exception 'Only failed executions can be replayed' using errcode = '23514';
    end if;

    perform public.reserve_workflow_execution(source_execution.workflow_id);
    insert into public.executions (
        organization_id, workflow_id, workflow_version_id, status, triggered_by, trigger_payload
    ) values (
        source_execution.organization_id,
        source_execution.workflow_id,
        source_execution.workflow_version_id,
        'queued',
        auth.uid(),
        source_execution.trigger_payload
    ) returning * into replay_row;
    return to_jsonb(replay_row);
end;
$$;

revoke all on function public.reserve_workflow_execution(uuid) from public, anon, authenticated;
grant execute on function public.create_workflow_execution(uuid) to authenticated;
grant execute on function public.create_workflow_replay(uuid) to authenticated;

create or replace function public.process_paddle_webhook_event(
    p_event_id text,
    p_event_type text,
    p_organization_id uuid,
    p_plan text,
    p_subscription_id text,
    p_customer_id text,
    p_price_id text,
    p_status text,
    p_current_period_end timestamptz,
    p_error_code text
)
returns boolean
language plpgsql
security definer
set search_path = public, auth, pg_temp
as $$
declare
    event_row_id uuid;
    organization_plan text;
begin
    if p_organization_id is not null and not exists (
        select 1 from public.organizations where id = p_organization_id
    ) then
        p_error_code := coalesce(p_error_code, 'unknown_organization');
        p_organization_id := null;
    end if;

    insert into public.billing_webhook_events (
        provider, event_id, event_type, organization_id, processing_error_code
    ) values (
        'paddle', p_event_id, p_event_type, p_organization_id, p_error_code
    ) on conflict (provider, event_id) do nothing
    returning id into event_row_id;

    if event_row_id is null then
        return false;
    end if;

    if p_error_code is null then
        if p_organization_id is null
           or p_plan not in ('standard', 'pro')
           or p_status not in ('active', 'trialing', 'past_due', 'paused', 'canceled')
           or p_subscription_id is null
           or p_customer_id is null
           or p_price_id is null then
            raise exception 'Paddle subscription event is incomplete' using errcode = '23514';
        end if;

        insert into public.subscriptions (
            organization_id, billing_provider, billing_customer_id, billing_subscription_id,
            price_id, plan, status, current_period_end
        ) values (
            p_organization_id, 'paddle', p_customer_id, p_subscription_id,
            p_price_id, p_plan, p_status, p_current_period_end
        ) on conflict (organization_id) do update set
            billing_provider = excluded.billing_provider,
            billing_customer_id = excluded.billing_customer_id,
            billing_subscription_id = excluded.billing_subscription_id,
            price_id = excluded.price_id,
            plan = excluded.plan,
            status = excluded.status,
            current_period_end = excluded.current_period_end,
            updated_at = now();

        organization_plan := case when p_status in ('active', 'trialing') then p_plan else 'trial' end;
        update public.organizations
        set plan = organization_plan,
            billing_provider = 'paddle',
            billing_customer_id = p_customer_id
        where id = p_organization_id;

        insert into public.audit_logs (organization_id, actor_id, action, target)
        values (p_organization_id, null, 'billing.paddle.' || p_event_type, p_subscription_id);
    end if;

    update public.billing_webhook_events
    set organization_id = p_organization_id,
        processing_error_code = p_error_code,
        processed_at = now()
    where id = event_row_id;
    return true;
end;
$$;

revoke all on function public.process_paddle_webhook_event(text, text, uuid, text, text, text, text, text, timestamptz, text) from public, anon, authenticated;
grant execute on function public.process_paddle_webhook_event(text, text, uuid, text, text, text, text, text, timestamptz, text) to service_role;