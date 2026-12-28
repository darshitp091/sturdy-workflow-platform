import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)


@dataclass(frozen=True)
class Settings:
    supabase_url: str
    supabase_anon_key: str
    supabase_service_role_key: str
    redis_url: str
    sandbox_image: str
    execution_timeout_seconds: int
    cors_origins: list[str]
    nango_api_key: str
    nango_api_url: str
    execution_egress_enabled: bool
    execution_docker_network: str
    egress_proxy_signing_key: str
    paddle_api_key: str
    paddle_webhook_secret: str
    paddle_api_url: str
    paddle_environment: str
    paddle_standard_price_id: str
    paddle_pro_price_id: str
    paddle_standard_trial_price_id: str
    paddle_pro_trial_price_id: str
    paddle_standard_annual_price_id: str
    paddle_pro_annual_price_id: str
    paddle_standard_annual_trial_price_id: str
    paddle_pro_annual_trial_price_id: str
    paddle_live_checkout_enabled: bool
    paddle_standard_execution_limit: int | None
    paddle_pro_execution_limit: int | None
    resend_api_key: str
    resend_from: str
    support_inbox_email: str
    support_reply_to: str
    public_app_url: str
    support_ai_enabled: bool
    support_ai_api_key: str
    support_ai_api_url: str
    support_ai_api_format: str
    support_ai_model: str
    ai_credential_encryption_key: str
    http_request_allowed_hosts: list[str]
    sentry_dsn: str
    sentry_environment: str
    sentry_release: str
    sentry_webhook_enabled: bool
    sentry_webhook_secret: str
    sentry_allowed_project_ids: list[str]
    ai_remediation_enabled: bool
    github_app_id: str
    github_app_private_key: str
    github_app_installation_id: str
    github_repository: str
    github_staging_branch: str

    @property
    def supabase_configured(self) -> bool:
        return bool(self.supabase_url and self.supabase_anon_key)


def supabase_admin_headers(service_role_key: str) -> dict[str, str]:
    headers = {"apikey": service_role_key}
    if not service_role_key.startswith("sb_secret_"):
        headers["Authorization"] = f"Bearer {service_role_key}"
    return headers


def _positive_int_setting(name: str) -> int | None:
    try:
        value = int(os.getenv(name, "").strip())
    except ValueError:
        return None
    return value if 0 < value <= 2_147_483_647 else None


def _execution_limit_setting(name: str, default: int) -> int | None:
    if name not in os.environ:
        return default
    return _positive_int_setting(name)


def get_settings() -> Settings:
    url = os.getenv("SUPABASE_URL", "").rstrip("/")
    anon_key = os.getenv("SUPABASE_PUBLISHABLE_KEY", "") or os.getenv("SUPABASE_ANON_KEY", "")
    service_role_key = os.getenv("SUPABASE_SECRET_KEY", "") or os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
    origins = os.getenv(
        "CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
    )
    sentry_projects = os.getenv("SENTRY_ALLOWED_PROJECT_IDS", "")
    http_allowed_hosts = os.getenv("HTTP_REQUEST_ALLOWED_HOSTS", "")
    try:
        timeout_seconds = int(os.getenv("EXECUTION_TIMEOUT_SECONDS", "60"))
    except ValueError:
        timeout_seconds = 60
    return Settings(
        supabase_url=url,
        supabase_anon_key=anon_key,
        supabase_service_role_key=service_role_key,
        redis_url=os.getenv("REDIS_URL", ""),
        sandbox_image=os.getenv("EXECUTION_SANDBOX_IMAGE", "sturdy-runner:local"),
        execution_timeout_seconds=max(10, min(timeout_seconds, 300)),
        cors_origins=[origin.strip() for origin in origins.split(",") if origin.strip()],
        nango_api_key=os.getenv("NANGO_API_KEY", ""),
        nango_api_url=os.getenv("NANGO_API_URL", "https://api.nango.dev").rstrip("/"),
        execution_egress_enabled=os.getenv("EXECUTION_EGRESS_ENABLED", "false").strip().lower() in {"1", "true", "yes"},
        execution_docker_network=os.getenv("EXECUTION_DOCKER_NETWORK", "sturdy-jobs").strip(),
        egress_proxy_signing_key=os.getenv("EGRESS_PROXY_SIGNING_KEY", ""),
        paddle_api_key=os.getenv("PADDLE_API_KEY", ""),
        paddle_webhook_secret=os.getenv("PADDLE_WEBHOOK_SECRET", ""),
        paddle_api_url=os.getenv("PADDLE_API_URL", "https://sandbox-api.paddle.com").rstrip("/"),
        paddle_environment=os.getenv("PADDLE_ENVIRONMENT", "sandbox").strip().lower(),
        paddle_standard_price_id=os.getenv("PADDLE_STANDARD_PRICE_ID", ""),
        paddle_pro_price_id=os.getenv("PADDLE_PRO_PRICE_ID", ""),
        paddle_standard_trial_price_id=os.getenv("PADDLE_STANDARD_TRIAL_PRICE_ID", ""),
        paddle_pro_trial_price_id=os.getenv("PADDLE_PRO_TRIAL_PRICE_ID", ""),
        paddle_standard_annual_price_id=os.getenv("PADDLE_STANDARD_ANNUAL_PRICE_ID", ""),
        paddle_pro_annual_price_id=os.getenv("PADDLE_PRO_ANNUAL_PRICE_ID", ""),
        paddle_standard_annual_trial_price_id=os.getenv("PADDLE_STANDARD_ANNUAL_TRIAL_PRICE_ID", ""),
        paddle_pro_annual_trial_price_id=os.getenv("PADDLE_PRO_ANNUAL_TRIAL_PRICE_ID", ""),
        paddle_live_checkout_enabled=os.getenv("PADDLE_LIVE_CHECKOUT_ENABLED", "false").strip().lower() in {"1", "true", "yes"},
        paddle_standard_execution_limit=_execution_limit_setting("PADDLE_STANDARD_EXECUTION_LIMIT", 10_000),
        paddle_pro_execution_limit=_execution_limit_setting("PADDLE_PRO_EXECUTION_LIMIT", 100_000),
        resend_api_key=os.getenv("RESEND_API_KEY", ""),
        resend_from=os.getenv("RESEND_FROM", ""),
        support_inbox_email=os.getenv("SUPPORT_INBOX_EMAIL", ""),
        support_reply_to=os.getenv("SUPPORT_REPLY_TO", ""),
        public_app_url=os.getenv("PUBLIC_APP_URL", "https://www.usesturdy.online").rstrip("/"),
        support_ai_enabled=os.getenv("SUPPORT_AI_ENABLED", "false").strip().lower() in {"1", "true", "yes"},
        support_ai_api_key=os.getenv("SUPPORT_AI_API_KEY", ""),
        support_ai_api_url=os.getenv("SUPPORT_AI_API_URL", "https://bansos.gratis/v1").rstrip("/"),
        support_ai_api_format=os.getenv("SUPPORT_AI_API_FORMAT", "chat_completions").strip().lower(),
        support_ai_model=os.getenv("SUPPORT_AI_MODEL", "gpt-6.2-sol").strip() or "gpt-6.2-sol",
        ai_credential_encryption_key=os.getenv("AI_CREDENTIAL_ENCRYPTION_KEY", "").strip(),
        http_request_allowed_hosts=[host.strip().lower().rstrip(".") for host in http_allowed_hosts.split(",") if host.strip()],
        sentry_dsn=os.getenv("SENTRY_DSN", ""),
        sentry_environment=os.getenv("SENTRY_ENVIRONMENT", "development"),
        sentry_release=os.getenv("SENTRY_RELEASE", ""),
        sentry_webhook_enabled=os.getenv("SENTRY_WEBHOOK_ENABLED", "false").strip().lower() in {"1", "true", "yes"},
        sentry_webhook_secret=os.getenv("SENTRY_WEBHOOK_SECRET", ""),
        sentry_allowed_project_ids=[project.strip() for project in sentry_projects.split(",") if project.strip()],
        ai_remediation_enabled=os.getenv("AI_REMEDIATION_ENABLED", "false").strip().lower() in {"1", "true", "yes"},
        github_app_id=os.getenv("GITHUB_APP_ID", ""),
        github_app_private_key=os.getenv("GITHUB_APP_PRIVATE_KEY", ""),
        github_app_installation_id=os.getenv("GITHUB_APP_INSTALLATION_ID", ""),
        github_repository=os.getenv("GITHUB_REPOSITORY", ""),
        github_staging_branch=os.getenv("GITHUB_STAGING_BRANCH", "staging").strip(),
    )