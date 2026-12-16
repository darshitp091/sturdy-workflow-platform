import re
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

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
            if _has_secret_key(node.config):
                raise ValueError("Store credentials in an integration connection, not node configuration.")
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