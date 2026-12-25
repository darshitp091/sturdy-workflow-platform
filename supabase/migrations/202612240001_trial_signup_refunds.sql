alter table public.organizations
    alter column trial_ends_at drop not null,
    alter column trial_ends_at drop default,
    add column trial_started_at timestamptz;

update public.organizations
set trial_started_at = created_at
where trial_ends_at is not null;

alter table public.subscriptions
    add column scheduled_cancel_at timestamptz;

alter table public.billing_checkout_attempts
    add column use_trial boolean not null default false;

create table public.billing_transactions (
    id uuid primary key default gen_random_uuid(),
    environment text not null check (environment in ('sandbox', 'live')),
    paddle_transaction_id text not null check (left(paddle_transaction_id, 4) = 'txn_'),
    paddle_subscription_id text not null check (left(paddle_subscription_id, 4) = 'sub_'),
    organization_id uuid not null references public.organizations(id) on delete cascade,
    paid_at timestamptz not null,
    currency_code text check (currency_code is null or currency_code ~ '^[A-Z]{3}$'),
    refund_status text not null default 'none'
        check (refund_status in ('none', 'requested', 'pending_approval', 'approved', 'rejected', 'submission_unknown')),
    refund_adjustment_id text,
    refund_event_occurred_at timestamptz,
    refund_requested_at timestamptz,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    unique (environment, paddle_transaction_id)
);

create unique index billing_transactions_adjustment_unique
    on public.billing_transactions(environment, refund_adjustment_id)
    where refund_adjustment_id is not null;
create index billing_transactions_org_paid_idx
    on public.billing_transactions(organization_id, paid_at desc);

alter table public.billing_transactions enable row level security;
revoke all on public.billing_transactions from public, anon, authenticated;
grant select on public.billing_transactions to authenticated;
grant all on public.billing_transactions to service_role;

create policy billing_transactions_read_admin on public.billing_transactions
    for select to authenticated using (public.has_org_role(organization_id, array['owner', 'admin']));

drop function public.reserve_paddle_checkout(uuid, text);

create function public.reserve_paddle_checkout(p_organization_id uuid, p_plan text, p_use_trial boolean)
returns boolean
language plpgsql
security definer
set search_path = public, auth, pg_temp
as $$
declare
    organization_billing_provider text;
    organization_trial_started_at timestamptz;
    subscription_billing_provider text;
    subscription_status text;
    inserted_rows integer;
begin
    if p_plan is null or p_plan not in ('standard', 'pro') or p_use_trial is null then
        return false;
    end if;

    select organization.billing_provider, organization.trial_started_at
        into organization_billing_provider, organization_trial_started_at
    from public.organizations organization
    where organization.id = p_organization_id
    for update;

    if not found or (organization_billing_provider is not null and organization_billing_provider <> 'paddle') then
        return false;
    end if;
    if p_use_trial <> (organization_trial_started_at is null) then
        return false;
    end if;

    select subscription.billing_provider, subscription.status
        into subscription_billing_provider, subscription_status
    from public.subscriptions subscription
    where subscription.organization_id = p_organization_id
    for update;

    if found and (
        (subscription_billing_provider is not null and subscription_billing_provider <> 'paddle')
        or subscription_status <> 'canceled'
    ) then
        return false;
    end if;

    delete from public.billing_checkout_attempts
    where organization_id = p_organization_id and expires_at <= now();

    insert into public.billing_checkout_attempts (organization_id, plan, use_trial, expires_at)
    values (p_organization_id, p_plan, p_use_trial, now() + interval '30 minutes')
    on conflict (organization_id) do nothing;
    get diagnostics inserted_rows = row_count;
    return inserted_rows = 1;
end;
$$;

revoke all on function public.reserve_paddle_checkout(uuid, text, boolean) from public, anon, authenticated;
grant execute on function public.reserve_paddle_checkout(uuid, text, boolean) to service_role;

create function public.reserve_paddle_refund(
    p_environment text,
    p_organization_id uuid,
    p_subscription_id text,
    p_transaction_id text,
    p_requested_at timestamptz
)
returns jsonb
language plpgsql
security definer
set search_path = public, auth, pg_temp
as $$
declare
    transaction_row public.billing_transactions%rowtype;
begin
    if p_environment not in ('sandbox', 'live') or p_requested_at is null then
        return jsonb_build_object('eligible', false, 'status', 'invalid_request');
    end if;

    select * into transaction_row
    from public.billing_transactions transaction_record
    where transaction_record.environment = p_environment
      and transaction_record.organization_id = p_organization_id
      and transaction_record.paddle_subscription_id = p_subscription_id
      and transaction_record.paddle_transaction_id = p_transaction_id
    for update;

    if not found then
        return jsonb_build_object('eligible', false, 'status', 'transaction_not_found');
    end if;
    if transaction_row.paid_at > p_requested_at
       or transaction_row.paid_at < p_requested_at - interval '2 days' then
        return jsonb_build_object('eligible', false, 'status', 'outside_refund_window');
    end if;
    if transaction_row.refund_status <> 'none' then
        return jsonb_build_object('eligible', false, 'status', transaction_row.refund_status);
    end if;

    update public.billing_transactions
    set refund_status = 'requested', refund_requested_at = p_requested_at, updated_at = now()
    where id = transaction_row.id;

    return jsonb_build_object('eligible', true, 'status', 'requested');
end;
$$;

revoke all on function public.reserve_paddle_refund(text, uuid, text, text, timestamptz) from public, anon, authenticated;
grant execute on function public.reserve_paddle_refund(text, uuid, text, text, timestamptz) to service_role;

drop function public.process_paddle_webhook_event(text, text, timestamptz, uuid, text, text, text, text, text, timestamptz, integer, text);

create function public.process_paddle_webhook_event(
    p_event_id text,
    p_event_type text,
    p_occurred_at timestamptz,
    p_organization_id uuid,
    p_plan text,
    p_subscription_id text,
    p_customer_id text,
    p_price_id text,
    p_status text,
    p_current_period_end timestamptz,
    p_trial_ends_at timestamptz,
    p_scheduled_cancel_at timestamptz,
    p_trial_started_at timestamptz,
    p_trial_price boolean,
    p_execution_limit integer,
    p_error_code text
)
returns jsonb
language plpgsql
security definer
set search_path = public, auth, pg_temp
as $$
declare
    event_row_id uuid;
    organization_plan text;
    organization_billing_provider text;
    existing_billing_provider text;
    existing_subscription_id text;
    existing_subscription_status text;
    existing_event_occurred_at timestamptz;
begin
    if p_organization_id is not null and not exists (
        select 1 from public.organizations where id = p_organization_id
    ) then
        p_error_code := coalesce(p_error_code, 'unknown_organization');
        p_organization_id := null;
    end if;

    insert into public.billing_webhook_events (
        provider, event_id, event_type, organization_id, processing_error_code, occurred_at
    ) values (
        'paddle', p_event_id, p_event_type, p_organization_id, p_error_code, p_occurred_at
    ) on conflict (provider, event_id) do nothing
    returning id into event_row_id;

    if event_row_id is null then
        return jsonb_build_object('received', true, 'duplicate', true);
    end if;

    if p_error_code is null then
        if p_organization_id is null
           or p_occurred_at is null
           or p_plan is null
           or p_plan not in ('standard', 'pro')
           or p_status is null
           or p_status not in ('active', 'trialing', 'past_due', 'paused', 'canceled')
           or p_subscription_id is null
           or p_customer_id is null
           or p_price_id is null
           or p_trial_price is null
           or (p_execution_limit is not null and p_execution_limit < 1)
           or (p_status = 'trialing' and (not p_trial_price or p_trial_ends_at is null or p_trial_ends_at <= p_occurred_at)) then
            raise exception 'Paddle subscription event is incomplete' using errcode = '23514';
        end if;

        select organization.billing_provider
            into organization_billing_provider
        from public.organizations organization
        where organization.id = p_organization_id
        for update;

        if not found then
            p_error_code := 'unknown_organization';
        elsif organization_billing_provider is not null and organization_billing_provider <> 'paddle' then
            p_error_code := 'billing_provider_conflict';
        else
            select subscription.billing_provider,
                   subscription.billing_subscription_id,
                   subscription.status,
                   subscription.billing_event_occurred_at
                into existing_billing_provider,
                     existing_subscription_id,
                     existing_subscription_status,
                     existing_event_occurred_at
            from public.subscriptions subscription
            where subscription.organization_id = p_organization_id
            for update;

            if found and existing_billing_provider is not null and existing_billing_provider <> 'paddle' then
                p_error_code := 'billing_provider_conflict';
            elsif found and existing_event_occurred_at is not null and p_occurred_at <= existing_event_occurred_at then
                p_error_code := 'stale_event';
            elsif found
                  and existing_subscription_id is not null
                  and existing_subscription_id <> p_subscription_id
                  and existing_subscription_status <> 'canceled' then
                p_error_code := 'subscription_conflict';
            end if;
        end if;

        if p_error_code is null then
            insert into public.subscriptions (
                organization_id, billing_provider, billing_customer_id, billing_subscription_id,
                price_id, plan, status, current_period_end, execution_limit, billing_event_occurred_at,
                scheduled_cancel_at
            ) values (
                p_organization_id, 'paddle', p_customer_id, p_subscription_id,
                p_price_id, p_plan, p_status, p_current_period_end, p_execution_limit, p_occurred_at,
                p_scheduled_cancel_at
            ) on conflict (organization_id) do update set
                billing_provider = excluded.billing_provider,
                billing_customer_id = excluded.billing_customer_id,
                billing_subscription_id = excluded.billing_subscription_id,
                price_id = excluded.price_id,
                plan = excluded.plan,
                status = excluded.status,
                current_period_end = excluded.current_period_end,
                execution_limit = excluded.execution_limit,
                billing_event_occurred_at = excluded.billing_event_occurred_at,
                scheduled_cancel_at = excluded.scheduled_cancel_at,
                updated_at = now();

            organization_plan := case when p_status in ('active', 'trialing') then p_plan else 'trial' end;
            update public.organizations
            set plan = organization_plan,
                billing_provider = 'paddle',
                billing_customer_id = p_customer_id,
                trial_started_at = case when p_trial_price then coalesce(trial_started_at, p_trial_started_at, p_occurred_at) else trial_started_at end,
                trial_ends_at = case when p_status = 'trialing' then p_trial_ends_at else trial_ends_at end
            where id = p_organization_id;

            insert into public.audit_logs (organization_id, actor_id, action, target)
            values (p_organization_id, null, 'billing.paddle.' || p_event_type, p_subscription_id);

            delete from public.billing_checkout_attempts
            where organization_id = p_organization_id;
        end if;
    end if;

    update public.billing_webhook_events
    set organization_id = p_organization_id,
        processing_error_code = p_error_code,
        processed_at = now()
    where id = event_row_id;

    return jsonb_build_object(
        'received', true,
        'processed', true,
        'entitlement_updated', p_error_code is null,
        'stale', p_error_code = 'stale_event',
        'error_code', p_error_code
    );
end;
$$;

revoke all on function public.process_paddle_webhook_event(text, text, timestamptz, uuid, text, text, text, text, text, timestamptz, timestamptz, timestamptz, timestamptz, boolean, integer, text) from public, anon, authenticated;
grant execute on function public.process_paddle_webhook_event(text, text, timestamptz, uuid, text, text, text, text, text, timestamptz, timestamptz, timestamptz, timestamptz, boolean, integer, text) to service_role;

create function public.process_paddle_transaction_event(
    p_event_id text,
    p_event_type text,
    p_occurred_at timestamptz,
    p_environment text,
    p_organization_id uuid,
    p_transaction_id text,
    p_subscription_id text,
    p_currency_code text,
    p_paid boolean,
    p_error_code text
)
returns jsonb
language plpgsql
security definer
set search_path = public, auth, pg_temp
as $$
declare
    event_row_id uuid;
begin
    if p_organization_id is not null and not exists (
        select 1 from public.organizations where id = p_organization_id
    ) then
        p_error_code := coalesce(p_error_code, 'unknown_organization');
        p_organization_id := null;
    end if;

    insert into public.billing_webhook_events (
        provider, event_id, event_type, organization_id, processing_error_code, occurred_at
    ) values (
        'paddle', p_event_id, p_event_type, p_organization_id, p_error_code, p_occurred_at
    ) on conflict (provider, event_id) do nothing
    returning id into event_row_id;

    if event_row_id is null then
        return jsonb_build_object('received', true, 'duplicate', true);
    end if;

    if p_error_code is null and p_paid then
        if p_environment not in ('sandbox', 'live')
           or p_organization_id is null
           or p_occurred_at is null
           or p_transaction_id is null or left(p_transaction_id, 4) <> 'txn_'
           or p_subscription_id is null or left(p_subscription_id, 4) <> 'sub_'
           or (p_currency_code is not null and p_currency_code !~ '^[A-Z]{3}$') then
            raise exception 'Paddle transaction event is incomplete' using errcode = '23514';
        end if;

        insert into public.billing_transactions (
            environment, paddle_transaction_id, paddle_subscription_id, organization_id, paid_at, currency_code
        ) values (
            p_environment, p_transaction_id, p_subscription_id, p_organization_id, p_occurred_at, p_currency_code
        ) on conflict (environment, paddle_transaction_id) do nothing;
    end if;

    update public.billing_webhook_events
    set organization_id = p_organization_id,
        processing_error_code = p_error_code,
        processed_at = now()
    where id = event_row_id;

    return jsonb_build_object('received', true, 'processed', true, 'transaction_recorded', p_error_code is null and p_paid);
end;
$$;

revoke all on function public.process_paddle_transaction_event(text, text, timestamptz, text, uuid, text, text, text, boolean, text) from public, anon, authenticated;
grant execute on function public.process_paddle_transaction_event(text, text, timestamptz, text, uuid, text, text, text, boolean, text) to service_role;

create function public.process_paddle_adjustment_event(
    p_event_id text,
    p_event_type text,
    p_occurred_at timestamptz,
    p_environment text,
    p_adjustment_id text,
    p_transaction_id text,
    p_action text,
    p_status text,
    p_error_code text
)
returns jsonb
language plpgsql
security definer
set search_path = public, auth, pg_temp
as $$
declare
    event_row_id uuid;
    transaction_row public.billing_transactions%rowtype;
begin
    if p_error_code is null and (p_environment not in ('sandbox', 'live') or p_occurred_at is null) then
        p_error_code := 'invalid_adjustment_event';
    end if;

    if p_error_code is null and p_action = 'refund' then
        select * into transaction_row
        from public.billing_transactions transaction_record
        where transaction_record.environment = p_environment
          and transaction_record.paddle_transaction_id = p_transaction_id
        for update;
        if not found then
            p_error_code := 'unmatched_refund_transaction';
        end if;
    elsif p_error_code is null then
        p_error_code := 'ignored_adjustment_action';
    end if;

    insert into public.billing_webhook_events (
        provider, event_id, event_type, organization_id, processing_error_code, occurred_at
    ) values (
        'paddle', p_event_id, p_event_type, transaction_row.organization_id, p_error_code, p_occurred_at
    ) on conflict (provider, event_id) do nothing
    returning id into event_row_id;

    if event_row_id is null then
        return jsonb_build_object('received', true, 'duplicate', true);
    end if;

    if p_error_code is null then
        if p_status not in ('pending_approval', 'approved', 'rejected')
           or p_adjustment_id is null or left(p_adjustment_id, 4) <> 'adj_' then
            p_error_code := 'unsupported_adjustment_status';
        elsif transaction_row.refund_status not in ('approved', 'rejected')
              and (transaction_row.refund_event_occurred_at is null or p_occurred_at > transaction_row.refund_event_occurred_at) then
            update public.billing_transactions
            set refund_adjustment_id = p_adjustment_id,
                refund_status = p_status,
                refund_event_occurred_at = p_occurred_at,
                updated_at = now()
            where id = transaction_row.id;
        end if;
    end if;

    update public.billing_webhook_events
    set organization_id = transaction_row.organization_id,
        processing_error_code = p_error_code,
        processed_at = now()
    where id = event_row_id;

    return jsonb_build_object(
        'received', true,
        'processed', true,
        'refund_status_updated', p_error_code is null,
        'error_code', p_error_code
    );
end;
$$;

revoke all on function public.process_paddle_adjustment_event(text, text, timestamptz, text, text, text, text, text, text) from public, anon, authenticated;
grant execute on function public.process_paddle_adjustment_event(text, text, timestamptz, text, text, text, text, text, text) to service_role;

create or replace function public.reserve_workflow_execution(p_workflow_id uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, auth, pg_temp
as $$
declare
    organization_row public.organizations%rowtype;
    subscription_row public.subscriptions%rowtype;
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

    if organization_row.plan = 'trial'
       and (organization_row.trial_ends_at is null or organization_row.trial_ends_at <= now()) then
        raise exception 'The trial has expired or has not started' using errcode = 'P0001';
    end if;

    select * into subscription_row
    from public.subscriptions subscription
    where subscription.organization_id = organization_row.id;

    if found then
        if subscription_row.status not in ('active', 'trialing') then
            raise exception 'The billing subscription is not active' using errcode = 'P0001';
        end if;
        if exists (
            select 1 from public.billing_transactions transaction_record
            where transaction_record.organization_id = organization_row.id
              and transaction_record.paddle_subscription_id = subscription_row.billing_subscription_id
              and transaction_record.refund_status = 'approved'
        ) then
            raise exception 'Access is paused because a payment was refunded' using errcode = 'P0001';
        end if;
        execution_cap := subscription_row.execution_limit;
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