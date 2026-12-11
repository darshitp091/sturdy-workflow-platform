create table public.support_tickets (
    id uuid primary key default gen_random_uuid(),
    organization_id uuid not null references public.organizations(id) on delete cascade,
    workspace_id uuid not null,
    created_by uuid references auth.users(id) on delete set null,
    client_submission_id uuid not null,
    subject text not null check (char_length(btrim(subject)) between 1 and 160),
    category text not null default 'general' check (category in ('general', 'billing', 'bug', 'security')),
    status text not null default 'open' check (status in ('open', 'pending', 'closed')),
    priority text not null default 'normal' check (priority in ('low', 'normal', 'high')),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    last_message_at timestamptz not null default now(),
    unique (organization_id, id),
    unique (organization_id, client_submission_id),
    foreign key (organization_id, workspace_id)
        references public.workspaces(organization_id, id) on delete cascade
);

create table public.support_ticket_messages (
    id uuid primary key default gen_random_uuid(),
    organization_id uuid not null references public.organizations(id) on delete cascade,
    ticket_id uuid not null,
    author_id uuid references auth.users(id) on delete set null,
    author_type text not null check (author_type in ('member', 'staff')),
    body text not null check (char_length(btrim(body)) between 1 and 10000),
    is_internal boolean not null default false,
    delivery_status text not null default 'not_applicable'
        check (delivery_status in ('not_applicable', 'awaiting_workspace_email', 'sent')),
    created_at timestamptz not null default now(),
    unique (organization_id, id),
    foreign key (organization_id, ticket_id)
        references public.support_tickets(organization_id, id) on delete cascade
);

create table public.support_ticket_ai_drafts (
    organization_id uuid not null references public.organizations(id) on delete cascade,
    ticket_id uuid not null,
    summary text not null check (char_length(summary) between 1 and 2000),
    reply_draft text not null check (char_length(reply_draft) between 1 and 10000),
    status text not null default 'pending_review' check (status in ('pending_review', 'approved', 'rejected')),
    generated_at timestamptz not null default now(),
    reviewed_by uuid references auth.users(id) on delete set null,
    reviewed_at timestamptz,
    primary key (organization_id, ticket_id),
    foreign key (organization_id, ticket_id)
        references public.support_tickets(organization_id, id) on delete cascade
);

create index support_tickets_org_updated_idx
    on public.support_tickets(organization_id, updated_at desc);
create index support_tickets_workspace_status_idx
    on public.support_tickets(organization_id, workspace_id, status, last_message_at desc);
create index support_ticket_messages_ticket_created_idx
    on public.support_ticket_messages(organization_id, ticket_id, created_at);

create trigger support_tickets_set_updated_at before update on public.support_tickets
    for each row execute procedure public.set_updated_at();

alter table public.support_tickets enable row level security;
alter table public.support_ticket_messages enable row level security;
alter table public.support_ticket_ai_drafts enable row level security;

grant select on public.support_tickets to authenticated;
grant select on public.support_ticket_messages to authenticated;
grant select on public.support_ticket_ai_drafts to authenticated;
grant all on public.support_tickets, public.support_ticket_messages, public.support_ticket_ai_drafts to service_role;

create policy support_tickets_read_members on public.support_tickets
    for select to authenticated using (
        public.has_org_role(organization_id, array['owner', 'admin', 'member', 'viewer'])
    );
create policy support_ticket_messages_read_members on public.support_ticket_messages
    for select to authenticated using (
        public.has_org_role(organization_id, array['owner', 'admin', 'member', 'viewer'])
        and (not is_internal or public.has_org_role(organization_id, array['owner', 'admin']))
    );
create policy support_ticket_ai_drafts_read_admin on public.support_ticket_ai_drafts
    for select to authenticated using (public.has_org_role(organization_id, array['owner', 'admin']));

create or replace function public.create_support_ticket(
    p_workspace_id uuid,
    p_submission_id uuid,
    p_subject text,
    p_category text,
    p_body text
)
returns jsonb
language plpgsql
security definer
set search_path = public, auth, pg_temp
as $$
declare
    v_organization_id uuid;
    ticket_row public.support_tickets%rowtype;
    message_row public.support_ticket_messages%rowtype;
begin
    select workspace.organization_id into v_organization_id
    from public.workspaces workspace
    where workspace.id = p_workspace_id;

    if v_organization_id is null or not public.has_org_role(v_organization_id, array['owner', 'admin', 'member']) then
        raise exception 'Workspace not found or access denied' using errcode = '42501';
    end if;
    if p_submission_id is null
       or char_length(btrim(coalesce(p_subject, ''))) not between 1 and 160
       or char_length(btrim(coalesce(p_body, ''))) not between 1 and 10000
       or p_category not in ('general', 'billing', 'bug', 'security') then
        raise exception 'Support ticket fields are invalid' using errcode = '23514';
    end if;

    insert into public.support_tickets (
        organization_id, workspace_id, created_by, client_submission_id, subject, category
    ) values (
        v_organization_id, p_workspace_id, auth.uid(), p_submission_id, btrim(p_subject), p_category
    ) on conflict (organization_id, client_submission_id) do nothing
    returning * into ticket_row;

    if ticket_row.id is null then
        select * into ticket_row
        from public.support_tickets
        where support_tickets.organization_id = v_organization_id
          and client_submission_id = p_submission_id;
        if ticket_row.created_by is distinct from auth.uid() then
            raise exception 'Submission ID is already in use' using errcode = '42501';
        end if;
        select * into message_row
        from public.support_ticket_messages
        where support_ticket_messages.organization_id = ticket_row.organization_id
          and support_ticket_messages.ticket_id = ticket_row.id
        order by created_at
        limit 1;
        return jsonb_build_object('ticket', to_jsonb(ticket_row), 'message', to_jsonb(message_row), 'duplicate', true);
    end if;

    insert into public.support_ticket_messages (
        organization_id, ticket_id, author_id, author_type, body, delivery_status
    ) values (
        v_organization_id, ticket_row.id, auth.uid(), 'member', btrim(p_body), 'not_applicable'
    ) returning * into message_row;

    update public.support_tickets
    set last_message_at = now(), updated_at = now()
    where id = ticket_row.id;

    return jsonb_build_object('ticket', to_jsonb(ticket_row), 'message', to_jsonb(message_row), 'duplicate', false);
end;
$$;

create or replace function public.add_support_ticket_message(
    p_workspace_id uuid,
    p_ticket_id uuid,
    p_body text,
    p_is_internal boolean default false
)
returns jsonb
language plpgsql
security definer
set search_path = public, auth, pg_temp
as $$
declare
    ticket_row public.support_tickets%rowtype;
    member_role text;
    author_kind text;
    delivery_state text;
    message_row public.support_ticket_messages%rowtype;
begin
    select ticket.* into ticket_row
    from public.support_tickets ticket
    where ticket.id = p_ticket_id and ticket.workspace_id = p_workspace_id
    for update;
    if ticket_row.id is null or not public.has_org_role(ticket_row.organization_id, array['owner', 'admin', 'member', 'viewer']) then
        raise exception 'Ticket not found or access denied' using errcode = '42501';
    end if;
    select membership.role into member_role
    from public.organization_members membership
    where membership.organization_id = ticket_row.organization_id and membership.user_id = auth.uid();
    if member_role is null or member_role = 'viewer' then
        raise exception 'Ticket reply is not allowed' using errcode = '42501';
    end if;
    if char_length(btrim(coalesce(p_body, ''))) not between 1 and 10000 then
        raise exception 'Support message must contain between 1 and 10000 characters' using errcode = '23514';
    end if;
    if p_is_internal and member_role not in ('owner', 'admin') then
        raise exception 'Only staff can add internal notes' using errcode = '42501';
    end if;
    if ticket_row.status = 'closed' then
        raise exception 'Reopen this ticket before replying' using errcode = '23514';
    end if;

    author_kind := case when member_role in ('owner', 'admin') then 'staff' else 'member' end;
    delivery_state := case when author_kind = 'staff' and not p_is_internal then 'awaiting_workspace_email' else 'not_applicable' end;
    insert into public.support_ticket_messages (
        organization_id, ticket_id, author_id, author_type, body, is_internal, delivery_status
    ) values (
        ticket_row.organization_id, ticket_row.id, auth.uid(), author_kind, btrim(p_body), p_is_internal, delivery_state
    ) returning * into message_row;

    update public.support_tickets
    set status = case when author_kind = 'member' and status = 'pending' then 'open' else status end,
        last_message_at = now(),
        updated_at = now()
    where id = ticket_row.id;
    return to_jsonb(message_row);
end;
$$;

create or replace function public.set_support_ticket_status(
    p_workspace_id uuid,
    p_ticket_id uuid,
    p_status text
)
returns jsonb
language plpgsql
security definer
set search_path = public, auth, pg_temp
as $$
declare
    ticket_row public.support_tickets%rowtype;
begin
    select ticket.* into ticket_row
    from public.support_tickets ticket
    where ticket.id = p_ticket_id and ticket.workspace_id = p_workspace_id
    for update;
    if ticket_row.id is null or not public.has_org_role(ticket_row.organization_id, array['owner', 'admin']) then
        raise exception 'Ticket not found or access denied' using errcode = '42501';
    end if;
    if p_status not in ('open', 'pending', 'closed') then
        raise exception 'Ticket status is invalid' using errcode = '23514';
    end if;
    update public.support_tickets
    set status = p_status, updated_at = now()
    where id = p_ticket_id
    returning * into ticket_row;
    return to_jsonb(ticket_row);
end;
$$;

create or replace function public.upsert_support_ticket_ai_draft(
    p_workspace_id uuid,
    p_ticket_id uuid,
    p_summary text,
    p_reply_draft text
)
returns jsonb
language plpgsql
security definer
set search_path = public, auth, pg_temp
as $$
declare
    ticket_row public.support_tickets%rowtype;
    draft_row public.support_ticket_ai_drafts%rowtype;
begin
    select ticket.* into ticket_row
    from public.support_tickets ticket
    where ticket.id = p_ticket_id and ticket.workspace_id = p_workspace_id
    for update;
    if ticket_row.id is null or not public.has_org_role(ticket_row.organization_id, array['owner', 'admin']) then
        raise exception 'Ticket not found or access denied' using errcode = '42501';
    end if;
    if char_length(btrim(coalesce(p_summary, ''))) not between 1 and 2000
       or char_length(btrim(coalesce(p_reply_draft, ''))) not between 1 and 10000 then
        raise exception 'AI draft content is invalid' using errcode = '23514';
    end if;
    if exists (
        select 1 from public.support_ticket_ai_drafts draft
        where draft.organization_id = ticket_row.organization_id
          and draft.ticket_id = ticket_row.id
          and draft.generated_at > now() - interval '30 seconds'
    ) then
        raise exception 'AI drafting is rate limited for this ticket' using errcode = 'P0001';
    end if;
    insert into public.support_ticket_ai_drafts (
        organization_id, ticket_id, summary, reply_draft, status, generated_at, reviewed_by, reviewed_at
    ) values (
        ticket_row.organization_id, ticket_row.id, btrim(p_summary), btrim(p_reply_draft), 'pending_review', now(), null, null
    ) on conflict (organization_id, ticket_id) do update set
        summary = excluded.summary,
        reply_draft = excluded.reply_draft,
        status = 'pending_review',
        generated_at = now(),
        reviewed_by = null,
        reviewed_at = null
    returning * into draft_row;
    return to_jsonb(draft_row);
end;
$$;

create or replace function public.review_support_ticket_ai_draft(
    p_workspace_id uuid,
    p_ticket_id uuid,
    p_status text
)
returns jsonb
language plpgsql
security definer
set search_path = public, auth, pg_temp
as $$
declare
    ticket_row public.support_tickets%rowtype;
    draft_row public.support_ticket_ai_drafts%rowtype;
begin
    select ticket.* into ticket_row
    from public.support_tickets ticket
    where ticket.id = p_ticket_id and ticket.workspace_id = p_workspace_id;
    if ticket_row.id is null or not public.has_org_role(ticket_row.organization_id, array['owner', 'admin']) then
        raise exception 'Ticket not found or access denied' using errcode = '42501';
    end if;
    if p_status not in ('approved', 'rejected') then
        raise exception 'Draft review action is invalid' using errcode = '23514';
    end if;
    update public.support_ticket_ai_drafts
    set status = p_status, reviewed_by = auth.uid(), reviewed_at = now()
    where organization_id = ticket_row.organization_id and ticket_id = ticket_row.id
    returning * into draft_row;
    if draft_row.ticket_id is null then
        raise exception 'AI draft not found' using errcode = 'P0002';
    end if;
    return to_jsonb(draft_row);
end;
$$;

revoke all on function public.create_support_ticket(uuid, uuid, text, text, text) from public, anon;
revoke all on function public.add_support_ticket_message(uuid, uuid, text, boolean) from public, anon;
revoke all on function public.set_support_ticket_status(uuid, uuid, text) from public, anon;
revoke all on function public.upsert_support_ticket_ai_draft(uuid, uuid, text, text) from public, anon;
revoke all on function public.review_support_ticket_ai_draft(uuid, uuid, text) from public, anon;
grant execute on function public.create_support_ticket(uuid, uuid, text, text, text) to authenticated;
grant execute on function public.add_support_ticket_message(uuid, uuid, text, boolean) to authenticated;
grant execute on function public.set_support_ticket_status(uuid, uuid, text) to authenticated;
grant execute on function public.upsert_support_ticket_ai_draft(uuid, uuid, text, text) to authenticated;
grant execute on function public.review_support_ticket_ai_draft(uuid, uuid, text) to authenticated;