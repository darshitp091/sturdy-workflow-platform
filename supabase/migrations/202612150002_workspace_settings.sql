create table public.organization_invitations (
    id uuid primary key default gen_random_uuid(),
    organization_id uuid not null references public.organizations(id) on delete cascade,
    email text not null check (char_length(email) between 3 and 254),
    role text not null check (role in ('member', 'viewer')),
    invited_by uuid references auth.users(id) on delete set null,
    invited_user_id uuid references auth.users(id) on delete set null,
    created_at timestamptz not null default now(),
    expires_at timestamptz not null default now() + interval '7 days',
    accepted_at timestamptz,
    check (expires_at > created_at)
);

create unique index organization_invitations_pending_email_idx
    on public.organization_invitations (organization_id, lower(email))
    where accepted_at is null;

alter table public.organization_invitations enable row level security;
revoke all on public.organization_invitations from public, anon, authenticated;
grant select on public.organization_invitations to authenticated;
grant update (accepted_at) on public.organization_invitations to authenticated;
grant all on public.organization_invitations to service_role;

create policy organization_invitations_read_admin on public.organization_invitations
    for select to authenticated using (
        public.has_org_role(organization_id, array['owner', 'admin']) or invited_user_id = auth.uid()
    );
create policy organization_invitations_update_admin_or_invitee on public.organization_invitations
    for update to authenticated using (
        public.has_org_role(organization_id, array['owner', 'admin']) or invited_user_id = auth.uid()
    ) with check (
        public.has_org_role(organization_id, array['owner', 'admin']) or invited_user_id = auth.uid()
    );
create policy organization_invitations_delete_admin on public.organization_invitations
    for delete to authenticated using (public.has_org_role(organization_id, array['owner', 'admin']));
create table public.organization_notification_preferences (
    organization_id uuid not null references public.organizations(id) on delete cascade,
    user_id uuid not null references auth.users(id) on delete cascade,
    workflow_failure_emails boolean not null default true,
    support_update_emails boolean not null default true,
    updated_at timestamptz not null default now(),
    primary key (organization_id, user_id)
);

alter table public.organization_notification_preferences enable row level security;
revoke all on public.organization_notification_preferences from public, anon, authenticated;
grant select, insert, update on public.organization_notification_preferences to authenticated;
grant all on public.organization_notification_preferences to service_role;

create policy notification_preferences_manage_self on public.organization_notification_preferences
    for all to authenticated using (
        user_id = auth.uid() and public.has_org_role(organization_id)
    ) with check (
        user_id = auth.uid() and public.has_org_role(organization_id)
    );

create policy organizations_update_admin on public.organizations
    for update to authenticated using (public.has_org_role(id, array['owner', 'admin']))
    with check (public.has_org_role(id, array['owner', 'admin']));
revoke update on public.organizations from authenticated;
grant update (name) on public.organizations to authenticated;

create or replace function public.create_org_for_new_user()
returns trigger
language plpgsql
security definer
set search_path = public, auth, pg_temp
as $$
declare
    invitation public.organization_invitations%rowtype;
    new_org_id uuid;
    org_name text;
    matched_invitation boolean := false;
begin
    for invitation in
        select *
        from public.organization_invitations
        where lower(email) = lower(new.email)
          and invited_user_id is null
          and accepted_at is null
          and expires_at > now()
        order by created_at asc
        for update skip locked
    loop
        insert into public.organization_members (organization_id, user_id, role)
            values (invitation.organization_id, new.id, invitation.role)
            on conflict (organization_id, user_id) do nothing;
        update public.organization_invitations
            set invited_user_id = new.id,
                accepted_at = now()
            where id = invitation.id;
        matched_invitation := true;
    end loop;

    if matched_invitation then
        return new;
    end if;

    org_name := coalesce(
        nullif(trim(new.raw_user_meta_data ->> 'organization_name'), ''),
        nullif(split_part(coalesce(new.email, 'My workspace'), '@', 1), '') || '''s workspace'
    );
    insert into public.organizations (name) values (left(org_name, 120)) returning id into new_org_id;
    insert into public.organization_members (organization_id, user_id, role)
        values (new_org_id, new.id, 'owner');
    insert into public.workspaces (organization_id, name)
        values (new_org_id, 'General');
    return new;
end;
$$;

grant execute on function public.create_org_for_new_user() to service_role;