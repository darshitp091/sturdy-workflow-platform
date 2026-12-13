from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from starlette.concurrency import run_in_threadpool

from app.ai_workflows import generate_workflow_drafts, get_ai_status
from app.auth import AuthContext, require_auth
from app.billing import create_sandbox_checkout, get_billing_status, handle_paddle_webhook
from app.config import get_settings
from app.execution_queue import enqueue_execution, get_execution_queue
from app.integrations import (
    complete_connection,
    create_connect_session,
    disconnect_connection,
    list_provider_catalog,
    list_workspace_connections,
    restricted_egress_ready,
)
from app.schemas import (
    AIWorkflowDraftRequest,
    BillingCheckoutRequest,
    IntegrationConnectRequest,
    IntegrationConnectionCompleteRequest,
    SupportAIDraftRequest,
    SupportAIDraftReviewRequest,
    SupportTicketCreateRequest,
    SupportTicketMessageCreateRequest,
    SupportTicketStatusRequest,
    WorkflowCreate,
    WorkflowDefinition,
    WorkflowPatch,
    WorkspaceCreate,
)
from app.sentry_triage import MAX_SENTRY_WEBHOOK_BYTES, receive_sentry_webhook
from app.sentry_triage import SENTRY_WEBHOOK_RESOURCE_MAX_LENGTH
from app.support import (
    add_support_message,
    create_support_ticket,
    generate_support_ai_draft,
    get_support_ticket,
    list_support_tickets,
    review_support_ai_draft,
    set_support_ticket_status,
)
from app.supabase_client import supabase_request
from worker.runner import PROVIDER_OPERATIONS, validate_provider_config

router = APIRouter()


async def _read_request_body_limited(request: Request, maximum_bytes: int, detail: str) -> bytes:
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > maximum_bytes:
            raise HTTPException(status_code=413, detail=detail)
    return bytes(body)


@router.get("/billing/status")
async def get_workspace_billing_status(
    workspace_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    return await get_billing_status(context, workspace_id)


@router.post("/billing/checkout")
async def create_billing_checkout(
    request: BillingCheckoutRequest,
    context: AuthContext = Depends(require_auth),
) -> dict[str, str]:
    return await create_sandbox_checkout(context, workspace_id=request.workspace_id, plan=request.plan)


@router.post("/billing/webhook")
async def paddle_webhook(
    request: Request,
    signature: str | None = Header(default=None, alias="Paddle-Signature"),
) -> dict[str, Any]:
    raw_body = await _read_request_body_limited(request, 1024 * 1024, "Paddle webhook payload is too large.")
    return await handle_paddle_webhook(raw_body, signature or "")


@router.post("/sentry/webhook")
async def sentry_webhook(
    request: Request,
    signature: str | None = Header(default=None, alias="Sentry-Hook-Signature"),
    resource: str = Header(default="issue", alias="Sentry-Hook-Resource", max_length=SENTRY_WEBHOOK_RESOURCE_MAX_LENGTH),
) -> dict[str, Any]:
    raw_body = await _read_request_body_limited(request, MAX_SENTRY_WEBHOOK_BYTES, "Sentry webhook payload is too large.")
    return await receive_sentry_webhook(raw_body, signature or "", resource)


@router.get("/support/tickets")
async def get_support_tickets(
    workspace_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    return await list_support_tickets(context, workspace_id)


@router.post("/support/tickets")
async def post_support_ticket(
    request: SupportTicketCreateRequest,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    return await create_support_ticket(
        context,
        workspace_id=request.workspace_id,
        submission_id=request.submission_id,
        subject=request.subject,
        category=request.category,
        message=request.message,
    )


@router.get("/support/tickets/{ticket_id}")
async def get_support_ticket_detail(
    ticket_id: UUID,
    workspace_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    return await get_support_ticket(context, workspace_id=workspace_id, ticket_id=ticket_id)


@router.post("/support/tickets/{ticket_id}/messages")
async def post_support_ticket_message(
    ticket_id: UUID,
    request: SupportTicketMessageCreateRequest,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    return await add_support_message(
        context,
        workspace_id=request.workspace_id,
        ticket_id=ticket_id,
        body=request.body,
        internal=request.internal,
    )


@router.patch("/support/tickets/{ticket_id}/status")
async def patch_support_ticket_status(
    ticket_id: UUID,
    request: SupportTicketStatusRequest,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    return await set_support_ticket_status(
        context,
        workspace_id=request.workspace_id,
        ticket_id=ticket_id,
        status=request.status,
    )


@router.post("/support/tickets/{ticket_id}/ai-draft")
async def post_support_ai_draft(
    ticket_id: UUID,
    request: SupportAIDraftRequest,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    return await generate_support_ai_draft(context, workspace_id=request.workspace_id, ticket_id=ticket_id)


@router.get("/ai/status")
async def get_sturdy_ai_status(
    workspace_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    return await get_ai_status(context, workspace_id)


@router.post("/ai/workflow-drafts")
async def post_ai_workflow_drafts(
    request: AIWorkflowDraftRequest,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    return await generate_workflow_drafts(
        context,
        workspace_id=request.workspace_id,
        prompt=request.prompt,
        max_drafts=request.max_drafts,
        ai_disclosure_accepted=request.ai_disclosure_accepted,
    )


@router.post("/support/tickets/{ticket_id}/ai-draft/review")
async def review_support_ticket_ai_draft(
    ticket_id: UUID,
    request: SupportAIDraftReviewRequest,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    return await review_support_ai_draft(
        context,
        workspace_id=request.workspace_id,
        ticket_id=ticket_id,
        status=request.status,
    )


@router.get("/integrations/catalog")
async def get_integrations_catalog(
    context: AuthContext = Depends(require_auth),
) -> list[dict[str, Any]]:
    return await list_provider_catalog()


@router.get("/integrations/connections")
async def get_integration_connections(
    workspace_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    return await list_workspace_connections(context, workspace_id)


@router.post("/integrations/connect-session")
async def create_integration_connect_session(
    request: IntegrationConnectRequest,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    return await create_connect_session(
        context,
        workspace_id=request.workspace_id,
        provider=request.provider,
        integration_id=request.integration_id,
    )


@router.post("/integrations/connections")
async def save_integration_connection(
    request: IntegrationConnectionCompleteRequest,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    return await complete_connection(
        context,
        workspace_id=request.workspace_id,
        provider=request.provider,
        integration_id=request.integration_id,
        connection_id=request.connection_id,
    )


@router.delete("/integrations/connections/{connection_record_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_integration_connection(
    connection_record_id: UUID,
    workspace_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> Response:
    await disconnect_connection(context, workspace_id=workspace_id, connection_record_id=connection_record_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/auth/me")
async def get_current_user(context: AuthContext = Depends(require_auth)) -> dict[str, Any]:
    return context.user


@router.get("/organizations")
async def list_organizations(context: AuthContext = Depends(require_auth)) -> list[dict[str, Any]]:
    memberships = await supabase_request(
        "rest/v1/organization_members",
        context.access_token,
        params={"select": "organization_id", "user_id": f"eq.{context.user['id']}", "order": "created_at.asc"},
    )
    ids = [row["organization_id"] for row in memberships if row.get("organization_id")]
    if not ids:
        return []
    return await supabase_request(
        "rest/v1/organizations",
        context.access_token,
        params={
            "select": "id,name,plan,trial_ends_at,created_at",
            "id": f"in.({','.join(ids)})",
            "order": "created_at.asc",
        },
    )


@router.get("/workspaces")
async def list_workspaces(context: AuthContext = Depends(require_auth)) -> list[dict[str, Any]]:
    return await supabase_request(
        "rest/v1/workspaces",
        context.access_token,
        params={"select": "id,organization_id,name,created_at", "order": "created_at.asc"},
    )


@router.post("/workspaces", status_code=status.HTTP_201_CREATED)
async def create_workspace(
    request: WorkspaceCreate,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    result = await supabase_request(
        "rest/v1/workspaces",
        context.access_token,
        method="POST",
        params={"select": "id,organization_id,name,created_at"},
        payload=request.model_dump(mode="json"),
        prefer="return=representation",
    )
    return result[0]


@router.get("/workflows")
async def list_workflows(
    workspace_id: UUID | None = None,
    context: AuthContext = Depends(require_auth),
) -> list[dict[str, Any]]:
    params = {"select": "id,workspace_id,organization_id,name,status,current_version_id,created_at,updated_at", "order": "updated_at.desc"}
    if workspace_id:
        params["workspace_id"] = f"eq.{workspace_id}"
    return await supabase_request("rest/v1/workflows", context.access_token, params=params)


@router.post("/workflows", status_code=status.HTTP_201_CREATED)
async def create_workflow(
    request: WorkflowCreate,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    result = await supabase_request(
        "rest/v1/rpc/create_workflow",
        context.access_token,
        method="POST",
        payload={
            "p_workspace_id": str(request.workspace_id),
            "p_name": request.name,
            "p_definition": request.definition.model_dump(mode="json"),
        },
    )
    if isinstance(result, list):
        return result[0]
    return result


@router.get("/workflows/{workflow_id}")
async def get_workflow(
    workflow_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    rows = await supabase_request(
        "rest/v1/workflows",
        context.access_token,
        params={"select": "id,workspace_id,organization_id,name,status,current_version_id,created_at,updated_at", "id": f"eq.{workflow_id}", "limit": "1"},
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Workflow not found.")
    workflow = rows[0]
    if workflow.get("current_version_id"):
        versions = await supabase_request(
            "rest/v1/workflow_versions",
            context.access_token,
            params={"select": "id,version_number,definition,created_at", "id": f"eq.{workflow['current_version_id']}", "limit": "1"},
        )
        workflow["current_version"] = versions[0] if versions else None
    return workflow


@router.patch("/workflows/{workflow_id}")
async def update_workflow(
    workflow_id: UUID,
    request: WorkflowPatch,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    changes = request.model_dump(exclude_unset=True, exclude_none=True)
    if not changes:
        raise HTTPException(status_code=422, detail="Provide a workflow name or status to update.")
    rows = await supabase_request(
        "rest/v1/workflows",
        context.access_token,
        method="PATCH",
        params={"id": f"eq.{workflow_id}", "select": "id,workspace_id,organization_id,name,status,current_version_id,created_at,updated_at"},
        payload=changes,
        prefer="return=representation",
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Workflow not found.")
    return rows[0]


@router.delete("/workflows/{workflow_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_workflow(
    workflow_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> Response:
    await supabase_request(
        "rest/v1/workflows",
        context.access_token,
        method="DELETE",
        params={"id": f"eq.{workflow_id}"},
        prefer="return=minimal",
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/workflows/{workflow_id}/versions")
async def list_workflow_versions(
    workflow_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> list[dict[str, Any]]:
    return await supabase_request(
        "rest/v1/workflow_versions",
        context.access_token,
        params={"select": "id,workflow_id,version_number,definition,created_by,created_at", "workflow_id": f"eq.{workflow_id}", "order": "version_number.desc"},
    )


@router.post("/workflows/{workflow_id}/versions", status_code=status.HTTP_201_CREATED)
async def create_workflow_version(
    workflow_id: UUID,
    definition: WorkflowDefinition,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    result = await supabase_request(
        "rest/v1/rpc/create_workflow_version",
        context.access_token,
        method="POST",
        payload={"p_workflow_id": str(workflow_id), "p_definition": definition.model_dump(mode="json")},
    )
    if isinstance(result, list):
        return result[0]
    return result


@router.get("/executions")
async def list_executions(
    limit: int = 50,
    context: AuthContext = Depends(require_auth),
) -> list[dict[str, Any]]:
    bounded_limit = min(max(limit, 1), 100)
    return await supabase_request(
        "rest/v1/executions",
        context.access_token,
        params={"select": "id,workflow_id,workflow_version_id,organization_id,status,started_at,finished_at,triggered_by", "order": "started_at.desc", "limit": str(bounded_limit)},
    )


@router.get("/executions/{execution_id}")
async def get_execution(
    execution_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    rows = await supabase_request(
        "rest/v1/executions",
        context.access_token,
        params={"select": "id,workflow_id,workflow_version_id,organization_id,status,started_at,finished_at,triggered_by,created_at", "id": f"eq.{execution_id}", "limit": "1"},
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Execution not found.")
    return rows[0]


@router.get("/executions/{execution_id}/steps")
async def list_execution_steps(
    execution_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> list[dict[str, Any]]:
    return await supabase_request(
        "rest/v1/execution_steps",
        context.access_token,
        params={"select": "id,execution_id,node_id,status,input,output,error,started_at,finished_at,created_at", "execution_id": f"eq.{execution_id}", "order": "created_at.asc"},
    )


@router.post("/workflows/{workflow_id}/execute", status_code=status.HTTP_202_ACCEPTED)
async def execute_workflow(
    workflow_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    if not get_settings().redis_url:
        raise HTTPException(status_code=503, detail="The execution queue is not configured.")
    queue = await run_in_threadpool(get_execution_queue)
    workflows = await supabase_request(
        "rest/v1/workflows",
        context.access_token,
        params={"select": "id,current_version_id", "id": f"eq.{workflow_id}", "limit": "1"},
    )
    if not workflows:
        raise HTTPException(status_code=404, detail="Workflow not found.")
    workflow = workflows[0]
    version_id = workflow.get("current_version_id")
    if not version_id:
        raise HTTPException(status_code=409, detail="Save a workflow version before running it.")

    versions = await supabase_request(
        "rest/v1/workflow_versions",
        context.access_token,
        params={"select": "definition", "id": f"eq.{version_id}", "limit": "1"},
    )
    if not versions:
        raise HTTPException(status_code=409, detail="The current workflow version is unavailable.")
    definition = WorkflowDefinition.model_validate(versions[0]["definition"])
    if not any(node.type == "trigger.manual" for node in definition.nodes):
        raise HTTPException(status_code=422, detail="Add a manual trigger before running this workflow.")
    provider_nodes = [node for node in definition.nodes if node.type in PROVIDER_OPERATIONS]
    if provider_nodes:
        if not restricted_egress_ready():
            raise HTTPException(status_code=503, detail="Restricted provider egress is not configured for this deployment.")
        for node in provider_nodes:
            try:
                validate_provider_config(node.type, node.config)
            except ValueError as error:
                raise HTTPException(status_code=422, detail=str(error)) from error
    unsupported_types = sorted({
        node.type for node in definition.nodes
        if node.type not in {"trigger.manual", "action.set", *PROVIDER_OPERATIONS}
    })
    if unsupported_types:
        raise HTTPException(
            status_code=422,
            detail="This execution build does not support one or more workflow operations.",
        )

    created = await supabase_request(
        "rest/v1/rpc/create_workflow_execution",
        context.access_token,
        method="POST",
        payload={"p_workflow_id": str(workflow_id)},
    )
    execution = created[0] if isinstance(created, list) else created
    execution_id = UUID(execution["id"])
    try:
        await run_in_threadpool(enqueue_execution, queue, execution_id)
    except Exception as error:
        try:
            await supabase_request(
                "rest/v1/rpc/mark_execution_enqueue_failed",
                context.access_token,
                method="POST",
                payload={"p_execution_id": str(execution_id)},
            )
        except HTTPException:
            pass
        raise HTTPException(status_code=503, detail="The execution could not be added to the queue.") from error
    return {"id": str(execution_id), "workflow_id": str(workflow_id), "status": "queued"}


@router.post("/executions/{execution_id}/replay", status_code=status.HTTP_202_ACCEPTED)
async def replay_execution(
    execution_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    if not get_settings().redis_url:
        raise HTTPException(status_code=503, detail="The execution queue is not configured.")
    queue = await run_in_threadpool(get_execution_queue)
    source_rows = await supabase_request(
        "rest/v1/executions",
        context.access_token,
        params={"select": "id,status", "id": f"eq.{execution_id}", "limit": "1"},
    )
    if not source_rows:
        raise HTTPException(status_code=404, detail="Execution not found.")
    if source_rows[0]["status"] != "failed":
        raise HTTPException(status_code=409, detail="Only failed executions can be replayed.")

    created = await supabase_request(
        "rest/v1/rpc/create_workflow_replay",
        context.access_token,
        method="POST",
        payload={"p_execution_id": str(execution_id)},
    )
    replay = created[0] if isinstance(created, list) else created
    replay_id = UUID(replay["id"])
    try:
        await run_in_threadpool(enqueue_execution, queue, replay_id)
    except Exception as error:
        try:
            await supabase_request(
                "rest/v1/rpc/mark_execution_enqueue_failed",
                context.access_token,
                method="POST",
                payload={"p_execution_id": str(replay_id)},
            )
        except HTTPException:
            pass
        raise HTTPException(status_code=503, detail="The replay could not be added to the queue.") from error
    return {"id": str(replay_id), "status": "queued", "replayed_execution_id": str(execution_id)}