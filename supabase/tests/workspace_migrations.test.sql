create extension if not exists pgtap with schema extensions;

begin;

select plan(61);

select has_table('public', 'support_ticket_attachments', 'support attachment metadata table exists');
select has_table('public', 'organization_invitations', 'organization invitations table exists');
select has_table('public', 'organization_notification_preferences', 'notification preferences table exists');
select has_column('public', 'api_keys', 'key_prefix', 'API keys expose only a display prefix');
select has_column('public', 'api_keys', 'key_suffix', 'API keys expose only a display suffix');
select ok((select relrowsecurity from pg_class where oid = 'public.support_ticket_attachments'::regclass), 'support attachment metadata has RLS enabled');
select ok((select relrowsecurity from pg_class where oid = 'public.organization_invitations'::regclass), 'organization invitations have RLS enabled');
select ok((select relrowsecurity from pg_class where oid = 'public.organization_notification_preferences'::regclass), 'notification preferences have RLS enabled');
select ok(exists (select 1 from pg_policies where schemaname = 'storage' and tablename = 'objects' and policyname = 'support_attachment_upload_members'), 'support attachment uploads are policy guarded');
select ok(exists (select 1 from pg_policies where schemaname = 'storage' and tablename = 'objects' and policyname = 'support_attachment_read_members'), 'support attachment reads are policy guarded');
select ok(exists (select 1 from pg_policies where schemaname = 'public' and tablename = 'organization_invitations' and policyname = 'organization_invitations_read_admin'), 'invitation reads are policy guarded');
select ok(exists (select 1 from pg_policies where schemaname = 'public' and tablename = 'organization_notification_preferences' and policyname = 'notification_preferences_manage_self'), 'notification preferences are self-managed');
select ok(exists (select 1 from pg_policies where schemaname = 'public' and tablename = 'organizations' and policyname = 'organizations_update_admin'), 'organization edits are role guarded');
select ok(exists (select 1 from pg_policies where schemaname = 'public' and tablename = 'api_keys' and policyname = 'api_keys_read_admin'), 'API key reads remain limited to admins');
select ok((select relrowsecurity from pg_class where oid = 'public.api_keys'::regclass), 'API keys retain RLS');
select ok(not exists (select 1 from pg_policies where schemaname = 'public' and tablename = 'api_keys' and policyname = 'api_keys_manage_owner'), 'direct API key writes are not exposed through the old policy');
select ok(not has_table_privilege('authenticated', 'public.api_keys', 'INSERT'), 'authenticated users cannot directly insert API keys');
select ok(not has_table_privilege('authenticated', 'public.api_keys', 'UPDATE'), 'authenticated users cannot directly update API keys');
select ok(not has_table_privilege('authenticated', 'public.api_keys', 'DELETE'), 'authenticated users cannot directly delete API keys');
select ok(not has_table_privilege('authenticated', 'public.support_ticket_attachments', 'INSERT'), 'attachment metadata writes remain server controlled');
select ok(not has_table_privilege('authenticated', 'public.organization_invitations', 'INSERT'), 'authenticated users cannot create invitations directly');
select ok(not has_table_privilege('authenticated', 'public.organization_invitations', 'UPDATE'), 'authenticated users cannot update invitation fields directly');
select ok(has_column_privilege('authenticated', 'public.organization_invitations', 'accepted_at', 'UPDATE'), 'invitees retain only the acceptance-column update privilege');
select ok(not has_table_privilege('authenticated', 'public.organization_invitations', 'DELETE'), 'authenticated users cannot delete invitations directly');
select ok(not has_table_privilege('authenticated', 'public.organization_notification_preferences', 'DELETE'), 'users cannot delete notification preferences directly');
select has_function('public', 'delete_workflow', array['uuid'], 'workflow deletion uses the guarded RPC');
select is((select prosecdef from pg_proc where oid = 'public.delete_workflow(uuid)'::regprocedure), true, 'workflow deletion RPC runs with its protected owner context');
select ok(has_function_privilege('authenticated', 'public.delete_workflow(uuid)', 'EXECUTE'), 'authenticated users can request workflow deletion through the RPC');
select ok(not has_function_privilege('anon', 'public.delete_workflow(uuid)', 'EXECUTE'), 'anonymous users cannot request workflow deletion');
select has_function('public', 'get_dashboard_execution_metrics', array['uuid', 'timestamp with time zone', 'timestamp with time zone'], 'dashboard run metrics use a period aggregation RPC');
select is((select prosecdef from pg_proc where oid = 'public.get_dashboard_execution_metrics(uuid,timestamp with time zone,timestamp with time zone)'::regprocedure), false, 'dashboard metrics run as the authenticated caller so RLS stays in force');
select ok(has_function_privilege('authenticated', 'public.get_dashboard_execution_metrics(uuid,timestamp with time zone,timestamp with time zone)', 'EXECUTE'), 'authenticated users can read their dashboard metrics');
select ok(not has_function_privilege('anon', 'public.get_dashboard_execution_metrics(uuid,timestamp with time zone,timestamp with time zone)', 'EXECUTE'), 'anonymous users cannot read dashboard metrics');

insert into auth.users (id, email)
values
    ('00000000-0000-0000-0000-000000000101', 'owner-workspace-test@example.com'),
    ('00000000-0000-0000-0000-000000000102', 'outside-workspace-test@example.com');

insert into public.organizations (id, name)
values ('00000000-0000-0000-0000-000000000201', 'RLS test organization');

insert into public.organization_members (organization_id, user_id, role)
values ('00000000-0000-0000-0000-000000000201', '00000000-0000-0000-0000-000000000101', 'owner');

insert into public.workspaces (id, organization_id, name)
values ('00000000-0000-0000-0000-000000000202', '00000000-0000-0000-0000-000000000201', 'RLS test workspace');

insert into public.workflows (id, organization_id, workspace_id, name)
values ('00000000-0000-0000-0000-000000000207', '00000000-0000-0000-0000-000000000201', '00000000-0000-0000-0000-000000000202', 'Workflow delete cascade test');

insert into public.workflow_versions (id, organization_id, workflow_id, version_number, definition, created_by)
values ('00000000-0000-0000-0000-000000000208', '00000000-0000-0000-0000-000000000201', '00000000-0000-0000-0000-000000000207', 1, '{"nodes": [], "connections": []}', '00000000-0000-0000-0000-000000000101');

update public.workflows
set current_version_id = '00000000-0000-0000-0000-000000000208'
where id = '00000000-0000-0000-0000-000000000207';

insert into public.nodes (id, organization_id, workflow_version_id, node_key, type, config)
values ('00000000-0000-0000-0000-000000000209', '00000000-0000-0000-0000-000000000201', '00000000-0000-0000-0000-000000000208', '00000000-0000-0000-0000-000000000212', 'trigger.manual', '{"label": "When I run this"}');

insert into public.executions (id, organization_id, workflow_id, workflow_version_id, status, triggered_by)
values ('00000000-0000-0000-0000-000000000210', '00000000-0000-0000-0000-000000000201', '00000000-0000-0000-0000-000000000207', '00000000-0000-0000-0000-000000000208', 'failed', '00000000-0000-0000-0000-000000000101');

insert into public.execution_steps (id, organization_id, execution_id, node_id, status)
values ('00000000-0000-0000-0000-000000000211', '00000000-0000-0000-0000-000000000201', '00000000-0000-0000-0000-000000000210', '00000000-0000-0000-0000-000000000209', 'failed');

insert into public.api_keys (id, organization_id, name, key_hash, created_by)
values ('00000000-0000-0000-0000-000000000205', '00000000-0000-0000-0000-000000000201', 'RLS test key', repeat('a', 64), '00000000-0000-0000-0000-000000000101');

insert into public.support_tickets (id, organization_id, workspace_id, created_by, client_submission_id, subject)
values ('00000000-0000-0000-0000-000000000203', '00000000-0000-0000-0000-000000000201', '00000000-0000-0000-0000-000000000202', '00000000-0000-0000-0000-000000000101', '00000000-0000-0000-0000-000000000301', 'RLS test ticket');

insert into public.support_ticket_attachments (id, organization_id, workspace_id, ticket_id, uploaded_by, object_path, file_name, content_type, file_size)
values ('00000000-0000-0000-0000-000000000204', '00000000-0000-0000-0000-000000000201', '00000000-0000-0000-0000-000000000202', '00000000-0000-0000-0000-000000000203', '00000000-0000-0000-0000-000000000101', '00000000-0000-0000-0000-000000000201/00000000-0000-0000-0000-000000000202/00000000-0000-0000-0000-000000000203/evidence.txt', 'evidence.txt', 'text/plain', 8);

insert into public.organization_notification_preferences (organization_id, user_id)
values ('00000000-0000-0000-0000-000000000201', '00000000-0000-0000-0000-000000000101');

insert into public.organization_invitations (id, organization_id, email, role, invited_by)
values ('00000000-0000-0000-0000-000000000206', '00000000-0000-0000-0000-000000000201', 'Invitee-Workspace-Test@example.com', 'viewer', '00000000-0000-0000-0000-000000000101');

insert into auth.users (id, email)
values ('00000000-0000-0000-0000-000000000103', 'invitee-workspace-test@example.com');

set local role authenticated;
set local "request.jwt.claim.sub" = '00000000-0000-0000-0000-000000000101';
select is((select current_runs::integer from public.get_dashboard_execution_metrics('00000000-0000-0000-0000-000000000201', now() - interval '7 days', now() - interval '14 days')), 1, 'dashboard metrics count all current-period runs');
select is((select current_failed::integer from public.get_dashboard_execution_metrics('00000000-0000-0000-0000-000000000201', now() - interval '7 days', now() - interval '14 days')), 1, 'dashboard metrics count current-period outcomes');
select is((select count(*)::integer from public.api_keys where id = '00000000-0000-0000-0000-000000000205'), 1, 'organization owner can see their API key metadata');
select is((select count(*)::integer from public.organization_invitations where id = '00000000-0000-0000-0000-000000000206'), 1, 'organization owner can see their invitations');
select is((select count(*)::integer from public.organization_notification_preferences where organization_id = '00000000-0000-0000-0000-000000000201'), 1, 'user can see their own notification preferences');
select is((select count(*)::integer from public.support_ticket_attachments where id = '00000000-0000-0000-0000-000000000204'), 1, 'organization member can see attachment metadata');
select is((select count(*)::integer from public.support_tickets where id = '00000000-0000-0000-0000-000000000203'), 1, 'organization member can see their support ticket');

set local "request.jwt.claim.sub" = '00000000-0000-0000-0000-000000000102';
select is((select current_runs::integer from public.get_dashboard_execution_metrics('00000000-0000-0000-0000-000000000201', now() - interval '7 days', now() - interval '14 days')), 0, 'dashboard metrics do not reveal another organization run counts');
select is((select count(*)::integer from public.api_keys where id = '00000000-0000-0000-0000-000000000205'), 0, 'unrelated organization cannot see API key metadata');
select is((select count(*)::integer from public.organization_invitations where id = '00000000-0000-0000-0000-000000000206'), 0, 'unrelated organization cannot see invitations');
select is((select count(*)::integer from public.organization_notification_preferences where organization_id = '00000000-0000-0000-0000-000000000201'), 0, 'user cannot see another organization preference');
select is((select count(*)::integer from public.support_ticket_attachments where id = '00000000-0000-0000-0000-000000000204'), 0, 'unrelated organization cannot see attachment metadata');
select is((select count(*)::integer from public.support_tickets where id = '00000000-0000-0000-0000-000000000203'), 0, 'unrelated organization cannot see support tickets');

set local "request.jwt.claim.sub" = '00000000-0000-0000-0000-000000000103';
select is((select count(*)::integer from public.api_keys where id = '00000000-0000-0000-0000-000000000205'), 0, 'invited viewer cannot see API key metadata');
select is((select count(*)::integer from public.organization_invitations where id = '00000000-0000-0000-0000-000000000206'), 1, 'invited user can see their own invitation');
select is((select count(*)::integer from public.support_ticket_attachments where id = '00000000-0000-0000-0000-000000000204'), 1, 'invited viewer can read organization attachment metadata');
select is((select count(*)::integer from public.support_tickets where id = '00000000-0000-0000-0000-000000000203'), 1, 'invited viewer can read organization support tickets');
select is((select role from public.organization_members where organization_id = '00000000-0000-0000-0000-000000000201' and user_id = '00000000-0000-0000-0000-000000000103'), 'viewer', 'signup trigger adds invitee with the requested role');
select is((select count(*)::integer from public.organization_members where user_id = '00000000-0000-0000-0000-000000000103'), 1, 'invited user is not given a separate personal organization');
select is((select invited_user_id from public.organization_invitations where id = '00000000-0000-0000-0000-000000000206'), '00000000-0000-0000-0000-000000000103'::uuid, 'signup trigger binds the invitation to the matching user');
select ok((select accepted_at is not null from public.organization_invitations where id = '00000000-0000-0000-0000-000000000206'), 'signup trigger marks the invitation accepted');

set local "request.jwt.claim.sub" = '00000000-0000-0000-0000-000000000102';
select throws_ok(
    $$select public.delete_workflow('00000000-0000-0000-0000-000000000207'::uuid)$$,
    'PT404',
    'Workflow not found.',
    'unrelated user cannot delete another organization workflow'
);

set local "request.jwt.claim.sub" = '00000000-0000-0000-0000-000000000101';
select lives_ok(
    $$select public.delete_workflow('00000000-0000-0000-0000-000000000207'::uuid)$$,
    'owner can atomically delete a workflow with run history'
);
select is((select count(*)::integer from public.workflows where id = '00000000-0000-0000-0000-000000000207'), 0, 'workflow row is deleted');
select is((select count(*)::integer from public.workflow_versions where workflow_id = '00000000-0000-0000-0000-000000000207'), 0, 'saved versions are deleted with the workflow');
select is((select count(*)::integer from public.nodes where workflow_version_id = '00000000-0000-0000-0000-000000000208'), 0, 'version nodes are deleted with the workflow');
select is((select count(*)::integer from public.executions where workflow_id = '00000000-0000-0000-0000-000000000207'), 0, 'execution history is deleted before its versions');
select is((select count(*)::integer from public.execution_steps where execution_id = '00000000-0000-0000-0000-000000000210'), 0, 'execution steps are deleted with execution history');

reset role;
select * from finish();
rollback;