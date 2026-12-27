create or replace function public.current_organization_plan(p_organization_id uuid)
returns text
language sql
stable
security definer
set search_path = public, pg_temp
as $$
    select case
        when coalesce(
            case
                when organization.plan = 'trial' then (
                    select subscription.plan
                    from public.subscriptions subscription
                    where subscription.organization_id = organization.id
                      and subscription.status in ('trialing', 'active')
                      and subscription.plan in ('standard', 'pro')
                    order by subscription.created_at desc
                    limit 1
                )
                else organization.plan
            end,
            'standard'
        ) = 'pro' then 'pro'
        else 'standard'
    end
    from public.organizations organization
    where organization.id = p_organization_id;
$$;

revoke all on function public.current_organization_plan(uuid) from public, anon, authenticated;
grant execute on function public.current_organization_plan(uuid) to service_role;

create or replace function public.create_workspace_with_plan_limit(p_organization_id uuid, p_name text)
returns jsonb
language plpgsql
security definer
set search_path = public, auth, pg_temp
as $$
declare
    organization_row public.organizations%rowtype;
    workspace_row public.workspaces%rowtype;
    current_plan text;
    existing_workspaces integer;
begin
    select * into organization_row
    from public.organizations
    where id = p_organization_id
    for update;

    if organization_row.id is null or not public.has_org_role(p_organization_id, array['owner', 'admin']) then
        return jsonb_build_object('status', 'access_denied');
    end if;
    if char_length(btrim(coalesce(p_name, ''))) not between 1 and 120 then
        return jsonb_build_object('status', 'invalid_name');
    end if;

    current_plan := coalesce(public.current_organization_plan(p_organization_id), 'standard');
    select count(*) into existing_workspaces
    from public.workspaces
    where organization_id = p_organization_id;

    if current_plan = 'standard' and existing_workspaces >= 1 then
        return jsonb_build_object('status', 'workspace_limit');
    end if;

    insert into public.workspaces (organization_id, name)
    values (p_organization_id, btrim(p_name))
    returning * into workspace_row;
    return jsonb_build_object('status', 'created', 'workspace', to_jsonb(workspace_row));
end;
$$;

revoke all on function public.create_workspace_with_plan_limit(uuid, text) from public, anon;
grant execute on function public.create_workspace_with_plan_limit(uuid, text) to authenticated;

revoke insert on public.workspaces from authenticated;
revoke insert, update, delete on public.organization_members from authenticated;

create or replace function public.create_organization_invitation_with_plan_limit(
    p_organization_id uuid,
    p_email text,
    p_role text,
    p_invited_by uuid
)
returns jsonb
language plpgsql
security definer
set search_path = public, auth, pg_temp
as $$
declare
    organization_row public.organizations%rowtype;
    invitation_row public.organization_invitations%rowtype;
    current_plan text;
    current_seats bigint;
begin
    select * into organization_row
    from public.organizations
    where id = p_organization_id
    for update;

    if organization_row.id is null then
        return jsonb_build_object('status', 'organization_not_found');
    end if;
    if not exists (
        select 1
        from public.organization_members membership
        where membership.organization_id = p_organization_id
          and membership.user_id = p_invited_by
          and membership.role in ('owner', 'admin')
    ) then
        return jsonb_build_object('status', 'access_denied');
    end if;
    if p_role not in ('member', 'viewer') or char_length(btrim(coalesce(p_email, ''))) not between 3 and 254 then
        return jsonb_build_object('status', 'invalid_invitation');
    end if;
    if exists (
        select 1
        from public.organization_members membership
        join auth.users account on account.id = membership.user_id
        where membership.organization_id = p_organization_id
          and lower(account.email) = lower(p_email)
    ) then
        return jsonb_build_object('status', 'already_member');
    end if;
    delete from public.organization_invitations
    where organization_id = p_organization_id
      and lower(email) = lower(p_email)
      and accepted_at is null
      and expires_at <= now();
    if exists (
        select 1
        from public.organization_invitations
        where organization_id = p_organization_id
          and lower(email) = lower(p_email)
          and accepted_at is null
          and expires_at > now()
    ) then
        return jsonb_build_object('status', 'invitation_active');
    end if;

    current_plan := coalesce(public.current_organization_plan(p_organization_id), 'standard');
    select
        (select count(*) from public.organization_members where organization_id = p_organization_id)
        +
        (select count(*) from public.organization_invitations
         where organization_id = p_organization_id
           and accepted_at is null
           and expires_at > now())
    into current_seats;

    if current_plan = 'standard' and current_seats >= 3 then
        return jsonb_build_object('status', 'seat_limit');
    end if;

    insert into public.organization_invitations (organization_id, email, role, invited_by)
    values (p_organization_id, lower(btrim(p_email)), p_role, p_invited_by)
    returning * into invitation_row;
    return jsonb_build_object('status', 'created', 'invitation', to_jsonb(invitation_row));
end;
$$;

revoke all on function public.create_organization_invitation_with_plan_limit(uuid, text, text, uuid) from public, anon, authenticated;
grant execute on function public.create_organization_invitation_with_plan_limit(uuid, text, text, uuid) to service_role;

create or replace function public.prioritize_support_ticket_for_plan()
returns trigger
language plpgsql
security definer
set search_path = public, pg_temp
as $$
begin
    if public.current_organization_plan(new.organization_id) = 'pro' then
        new.priority := 'high';
    end if;
    return new;
end;
$$;

create trigger support_tickets_prioritize_pro
    before insert on public.support_tickets
    for each row execute procedure public.prioritize_support_ticket_for_plan();