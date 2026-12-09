create table public.organizations (
    id uuid primary key default gen_random_uuid(),
    name text not null check (char_length(name) between 1 and 120),
    plan text not null default 'trial' check (plan in ('trial', 'standard', 'pro')),
    trial_ends_at timestamptz not null default (now() + interval '10 days'),
    stripe_customer_id text unique,
    created_at timestamptz not null default now()
);

create table public.organization_members (
    id uuid primary key default gen_random_uuid(),
    organization_id uuid not null references public.organizations(id) on delete cascade,
    user_id uuid not null references auth.users(id) on delete cascade,
    role text not null check (role in ('owner', 'admin', 'member', 'viewer')),
    created_at timestamptz not null default now(),
    unique (organization_id, user_id)
);

create table public.workspaces (
    id uuid primary key default gen_random_uuid(),
    organization_id uuid not null references public.organizations(id) on delete cascade,
    name text not null check (char_length(name) between 1 and 120),
    created_at timestamptz not null default now(),
    unique (organization_id, name),
    unique (organization_id, id)
);

create table public.workflows (
    id uuid primary key default gen_random_uuid(),
    organization_id uuid not null references public.organizations(id) on delete cascade,
    workspace_id uuid not null,
    name text not null check (char_length(name) between 1 and 160),
    status text not null default 'inactive' check (status in ('active', 'inactive')),
    current_version_id uuid,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    unique (organization_id, id),
    foreign key (organization_id, workspace_id)
        references public.workspaces(organization_id, id) on delete cascade
);

create table public.workflow_versions (
    id uuid primary key default gen_random_uuid(),
    organization_id uuid not null references public.organizations(id) on delete cascade,
    workflow_id uuid not null,
    version_number integer not null check (version_number > 0),
    definition jsonb not null default '{"nodes": [], "connections": []}'::jsonb
        check (jsonb_typeof(definition) = 'object'),
    created_by uuid references auth.users(id) on delete set null,
    created_at timestamptz not null default now(),
    unique (workflow_id, version_number),
    unique (workflow_id, id),
    unique (organization_id, id),
    foreign key (organization_id, workflow_id)
        references public.workflows(organization_id, id) on delete cascade
);

alter table public.workflows
    add constraint workflows_current_version_fk
    foreign key (id, current_version_id)
    references public.workflow_versions(workflow_id, id)
    deferrable initially deferred;

create table public.nodes (
    id uuid primary key default gen_random_uuid(),
    organization_id uuid not null references public.organizations(id) on delete cascade,
    workflow_version_id uuid not null,
    node_key uuid not null,
    type text not null check (char_length(type) between 1 and 120),
    config jsonb not null default '{}'::jsonb check (jsonb_typeof(config) = 'object'),
    position_x double precision not null default 0,
    position_y double precision not null default 0,
    unique (workflow_version_id, node_key),
    unique (organization_id, id),
    foreign key (organization_id, workflow_version_id)
        references public.workflow_versions(organization_id, id) on delete cascade
);

create table public.connections (
    id uuid primary key default gen_random_uuid(),
    organization_id uuid not null references public.organizations(id) on delete cascade,
    provider text not null check (char_length(provider) between 1 and 120),
    nango_connection_id text not null,
    created_by uuid references auth.users(id) on delete set null,
    created_at timestamptz not null default now(),
    unique (organization_id, provider, nango_connection_id)
);

create table public.triggers (
    id uuid primary key default gen_random_uuid(),
    organization_id uuid not null references public.organizations(id) on delete cascade,
    workflow_id uuid not null,
    node_id uuid,
    type text not null check (type in ('webhook', 'schedule', 'manual')),
    config jsonb not null default '{}'::jsonb check (jsonb_typeof(config) = 'object'),
    created_at timestamptz not null default now(),
    foreign key (organization_id, workflow_id)
        references public.workflows(organization_id, id) on delete cascade,
    foreign key (organization_id, node_id)
        references public.nodes(organization_id, id) on delete cascade
);

create table public.executions (
    id uuid primary key default gen_random_uuid(),
    organization_id uuid not null references public.organizations(id) on delete cascade,
    workflow_id uuid not null,
    workflow_version_id uuid not null,
    status text not null default 'queued' check (status in ('queued', 'running', 'succeeded', 'failed', 'cancelled')),
    started_at timestamptz not null default now(),
    finished_at timestamptz,
    triggered_by uuid references auth.users(id) on delete set null,
    trigger_payload jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now(),
    unique (organization_id, id),
    foreign key (organization_id, workflow_id)
        references public.workflows(organization_id, id) on delete cascade,
    foreign key (workflow_id, workflow_version_id)
        references public.workflow_versions(workflow_id, id)
);

create table public.execution_steps (
    id uuid primary key default gen_random_uuid(),
    organization_id uuid not null references public.organizations(id) on delete cascade,
    execution_id uuid not null,
    node_id uuid,
    status text not null check (status in ('queued', 'running', 'succeeded', 'failed', 'skipped')),
    input jsonb,
    output jsonb,
    error jsonb,
    started_at timestamptz,
    finished_at timestamptz,
    created_at timestamptz not null default now(),
    foreign key (organization_id, execution_id)
        references public.executions(organization_id, id) on delete cascade,
    foreign key (organization_id, node_id)
        references public.nodes(organization_id, id)
);

create unique index execution_steps_execution_node_unique
    on public.execution_steps(execution_id, node_id);

create table public.subscriptions (
    id uuid primary key default gen_random_uuid(),
    organization_id uuid not null unique references public.organizations(id) on delete cascade,
    stripe_subscription_id text unique,
    plan text not null check (plan in ('standard', 'pro')),
    status text not null,
    current_period_end timestamptz,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create table public.api_keys (
    id uuid primary key default gen_random_uuid(),
    organization_id uuid not null references public.organizations(id) on delete cascade,
    name text not null check (char_length(name) between 1 and 120),
    key_hash text not null unique,
    created_by uuid references auth.users(id) on delete set null,
    last_used_at timestamptz,
    created_at timestamptz not null default now()
);

create table public.audit_logs (
    id uuid primary key default gen_random_uuid(),
    organization_id uuid not null references public.organizations(id) on delete cascade,
    actor_id uuid references auth.users(id) on delete set null,
    action text not null,
    target text not null,
    created_at timestamptz not null default now()
);

create index organization_members_user_idx on public.organization_members(user_id, organization_id);
create index workspaces_organization_idx on public.workspaces(organization_id);
create index workflows_workspace_updated_idx on public.workflows(workspace_id, updated_at desc);
create index workflow_versions_workflow_idx on public.workflow_versions(workflow_id, version_number desc);
create index executions_organization_started_idx on public.executions(organization_id, started_at desc);
create index execution_steps_execution_idx on public.execution_steps(execution_id, created_at);
create index audit_logs_organization_created_idx on public.audit_logs(organization_id, created_at desc);

create or replace function public.has_org_role(target_org uuid, allowed_roles text[] default null)
returns boolean
language sql
stable
security definer
set search_path = public, auth, pg_temp
as $$
    select exists (
        select 1
        from public.organization_members membership
        where membership.organization_id = target_org
          and membership.user_id = auth.uid()
          and (allowed_roles is null or membership.role = any (allowed_roles))
    );
$$;

create or replace function public.create_org_for_new_user()
returns trigger
language plpgsql
security definer
set search_path = public, auth, pg_temp
as $$
declare
    new_org_id uuid;
    org_name text;
begin
    org_name := coalesce(
        nullif(trim(new.raw_user_meta_data ->> 'organization_name'), ''),
        nullif(split_part(coalesce(new.email, 'My workspace'), '@', 1), '' ) || '''s workspace'
    );
    insert into public.organizations (name) values (left(org_name, 120)) returning id into new_org_id;
    insert into public.organization_members (organization_id, user_id, role)
        values (new_org_id, new.id, 'owner');
    insert into public.workspaces (organization_id, name)
        values (new_org_id, 'General');
    return new;
end;
$$;

create trigger on_auth_user_created_create_org
    after insert on auth.users
    for each row execute procedure public.create_org_for_new_user();

create or replace function public.set_updated_at()
returns trigger
language plpgsql
set search_path = public, pg_temp
as $$
begin
    new.updated_at := now();
    return new;
end;
$$;

create trigger workflows_set_updated_at before update on public.workflows
    for each row execute procedure public.set_updated_at();
create trigger subscriptions_set_updated_at before update on public.subscriptions
    for each row execute procedure public.set_updated_at();

create or replace function public.create_workflow(
    p_workspace_id uuid,
    p_name text,
    p_definition jsonb
)
returns jsonb
language plpgsql
security invoker
set search_path = public, auth, pg_temp
as $$
declare
    org_id uuid;
    workflow_id uuid;
    version_id uuid;
    node jsonb;
    node_row_id uuid;
    workflow_row public.workflows%rowtype;
begin
    select workspace.organization_id into org_id
    from public.workspaces workspace
    where workspace.id = p_workspace_id;
    if org_id is null or not public.has_org_role(org_id, array['owner', 'admin', 'member']) then
        raise exception 'Workspace not found or access denied' using errcode = '42501';
    end if;

    insert into public.workflows (organization_id, workspace_id, name)
        values (org_id, p_workspace_id, trim(p_name)) returning id into workflow_id;
    insert into public.workflow_versions (organization_id, workflow_id, version_number, definition, created_by)
        values (org_id, workflow_id, 1, p_definition, auth.uid()) returning id into version_id;

    for node in select value from jsonb_array_elements(coalesce(p_definition -> 'nodes', '[]'::jsonb)) loop
        insert into public.nodes (organization_id, workflow_version_id, node_key, type, config, position_x, position_y)
        values (
            org_id,
            version_id,
            (node ->> 'id')::uuid,
            node ->> 'type',
            coalesce(node -> 'config', '{}'::jsonb),
            coalesce((node ->> 'position_x')::double precision, 0),
            coalesce((node ->> 'position_y')::double precision, 0)
        ) returning id into node_row_id;

        if node ->> 'type' in ('trigger.manual', 'trigger.webhook', 'trigger.schedule') then
            insert into public.triggers (organization_id, workflow_id, node_id, type, config)
            values (org_id, workflow_id, node_row_id, split_part(node ->> 'type', '.', 2), coalesce(node -> 'config', '{}'::jsonb));
        end if;
    end loop;

    update public.workflows set current_version_id = version_id where id = workflow_id returning * into workflow_row;
    return to_jsonb(workflow_row) || jsonb_build_object('current_version', jsonb_build_object(
        'id', version_id, 'version_number', 1, 'definition', p_definition
    ));
end;
$$;

create or replace function public.create_workflow_version(p_workflow_id uuid, p_definition jsonb)
returns jsonb
language plpgsql
security invoker
set search_path = public, auth, pg_temp
as $$
declare
    org_id uuid;
    new_version_id uuid;
    next_version integer;
    node jsonb;
    node_row_id uuid;
    version_row public.workflow_versions%rowtype;
begin
    select workflow.organization_id into org_id
    from public.workflows workflow
    where workflow.id = p_workflow_id
    for update;
    if org_id is null or not public.has_org_role(org_id, array['owner', 'admin', 'member']) then
        raise exception 'Workflow not found or access denied' using errcode = '42501';
    end if;

    select coalesce(max(version_number), 0) + 1 into next_version
    from public.workflow_versions where workflow_id = p_workflow_id;
    insert into public.workflow_versions (organization_id, workflow_id, version_number, definition, created_by)
        values (org_id, p_workflow_id, next_version, p_definition, auth.uid()) returning id into new_version_id;

    for node in select value from jsonb_array_elements(coalesce(p_definition -> 'nodes', '[]'::jsonb)) loop
        insert into public.nodes (organization_id, workflow_version_id, node_key, type, config, position_x, position_y)
        values (
            org_id,
            new_version_id,
            (node ->> 'id')::uuid,
            node ->> 'type',
            coalesce(node -> 'config', '{}'::jsonb),
            coalesce((node ->> 'position_x')::double precision, 0),
            coalesce((node ->> 'position_y')::double precision, 0)
        ) returning id into node_row_id;

        if node ->> 'type' in ('trigger.manual', 'trigger.webhook', 'trigger.schedule') then
            insert into public.triggers (organization_id, workflow_id, node_id, type, config)
            values (org_id, p_workflow_id, node_row_id, split_part(node ->> 'type', '.', 2), coalesce(node -> 'config', '{}'::jsonb));
        end if;
    end loop;

    update public.workflows set current_version_id = new_version_id where id = p_workflow_id;
    select * into version_row from public.workflow_versions where id = new_version_id;
    return to_jsonb(version_row);
end;
$$;

create or replace function public.audit_workflow_change()
returns trigger
language plpgsql
security definer
set search_path = public, auth, pg_temp
as $$
begin
    if tg_op = 'DELETE' then
        insert into public.audit_logs (organization_id, actor_id, action, target)
        values (old.organization_id, auth.uid(), 'delete.workflow', old.id::text);
        return old;
    end if;
    insert into public.audit_logs (organization_id, actor_id, action, target)
    values (new.organization_id, auth.uid(), lower(tg_op) || '.workflow', new.id::text);
    return new;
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

create or replace function public.mark_execution_enqueue_failed(p_execution_id uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, auth, pg_temp
as $$
declare
    org_id uuid;
    current_status text;
    execution_row public.executions%rowtype;
begin
    select execution.organization_id, execution.status into org_id, current_status
    from public.executions execution
    where execution.id = p_execution_id;
    if org_id is null or not public.has_org_role(org_id, array['owner', 'admin', 'member']) then
        raise exception 'Execution not found or access denied' using errcode = '42501';
    end if;
    if current_status <> 'queued' then
        return jsonb_build_object('id', p_execution_id, 'status', current_status);
    end if;

    update public.executions
    set status = 'failed', finished_at = now()
    where id = p_execution_id and status = 'queued'
    returning * into execution_row;
    if found then
        insert into public.execution_steps (
            organization_id, execution_id, status, error, finished_at
        ) values (
            execution_row.organization_id,
            execution_row.id,
            'failed',
            jsonb_build_object('message', 'The execution queue could not accept this run.'),
            now()
        );
    end if;
    return jsonb_build_object('id', p_execution_id, 'status', 'failed');
end;
$$;

create trigger workflows_audit_change
    after insert or update or delete on public.workflows
    for each row execute procedure public.audit_workflow_change();

alter table public.organizations enable row level security;
alter table public.organization_members enable row level security;
alter table public.workspaces enable row level security;
alter table public.workflows enable row level security;
alter table public.workflow_versions enable row level security;
alter table public.nodes enable row level security;
alter table public.connections enable row level security;
alter table public.triggers enable row level security;
alter table public.executions enable row level security;
alter table public.execution_steps enable row level security;
alter table public.subscriptions enable row level security;
alter table public.api_keys enable row level security;
alter table public.audit_logs enable row level security;

create policy organizations_read_member on public.organizations
    for select to authenticated using (public.has_org_role(id));
create policy memberships_read_self_or_admin on public.organization_members
    for select to authenticated using (user_id = auth.uid() or public.has_org_role(organization_id, array['owner', 'admin']));
create policy memberships_manage_admin on public.organization_members
    for all to authenticated using (public.has_org_role(organization_id, array['owner', 'admin']))
    with check (public.has_org_role(organization_id, array['owner', 'admin']));

create policy workspaces_read_member on public.workspaces
    for select to authenticated using (public.has_org_role(organization_id));
create policy workspaces_insert_editor on public.workspaces
    for insert to authenticated with check (public.has_org_role(organization_id, array['owner', 'admin', 'member']));
create policy workspaces_update_admin on public.workspaces
    for update to authenticated using (public.has_org_role(organization_id, array['owner', 'admin']))
    with check (public.has_org_role(organization_id, array['owner', 'admin']));
create policy workspaces_delete_admin on public.workspaces
    for delete to authenticated using (public.has_org_role(organization_id, array['owner', 'admin']));

create policy workflows_read_member on public.workflows
    for select to authenticated using (public.has_org_role(organization_id));
create policy workflows_insert_editor on public.workflows
    for insert to authenticated with check (public.has_org_role(organization_id, array['owner', 'admin', 'member']));
create policy workflows_update_editor on public.workflows
    for update to authenticated using (public.has_org_role(organization_id, array['owner', 'admin', 'member']))
    with check (public.has_org_role(organization_id, array['owner', 'admin', 'member']));
create policy workflows_delete_admin on public.workflows
    for delete to authenticated using (public.has_org_role(organization_id, array['owner', 'admin']));

create policy versions_read_member on public.workflow_versions
    for select to authenticated using (public.has_org_role(organization_id));
create policy versions_insert_editor on public.workflow_versions
    for insert to authenticated with check (public.has_org_role(organization_id, array['owner', 'admin', 'member']));
create policy nodes_read_member on public.nodes
    for select to authenticated using (public.has_org_role(organization_id));
create policy nodes_insert_editor on public.nodes
    for insert to authenticated with check (public.has_org_role(organization_id, array['owner', 'admin', 'member']));
create policy triggers_read_member on public.triggers
    for select to authenticated using (public.has_org_role(organization_id));
create policy triggers_insert_editor on public.triggers
    for insert to authenticated with check (public.has_org_role(organization_id, array['owner', 'admin', 'member']));

create policy connections_read_member on public.connections
    for select to authenticated using (public.has_org_role(organization_id));
create policy connections_manage_admin on public.connections
    for all to authenticated using (public.has_org_role(organization_id, array['owner', 'admin']))
    with check (public.has_org_role(organization_id, array['owner', 'admin']));

create policy executions_read_member on public.executions
    for select to authenticated using (public.has_org_role(organization_id));
create policy execution_steps_read_member on public.execution_steps
    for select to authenticated using (public.has_org_role(organization_id));
create policy subscriptions_read_admin on public.subscriptions
    for select to authenticated using (public.has_org_role(organization_id, array['owner', 'admin']));
create policy api_keys_read_admin on public.api_keys
    for select to authenticated using (public.has_org_role(organization_id, array['owner', 'admin']));
create policy api_keys_manage_owner on public.api_keys
    for all to authenticated using (public.has_org_role(organization_id, array['owner']))
    with check (public.has_org_role(organization_id, array['owner']));
create policy audit_logs_read_admin on public.audit_logs
    for select to authenticated using (public.has_org_role(organization_id, array['owner', 'admin']));

grant execute on function public.create_workflow(uuid, text, jsonb) to authenticated;
grant execute on function public.create_workflow_version(uuid, jsonb) to authenticated;
grant execute on function public.create_workflow_execution(uuid) to authenticated;
grant execute on function public.create_workflow_replay(uuid) to authenticated;
grant execute on function public.mark_execution_enqueue_failed(uuid) to authenticated;
revoke all on function public.has_org_role(uuid, text[]) from public, anon;
revoke all on function public.create_workflow(uuid, text, jsonb) from public, anon;
revoke all on function public.create_workflow_version(uuid, jsonb) from public, anon;
revoke all on function public.create_workflow_execution(uuid) from public, anon;
revoke all on function public.create_workflow_replay(uuid) from public, anon;
revoke all on function public.mark_execution_enqueue_failed(uuid) from public, anon;
grant execute on function public.has_org_role(uuid, text[]) to authenticated;
grant select, insert, update, delete on all tables in schema public to authenticated;
grant usage, select on all sequences in schema public to authenticated;