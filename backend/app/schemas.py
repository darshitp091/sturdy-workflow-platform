import re
from typing import Annotated, Any, Literal, Union
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.capabilities import validate_workflow_graph

FORBIDDEN_CREDENTIAL_KEYS = {
    "api_key",
    "apikey",
    "access_token",
    "refresh_token",
    "client_secret",
    "password",
    "secret",
    "token",
    "authorization",
}
SENSITIVE_VALUE_PATTERNS = (
    re.compile(r"\b(?:api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|password|secret|token|authorization)\s*[:=]\s*[^\s,;]{8,}", re.IGNORECASE),
    re.compile(r"\b(?:sk-(?:ar-v1-)?[A-Za-z0-9_-]{20,}|xox[baprs]-[A-Za-z0-9-]{15,}|gh[pousr]_[A-Za-z0-9]{20,}|pdl_(?:sdbx_)?[A-Za-z0-9_-]{20,}|ya29\.[A-Za-z0-9_-]{20,})\b"),
)


class WorkflowNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    type: str = Field(min_length=1, max_length=120)
    config: dict[str, Any] = Field(default_factory=dict)
    position_x: float = Field(default=0, allow_inf_nan=False)
    position_y: float = Field(default=0, allow_inf_nan=False)


class WorkflowConnection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: UUID
    target: UUID
    source_handle: str | None = Field(default=None, max_length=120)
    target_handle: str | None = Field(default=None, max_length=120)


class WorkflowDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nodes: list[WorkflowNode] = Field(default_factory=list, max_length=100)
    connections: list[WorkflowConnection] = Field(default_factory=list, max_length=500)

    @model_validator(mode="after")
    def validate_graph(self) -> "WorkflowDefinition":
        node_ids = {node.id for node in self.nodes}
        if len(node_ids) != len(self.nodes):
            raise ValueError("Node IDs must be unique.")
        if any(edge.source not in node_ids or edge.target not in node_ids for edge in self.connections):
            raise ValueError("Every connection must reference an existing node.")
        for node in self.nodes:
            if _has_secret_key(node.config) or _has_secret_value(node.config):
                raise ValueError("Store credentials in an integration connection, not node configuration.")
        validate_workflow_graph(self.nodes, self.connections)
        if len(self.model_dump_json()) > 64 * 1024:
            raise ValueError("Workflow definitions must be smaller than 64 KiB.")
        return self


def _has_secret_key(value: Any) -> bool:
    if isinstance(value, dict):
        return any(
            "".join(character for character in key.lower() if character.isalnum())
            in {"apikey", "accesstoken", "refreshtoken", "clientsecret", "password", "secret", "token", "authorization"}
            or key.lower() in FORBIDDEN_CREDENTIAL_KEYS
            or _has_secret_key(nested)
            for key, nested in value.items()
        )
    if isinstance(value, list):
        return any(_has_secret_key(item) for item in value)
    return False


def _has_secret_value(value: Any) -> bool:
    if isinstance(value, str):
        return any(pattern.search(value) for pattern in SENSITIVE_VALUE_PATTERNS)
    if isinstance(value, dict):
        return any(_has_secret_value(nested) for nested in value.values())
    if isinstance(value, list):
        return any(_has_secret_value(item) for item in value)
    return False


class WorkspaceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    organization_id: UUID
    name: str = Field(min_length=1, max_length=120)

    @field_validator("name", mode="before")
    @classmethod
    def normalize_name(cls, value: Any) -> Any:
        if isinstance(value, str):
            normalized = value.strip()
            if not normalized:
                raise ValueError("Name must not be blank.")
            return normalized
        return value


class OrganizationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)

    @field_validator("name", mode="before")
    @classmethod
    def normalize_name(cls, value: Any) -> Any:
        if isinstance(value, str):
            normalized = value.strip()
            if not normalized:
                raise ValueError("Organization name must not be blank.")
            return normalized
        return value


class AIProviderCredentialUpsert(BaseModel):
    model_config = ConfigDict(extra="forbid")

    api_key: str = Field(min_length=8, max_length=4096)


class APIKeyCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)

    @field_validator("name", mode="before")
    @classmethod
    def normalize_name(cls, value: Any) -> Any:
        if isinstance(value, str):
            normalized = value.strip()
            if not normalized:
                raise ValueError("API key name must not be blank.")
            return normalized
        return value


class OrganizationInvitationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=254)
    role: Literal["member", "viewer"] = "member"

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: Any) -> Any:
        if isinstance(value, str):
            normalized = value.strip().lower()
            if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", normalized):
                raise ValueError("Enter a valid email address.")
            return normalized
        return value


class NotificationPreferencesUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workflow_failure_emails: bool
    support_update_emails: bool


class IntegrationConnectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: UUID
    provider: str = Field(min_length=1, max_length=120, pattern=r"^[a-z0-9][a-z0-9._-]*$")
    integration_id: str = Field(min_length=1, max_length=200, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class IntegrationConnectionCompleteRequest(IntegrationConnectRequest):
    connection_id: str = Field(min_length=1, max_length=255, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]*$")


class BillingCheckoutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: UUID
    plan: Literal["standard", "pro"]
    billing_interval: Literal["monthly", "yearly"] = "monthly"


class BillingWorkspaceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: UUID


class BillingTrialPlanRequest(BillingWorkspaceRequest):
    plan: Literal["standard", "pro"]
    billing_interval: Literal["monthly", "yearly"] = "monthly"


class BillingTrialPlanUpdateRequest(BillingTrialPlanRequest):
    expected_amount: str = Field(pattern=r"^[0-9]{1,20}$")
    expected_currency_code: str = Field(pattern=r"^[A-Z]{3}$")


class SupportTicketCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: UUID
    submission_id: UUID
    subject: str = Field(min_length=1, max_length=160)
    category: Literal["general", "billing", "bug", "security"] = "general"
    message: str = Field(min_length=1, max_length=10000)


class SupportTicketMessageCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: UUID
    body: str = Field(min_length=1, max_length=10000)
    internal: bool = False


class SupportTicketStatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: UUID
    status: Literal["open", "pending", "closed"]


class SupportAIDraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: UUID


class AIWorkflowDraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: UUID
    prompt: str = Field(min_length=1, max_length=2000)
    max_drafts: int = Field(default=1, ge=1, le=3)
    ai_disclosure_accepted: Literal[True]

    @field_validator("prompt", mode="before")
    @classmethod
    def normalize_prompt(cls, value: Any) -> Any:
        if isinstance(value, str):
            normalized = value.strip()
            if not normalized:
                raise ValueError("Describe the automation you want to draft.")
            return normalized
        return value


class AIWorkflowGraphNodeProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z][A-Za-z0-9_-]*$")
    type: str = Field(min_length=1, max_length=120)
    config: dict[str, Any] = Field(default_factory=dict)


class AIWorkflowGraphConnectionProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z][A-Za-z0-9_-]*$")
    target: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z][A-Za-z0-9_-]*$")
    source_handle: str = Field(min_length=1, max_length=120)
    target_handle: str = Field(min_length=1, max_length=120)


class AIWorkflowReadyProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: Literal["ready"]
    message: str = Field(default="", max_length=1200)
    name: str = Field(min_length=1, max_length=160)
    summary: str = Field(default="", max_length=1000)
    nodes: list[AIWorkflowGraphNodeProposal] = Field(min_length=1, max_length=100)
    connections: list[AIWorkflowGraphConnectionProposal] = Field(max_length=500)

    @model_validator(mode="after")
    def unique_node_keys(self) -> "AIWorkflowReadyProposal":
        keys = [node.key for node in self.nodes]
        if len(set(keys)) != len(keys):
            raise ValueError("Node keys must be unique.")
        return self


class AIWorkflowClarificationProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: Literal["needs_clarification"]
    message: str = Field(min_length=1, max_length=1200)
    questions: list[str] = Field(min_length=1, max_length=3)


class AIWorkflowUnsupportedStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    app: str = Field(min_length=1, max_length=120)
    operation: str = Field(min_length=1, max_length=160)
    reason: str = Field(min_length=1, max_length=300)


class AIWorkflowUnsupportedProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: Literal["unsupported"]
    message: str = Field(min_length=1, max_length=1200)
    unsupported_steps: list[AIWorkflowUnsupportedStep] = Field(min_length=1, max_length=10)


class AIWorkflowNodeSetupNotice(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_id: UUID
    status: Literal["needs_connection", "needs_setup"]
    message: str = Field(min_length=1, max_length=500)


class AIWorkflowPromptUsage(BaseModel):
    plan: str
    month_start: str
    monthly_limit: int = Field(ge=0, le=5000)
    prompts_used: int = Field(ge=0, le=5000)
    prompts_remaining: int = Field(ge=0, le=5000)


class AIWorkflowReadyResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: Literal["ready"]
    assistant_name: str
    message: str = Field(min_length=1, max_length=1200)
    name: str = Field(min_length=1, max_length=160)
    summary: str = Field(max_length=1000)
    definition: WorkflowDefinition
    node_setup_notices: list[AIWorkflowNodeSetupNotice] = Field(max_length=100)
    auto_saved: Literal[False]
    auto_executed: Literal[False]
    prompt_usage: AIWorkflowPromptUsage | None = None


class AIWorkflowClarificationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: Literal["needs_clarification"]
    assistant_name: str
    message: str = Field(min_length=1, max_length=1200)
    questions: list[str] = Field(min_length=1, max_length=3)
    prompt_usage: AIWorkflowPromptUsage | None = None
    auto_saved: Literal[False]
    auto_executed: Literal[False]


class AIWorkflowUnsupportedResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: Literal["unsupported"]
    assistant_name: str
    message: str = Field(min_length=1, max_length=1200)
    unsupported_steps: list[AIWorkflowUnsupportedStep] = Field(min_length=1, max_length=10)
    prompt_usage: AIWorkflowPromptUsage | None = None
    auto_saved: Literal[False]
    auto_executed: Literal[False]


AIWorkflowDraftResponse = Annotated[
    Union[AIWorkflowReadyResponse, AIWorkflowClarificationResponse, AIWorkflowUnsupportedResponse],
    Field(discriminator="state"),
]


class ProductCopilotRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt: str = Field(min_length=1, max_length=1500)
    ai_disclosure_accepted: bool


class WorkspaceCopilotRequest(ProductCopilotRequest):
    workspace_id: UUID


class ProductCopilotSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=160)


class ProductCopilotRoute(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(min_length=1, max_length=80)
    path: str = Field(min_length=1, max_length=200)
    label: str = Field(min_length=1, max_length=120)
    requires_auth: bool


class ProductCopilotSupportPrefill(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject: str = Field(min_length=1, max_length=160)
    message: str = Field(min_length=1, max_length=3000)


class ProductCopilotResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assistant_name: str
    answer: str = Field(min_length=1, max_length=1800)
    sources: list[ProductCopilotSource] = Field(max_length=3)
    suggested_route: ProductCopilotRoute | None = None
    support_prefill: ProductCopilotSupportPrefill | None = None
    knowledge_version: str = Field(min_length=1, max_length=40)


class SupportAIDraftReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: UUID
    status: Literal["approved", "rejected"]


class WorkflowCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: UUID
    name: str = Field(min_length=1, max_length=160)
    definition: WorkflowDefinition = Field(default_factory=WorkflowDefinition)

    @field_validator("name", mode="before")
    @classmethod
    def normalize_name(cls, value: Any) -> Any:
        if isinstance(value, str):
            normalized = value.strip()
            if not normalized:
                raise ValueError("Name must not be blank.")
            return normalized
        return value


class WorkflowPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=160)
    status: str | None = None

    @field_validator("name", mode="before")
    @classmethod
    def normalize_name(cls, value: Any) -> Any:
        if isinstance(value, str):
            normalized = value.strip()
            if not normalized:
                raise ValueError("Name must not be blank.")
            return normalized
        return value

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str | None) -> str | None:
        if value is not None and value not in {"active", "inactive"}:
            raise ValueError("Status must be active or inactive.")
        return value