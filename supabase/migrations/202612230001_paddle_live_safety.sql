alter table public.subscriptions
    add column billing_event_occurred_at timestamptz;

alter table public.billing_webhook_events
    add column occurred_at timestamptz;

create table public.billing_checkout_attempts (
    organization_id uuid primary key references public.organizations(id) on delete cascade,
    plan text not null check (plan in ('standard', 'pro')),
    transaction_id text unique check (transaction_id is null or left(transaction_id, 4) = 'txn_'),
    created_at timestamptz not null default now(),
    expires_at timestamptz not null
);

alter table public.billing_checkout_attempts enable row level security;
revoke all on public.billing_checkout_attempts from public, anon, authenticated;
grant all on public.billing_checkout_attempts to service_role;

create or replace function public.reserve_paddle_checkout(p_organization_id uuid, p_plan text)
returns boolean
language plpgsql
security definer
set search_path = public, auth, pg_temp
as $$
declare
    organization_billing_provider text;
    subscription_billing_provider text;
    subscription_status text;
    inserted_rows integer;
begin
    if p_plan is null or p_plan not in ('standard', 'pro') then
        return false;
    end if;

    select organization.billing_provider
        into organization_billing_provider
    from public.organizations organization
    where organization.id = p_organization_id
    for update;

    if not found or (organization_billing_provider is not null and organization_billing_provider <> 'paddle') then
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

    insert into public.billing_checkout_attempts (organization_id, plan, expires_at)
    values (p_organization_id, p_plan, now() + interval '30 minutes')
    on conflict (organization_id) do nothing;
    get diagnostics inserted_rows = row_count;
    return inserted_rows = 1;
end;
$$;

create or replace function public.finalize_paddle_checkout(
    p_organization_id uuid,
    p_plan text,
    p_transaction_id text
)
returns boolean
language plpgsql
security definer
set search_path = public, auth, pg_temp
as $$
begin
    update public.billing_checkout_attempts
    set transaction_id = p_transaction_id
    where organization_id = p_organization_id
      and plan = p_plan
      and transaction_id is null
      and expires_at > now();
    return found;
end;
$$;

create or replace function public.release_paddle_checkout(p_organization_id uuid, p_plan text)
returns boolean
language plpgsql
security definer
set search_path = public, auth, pg_temp
as $$
begin
    delete from public.billing_checkout_attempts
    where organization_id = p_organization_id and plan = p_plan and transaction_id is null;
    return found;
end;
$$;

revoke all on function public.reserve_paddle_checkout(uuid, text) from public, anon, authenticated;
revoke all on function public.finalize_paddle_checkout(uuid, text, text) from public, anon, authenticated;
revoke all on function public.release_paddle_checkout(uuid, text) from public, anon, authenticated;
grant execute on function public.reserve_paddle_checkout(uuid, text) to service_role;
grant execute on function public.finalize_paddle_checkout(uuid, text, text) to service_role;
grant execute on function public.release_paddle_checkout(uuid, text) to service_role;

drop function public.process_paddle_webhook_event(text, text, uuid, text, text, text, text, text, timestamptz, text);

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
           or (p_execution_limit is not null and p_execution_limit < 1) then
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
                price_id, plan, status, current_period_end, execution_limit, billing_event_occurred_at
            ) values (
                p_organization_id, 'paddle', p_customer_id, p_subscription_id,
                p_price_id, p_plan, p_status, p_current_period_end, p_execution_limit, p_occurred_at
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
                updated_at = now();

            organization_plan := case when p_status in ('active', 'trialing') then p_plan else 'trial' end;
            update public.organizations
            set plan = organization_plan,
                billing_provider = 'paddle',
                billing_customer_id = p_customer_id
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

revoke all on function public.process_paddle_webhook_event(text, text, timestamptz, uuid, text, text, text, text, text, timestamptz, integer, text) from public, anon, authenticated;
grant execute on function public.process_paddle_webhook_event(text, text, timestamptz, uuid, text, text, text, text, text, timestamptz, integer, text) to service_role;