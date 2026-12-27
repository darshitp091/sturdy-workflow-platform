create extension if not exists pgtap with schema extensions;

begin;

select plan(126);

select has_table('public', 'support_ticket_attachments', 'support attachment metadata table exists');
select has_table('public', 'organization_invitations', 'organization invitations table exists');
select has_table('public', 'organization_notification_preferences', 'notification preferences table exists');
select has_column('public', 'api_keys', 'key_prefix', 'API keys expose only a display prefix');
select has_column('public', 'api_keys', 'key_suffix', 'API keys expose only a display suffix');
select has_column('public', 'subscriptions', 'billing_event_occurred_at', 'Paddle subscriptions track the last event time');
select has_column('public', 'organizations', 'trial_started_at', 'organizations record when the one-time trial began');
select has_column('public', 'subscriptions', 'scheduled_cancel_at', 'Paddle subscription cancellation time is stored');
select has_column('public', 'billing_checkout_attempts', 'use_trial', 'checkout reservations record trial eligibility');
select has_column('public', 'billing_webhook_events', 'occurred_at', 'Paddle webhook events retain their provider event time');
select has_function('public', 'process_paddle_webhook_event', array['text', 'text', 'timestamp with time zone', 'uuid', 'text', 'text', 'text', 'text', 'text', 'timestamp with time zone', 'timestamp with time zone', 'timestamp with time zone', 'timestamp with time zone', 'boolean', 'integer', 'text'], 'Paddle subscription webhook RPC accepts trial dates and price type');
select has_table('public', 'billing_checkout_attempts', 'Paddle checkout attempts are serialized per organization');
select has_table('public', 'billing_transactions', 'Paddle transaction and refund state is persisted');
select has_column('public', 'billing_transactions', 'refund_status', 'Paddle refund state is tracked on the transaction');
select has_function('public', 'reserve_paddle_checkout', array['uuid', 'text', 'boolean'], 'Paddle checkout reservation records one-time trial eligibility');
select has_function('public', 'reserve_paddle_refund', array['text', 'uuid', 'text', 'text', 'timestamp with time zone'], 'Paddle refund requests are reserved against a paid transaction');
select has_function('public', 'process_paddle_transaction_event', array['text', 'text', 'timestamp with time zone', 'text', 'uuid', 'text', 'text', 'text', 'boolean', 'text'], 'Paddle completed transaction webhook has an atomic persistence RPC');
select has_function('public', 'process_paddle_adjustment_event', array['text', 'text', 'timestamp with time zone', 'text', 'text', 'text', 'text', 'text', 'text'], 'Paddle adjustment webhook has an atomic persistence RPC');
select has_function('public', 'finalize_paddle_checkout', array['uuid', 'text', 'text'], 'Paddle checkout finalization RPC exists');
select has_function('public', 'release_paddle_checkout', array['uuid', 'text'], 'Paddle checkout release RPC exists');
select ok(has_function_privilege('service_role', 'public.reserve_paddle_checkout(uuid,text,boolean)', 'EXECUTE'), 'backend service can reserve Paddle checkout');
select ok(not has_function_privilege('authenticated', 'public.reserve_paddle_checkout(uuid,text,boolean)', 'EXECUTE'), 'authenticated users cannot call the Paddle checkout reservation RPC');
select ok(has_function_privilege('service_role', 'public.reserve_paddle_refund(text,uuid,text,text,timestamp with time zone)', 'EXECUTE'), 'backend service can reserve a Paddle refund request');
select ok(not has_function_privilege('authenticated', 'public.reserve_paddle_refund(text,uuid,text,text,timestamp with time zone)', 'EXECUTE'), 'authenticated users cannot directly reserve Paddle refunds');
select ok((select relrowsecurity from pg_class where oid = 'public.billing_transactions'::regclass), 'billing transaction records have RLS enabled');
select ok(has_table_privilege('authenticated', 'public.billing_transactions', 'SELECT'), 'authenticated users receive only RLS-filtered billing transaction reads');
select ok(not has_table_privilege('anon', 'public.billing_transactions', 'SELECT'), 'anonymous users cannot read billing transaction records');
select ok(exists (select 1 from pg_policies where schemaname = 'public' and tablename = 'billing_transactions' and policyname = 'billing_transactions_read_admin'), 'billing transaction reads are limited to organization admins');
select ok(not has_table_privilege('authenticated', 'public.billing_checkout_attempts', 'SELECT'), 'authenticated users cannot read Paddle checkout reservations');
select ok(not has_table_privilege('anon', 'public.billing_checkout_attempts', 'SELECT'), 'anonymous users cannot read Paddle checkout reservations');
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
select has_table('public', 'ai_provider_credentials', 'BYO AI provider credentials are stored per organization');
select has_table('public', 'ai_workflow_builder_usage', 'AI workflow-builder prompt usage is stored per organization and month');
select ok((select relrowsecurity from pg_class where oid = 'public.ai_provider_credentials'::regclass), 'BYO AI credentials have RLS enabled');
select ok((select relrowsecurity from pg_class where oid = 'public.ai_workflow_builder_usage'::regclass), 'AI prompt usage has RLS enabled');
select ok(not has_table_privilege('authenticated', 'public.ai_provider_credentials', 'SELECT'), 'authenticated users cannot read encrypted AI credentials directly');
select ok(not has_table_privilege('authenticated', 'public.ai_provider_credentials', 'INSERT'), 'authenticated users cannot write encrypted AI credentials directly');
select ok(not has_table_privilege('anon', 'public.ai_provider_credentials', 'SELECT'), 'anonymous users cannot read encrypted AI credentials');
select ok(not has_table_privilege('authenticated', 'public.ai_workflow_builder_usage', 'SELECT'), 'authenticated users cannot read AI usage counters directly');
select has_function('public', 'consume_ai_workflow_builder_prompt', array['uuid', 'integer'], 'AI prompt consumption is atomic and plan-capped');
select ok(has_function_privilege('service_role', 'public.consume_ai_workflow_builder_prompt(uuid,integer)', 'EXECUTE'), 'backend service can consume an AI builder prompt');
select ok(not has_function_privilege('authenticated', 'public.consume_ai_workflow_builder_prompt(uuid,integer)', 'EXECUTE'), 'authenticated users cannot consume AI builder prompts directly');
select has_function('public', 'current_organization_plan', array['uuid'], 'effective plan lookup exists for entitlement enforcement');
select has_function('public', 'create_workspace_with_plan_limit', array['uuid', 'text'], 'workspace creation uses an atomic plan limit RPC');
select has_function('public', 'create_organization_invitation_with_plan_limit', array['uuid', 'text', 'text', 'uuid'], 'seat reservations use an atomic invitation RPC');
select has_trigger('public', 'support_tickets', 'support_tickets_prioritize_pro', 'Pro support tickets enter the priority queue automatically');
select ok(has_function_privilege('authenticated', 'public.create_workspace_with_plan_limit(uuid,text)', 'EXECUTE'), 'authenticated owners and admins can request guarded workspace creation');
select ok(has_function_privilege('service_role', 'public.create_organization_invitation_with_plan_limit(uuid,text,text,uuid)', 'EXECUTE'), 'backend service can reserve an organization seat');
select ok(not has_function_privilege('authenticated', 'public.create_organization_invitation_with_plan_limit(uuid,text,text,uuid)', 'EXECUTE'), 'authenticated users cannot bypass the server invitation flow');
select ok(not has_table_privilege('authenticated', 'public.workspaces', 'INSERT'), 'authenticated users cannot bypass workspace entitlement checks');
select ok(not has_table_privilege('authenticated', 'public.organization_members', 'INSERT'), 'authenticated users cannot bypass seat reservations by inserting members');
select ok(not has_table_privilege('authenticated', 'public.organization_members', 'UPDATE'), 'authenticated users cannot directly change organization membership roles');
select ok(not has_table_privilege('authenticated', 'public.organization_members', 'DELETE'), 'authenticated users cannot bypass membership and seat management');
select ok(not has_function_privilege('anon', 'public.create_workspace_with_plan_limit(uuid,text)', 'EXECUTE'), 'anonymous users cannot create workspaces');

insert into auth.users (id, email)
values
    ('00000000-0000-0000-0000-000000000101', 'owner-workspace-test@example.com'),
    ('00000000-0000-0000-0000-000000000102', 'outside-workspace-test@example.com');

insert into public.organizations (id, name)
values ('00000000-0000-0000-0000-000000000201', 'RLS test organization');

select is(
    public.reserve_paddle_checkout('00000000-0000-0000-0000-000000000201', 'standard', true),
    true,
    'first Paddle checkout reservation is accepted'
);
select is(
    public.reserve_paddle_checkout('00000000-0000-0000-0000-000000000201', 'pro', true),
    false,
    'parallel Paddle checkout reservation is refused'
);
select is(
    public.finalize_paddle_checkout('00000000-0000-0000-0000-000000000201', 'standard', 'txn_paddle_order_test'),
    true,
    'reserved Paddle checkout is finalized with its transaction ID'
);
select is(
    public.process_paddle_webhook_event(
        'evt_paddle_order_new', 'subscription.activated', '2026-12-23T12:00:00Z'::timestamptz,
        '00000000-0000-0000-0000-000000000201', 'standard', 'sub_paddle_order_test', 'ctm_paddle_order_test',
        'pri_cccccccccccccccccccccccccc', 'active', '2027-01-01T00:00:00Z'::timestamptz,
        null, null, '2026-12-16T12:00:00Z'::timestamptz, true, 100, null
    ) ->> 'entitlement_updated',
    'true',
    'Paddle subscription event applies its execution limit'
);
select is(
    (select count(*)::integer from public.billing_checkout_attempts where organization_id = '00000000-0000-0000-0000-000000000201'),
    0,
    'a successful Paddle subscription event releases the pending checkout reservation'
);
select is(
    (select jsonb_build_object('status', status, 'execution_limit', execution_limit, 'billing_event_occurred_at', billing_event_occurred_at)
     from public.subscriptions where organization_id = '00000000-0000-0000-0000-000000000201'),
    jsonb_build_object('status', 'active', 'execution_limit', 100, 'billing_event_occurred_at', '2026-12-23T12:00:00Z'::timestamptz),
    'Paddle subscription stores the cap and event ordering timestamp'
);
select is(
    (select occurred_at from public.billing_webhook_events where event_id = 'evt_paddle_order_new'),
    '2026-12-23T12:00:00Z'::timestamptz,
    'Paddle webhook audit row stores occurred_at'
);
select is(
    (select trial_started_at from public.organizations where id = '00000000-0000-0000-0000-000000000201'),
    '2026-12-16T12:00:00Z'::timestamptz,
    'trial-enabled price marks one-time trial use even after conversion'
);
select is(
    public.process_paddle_webhook_event(
        'evt_paddle_order_stale', 'subscription.canceled', '2026-12-22T12:00:00Z'::timestamptz,
        '00000000-0000-0000-0000-000000000201', 'standard', 'sub_paddle_order_test', 'ctm_paddle_order_test',
        'pri_aaaaaaaaaaaaaaaaaaaaaaaaaa', 'canceled', '2027-01-01T00:00:00Z'::timestamptz,
        null, null, null, false, 100, null
    ) ->> 'stale',
    'true',
    'Out-of-order Paddle event is recorded as stale'
);
select is(
    (select jsonb_build_object('status', status, 'execution_limit', execution_limit, 'billing_event_occurred_at', billing_event_occurred_at)
     from public.subscriptions where organization_id = '00000000-0000-0000-0000-000000000201'),
    jsonb_build_object('status', 'active', 'execution_limit', 100, 'billing_event_occurred_at', '2026-12-23T12:00:00Z'::timestamptz),
    'Stale Paddle event does not overwrite subscription state or cap'
);
select is(
    public.process_paddle_webhook_event(
        'evt_paddle_order_stale', 'subscription.canceled', '2026-12-24T12:00:00Z'::timestamptz,
        '00000000-0000-0000-0000-000000000201', 'standard', 'sub_paddle_order_test', 'ctm_paddle_order_test',
        'pri_aaaaaaaaaaaaaaaaaaaaaaaaaa', 'canceled', '2027-01-01T00:00:00Z'::timestamptz,
        null, null, null, false, 100, null
    ) ->> 'duplicate',
    'true',
    'Repeated Paddle event ID remains idempotent'
);

insert into public.billing_transactions (
    environment, paddle_transaction_id, paddle_subscription_id, organization_id, paid_at, currency_code
) values
    ('sandbox', 'txn_refund_window_test', 'sub_paddle_order_test', '00000000-0000-0000-0000-000000000201', '2026-12-20T12:00:00Z', 'INR'),
    ('sandbox', 'txn_refund_expired_test', 'sub_paddle_order_test', '00000000-0000-0000-0000-000000000201', '2026-12-20T12:00:00Z', 'INR');

select is(
    public.reserve_paddle_refund(
        'sandbox', '00000000-0000-0000-0000-000000000201', 'sub_paddle_order_test',
        'txn_refund_window_test', '2026-12-22T11:59:59Z'::timestamptz
    ) ->> 'eligible',
    'true',
    'refund request is accepted before the 48-hour cutoff'
);
select is(
    public.reserve_paddle_refund(
        'sandbox', '00000000-0000-0000-0000-000000000201', 'sub_paddle_order_test',
        'txn_refund_window_test', '2026-12-22T12:00:00Z'::timestamptz
    ) ->> 'status',
    'requested',
    'a repeated refund request cannot be reserved twice'
);
select is(
    public.reserve_paddle_refund(
        'sandbox', '00000000-0000-0000-0000-000000000201', 'sub_paddle_order_test',
        'txn_refund_expired_test', '2026-12-22T12:00:01Z'::timestamptz
    ) ->> 'status',
    'outside_refund_window',
    'refund request is rejected after the 48-hour cutoff'
);

select is(
    public.process_paddle_webhook_event(
        'evt_paddle_trial_canceled', 'subscription.canceled', '2026-12-24T13:00:00Z'::timestamptz,
        '00000000-0000-0000-0000-000000000201', 'standard', 'sub_paddle_order_test', 'ctm_paddle_order_test',
        'pri_cccccccccccccccccccccccccc', 'canceled', '2027-01-01T00:00:00Z'::timestamptz,
        null, null, '2026-12-16T12:00:00Z'::timestamptz, true, 100, null
    ) ->> 'entitlement_updated',
    'true',
    'canceled trial subscription updates its Paddle billing state'
);
select is(
    public.reserve_paddle_checkout('00000000-0000-0000-0000-000000000201', 'pro', true),
    false,
    'organization cannot reserve a second trial checkout'
);
select is(
    public.reserve_paddle_checkout('00000000-0000-0000-0000-000000000201', 'pro', false),
    true,
    'organization can reserve a paid rejoin without another trial'
);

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