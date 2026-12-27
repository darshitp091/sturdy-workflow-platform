create table public.ai_provider_credentials (
    organization_id uuid not null references public.organizations(id) on delete cascade,
    provider text not null check (provider in ('openai', 'anthropic', 'openrouter', 'mistral', 'deepseek', 'glm')),
    encrypted_api_key text not null check (char_length(encrypted_api_key) between 40 and 8192),
    updated_by uuid references auth.users(id) on delete set null,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    primary key (organization_id, provider)
);

alter table public.ai_provider_credentials enable row level security;
revoke all on public.ai_provider_credentials from public, anon, authenticated;
grant all on public.ai_provider_credentials to service_role;

create table public.ai_workflow_builder_usage (
    organization_id uuid not null references public.organizations(id) on delete cascade,
    month_start date not null,
    prompts_used integer not null default 0 check (prompts_used between 0 and 5000),
    updated_at timestamptz not null default now(),
    primary key (organization_id, month_start)
);

alter table public.ai_workflow_builder_usage enable row level security;
revoke all on public.ai_workflow_builder_usage from public, anon, authenticated;
grant all on public.ai_workflow_builder_usage to service_role;

create function public.consume_ai_workflow_builder_prompt(p_organization_id uuid, p_monthly_limit integer)
returns integer
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
    current_month_start date := date_trunc('month', timezone('UTC', now()))::date;
    next_count integer;
begin
    if p_organization_id is null or p_monthly_limit is null or p_monthly_limit not in (1000, 5000) then
        return null;
    end if;

    insert into public.ai_workflow_builder_usage (organization_id, month_start, prompts_used)
    values (p_organization_id, current_month_start, 1)
    on conflict (organization_id, month_start)
    do update set prompts_used = public.ai_workflow_builder_usage.prompts_used + 1,
                  updated_at = timezone('UTC', now())
    where public.ai_workflow_builder_usage.prompts_used < p_monthly_limit
    returning prompts_used into next_count;

    return next_count;
end;
$$;

revoke all on function public.consume_ai_workflow_builder_prompt(uuid, integer) from public, anon, authenticated;
grant execute on function public.consume_ai_workflow_builder_prompt(uuid, integer) to service_role;