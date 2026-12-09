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

    @property
    def supabase_configured(self) -> bool:
        return bool(self.supabase_url and self.supabase_anon_key)


def get_settings() -> Settings:
    url = os.getenv("SUPABASE_URL", "").rstrip("/")
    anon_key = os.getenv("SUPABASE_ANON_KEY", "")
    origins = os.getenv(
        "CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
    )
    try:
        timeout_seconds = int(os.getenv("EXECUTION_TIMEOUT_SECONDS", "60"))
    except ValueError:
        timeout_seconds = 60
    return Settings(
        supabase_url=url,
        supabase_anon_key=anon_key,
        supabase_service_role_key=os.getenv("SUPABASE_SERVICE_ROLE_KEY", ""),
        redis_url=os.getenv("REDIS_URL", ""),
        sandbox_image=os.getenv("EXECUTION_SANDBOX_IMAGE", "sturdy-runner:local"),
        execution_timeout_seconds=max(10, min(timeout_seconds, 300)),
        cors_origins=[origin.strip() for origin in origins.split(",") if origin.strip()],
    )