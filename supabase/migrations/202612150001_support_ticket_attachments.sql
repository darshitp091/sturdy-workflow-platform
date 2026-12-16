create table public.support_ticket_attachments (
    id uuid primary key default gen_random_uuid(),
    organization_id uuid not null references public.organizations(id) on delete cascade,
    workspace_id uuid not null,
    ticket_id uuid not null,
    uploaded_by uuid references auth.users(id) on delete set null,
    object_path text not null unique,
    file_name text not null check (char_length(file_name) between 1 and 180),
    content_type text not null check (content_type in ('application/pdf', 'image/jpeg', 'image/png', 'text/csv', 'text/plain')),
    file_size integer not null check (file_size between 1 and 5242880),
    created_at timestamptz not null default now(),
    foreign key (organization_id, workspace_id)
        references public.workspaces(organization_id, id) on delete cascade,
    foreign key (organization_id, ticket_id)
        references public.support_tickets(organization_id, id) on delete cascade
);

create index support_ticket_attachments_ticket_created_idx
    on public.support_ticket_attachments(organization_id, ticket_id, created_at);

alter table public.support_ticket_attachments enable row level security;
revoke all on public.support_ticket_attachments from public, anon, authenticated;
grant select on public.support_ticket_attachments to authenticated;
grant all on public.support_ticket_attachments to service_role;

create policy support_ticket_attachments_read_members on public.support_ticket_attachments
    for select to authenticated using (
        public.has_org_role(organization_id, array['owner', 'admin', 'member', 'viewer'])
    );

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values (
    'support-attachments',
    'support-attachments',
    false,
    5242880,
    array['application/pdf', 'image/jpeg', 'image/png', 'text/csv', 'text/plain']
)
on conflict (id) do update
    set public = false,
        file_size_limit = 5242880,
        allowed_mime_types = excluded.allowed_mime_types;

create policy support_attachment_upload_members on storage.objects
    for insert to authenticated with check (
        bucket_id = 'support-attachments'
        and exists (
            select 1
            from public.support_tickets ticket
            where ticket.organization_id::text = split_part(name, '/', 1)
              and ticket.workspace_id::text = split_part(name, '/', 2)
              and ticket.id::text = split_part(name, '/', 3)
              and public.has_org_role(ticket.organization_id, array['owner', 'admin', 'member'])
        )
    );

create policy support_attachment_read_members on storage.objects
    for select to authenticated using (
        bucket_id = 'support-attachments'
        and exists (
            select 1
            from public.support_ticket_attachments attachment
            where attachment.object_path = name
              and public.has_org_role(attachment.organization_id, array['owner', 'admin', 'member', 'viewer'])
        )
    );