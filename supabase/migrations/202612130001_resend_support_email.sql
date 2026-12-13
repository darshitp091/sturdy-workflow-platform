alter table public.support_ticket_messages
    drop constraint support_ticket_messages_delivery_status_check;

update public.support_ticket_messages
set delivery_status = 'pending'
where delivery_status = 'awaiting_workspace_email';

alter table public.support_ticket_messages
    add constraint support_ticket_messages_delivery_status_check
    check (delivery_status in ('not_applicable', 'pending', 'sent', 'failed'));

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
    delivery_state := case when author_kind = 'staff' and not p_is_internal then 'pending' else 'not_applicable' end;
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

create or replace function public.mark_support_ticket_message_delivery(
    p_workspace_id uuid,
    p_ticket_id uuid,
    p_message_id uuid,
    p_delivery_status text
)
returns jsonb
language plpgsql
security definer
set search_path = public, auth, pg_temp
as $$
declare
    ticket_row public.support_tickets%rowtype;
    message_row public.support_ticket_messages%rowtype;
begin
    select ticket.* into ticket_row
    from public.support_tickets ticket
    where ticket.id = p_ticket_id and ticket.workspace_id = p_workspace_id
    for update;
    if ticket_row.id is null or not public.has_org_role(ticket_row.organization_id, array['owner', 'admin']) then
        raise exception 'Ticket not found or access denied' using errcode = '42501';
    end if;
    if p_delivery_status not in ('pending', 'sent', 'failed') then
        raise exception 'Email delivery status is invalid' using errcode = '23514';
    end if;
    select message.* into message_row
    from public.support_ticket_messages message
    where message.id = p_message_id
      and message.ticket_id = ticket_row.id
      and message.organization_id = ticket_row.organization_id
      and message.author_type = 'staff'
      and not message.is_internal
    for update;
    if message_row.id is null then
        raise exception 'Ticket reply not found or access denied' using errcode = '42501';
    end if;
    update public.support_ticket_messages
    set delivery_status = p_delivery_status
    where id = message_row.id
    returning * into message_row;
    return to_jsonb(message_row);
end;
$$;

revoke all on function public.mark_support_ticket_message_delivery(uuid, uuid, uuid, text) from public, anon;
grant execute on function public.mark_support_ticket_message_delivery(uuid, uuid, uuid, text) to authenticated;