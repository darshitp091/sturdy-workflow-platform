begin;

create or replace function public.delete_workflow(p_workflow_id uuid)
returns void
language plpgsql
security definer
set search_path = public, auth, pg_temp
as $$
declare
    target_organization_id uuid;
begin
    select organization_id into target_organization_id
    from public.workflows
    where id = p_workflow_id
    for update;

    if target_organization_id is null then
        raise exception 'Workflow not found.' using errcode = 'P0002';
    end if;

    if not public.has_org_role(target_organization_id, array['owner', 'admin']) then
        raise exception 'Workflow not found or access denied.' using errcode = '42501';
    end if;

    delete from public.executions
    where organization_id = target_organization_id and workflow_id = p_workflow_id;

    delete from public.workflows
    where organization_id = target_organization_id and id = p_workflow_id;
end;
$$;

revoke all on function public.delete_workflow(uuid) from public, anon;
grant execute on function public.delete_workflow(uuid) to authenticated;

commit;