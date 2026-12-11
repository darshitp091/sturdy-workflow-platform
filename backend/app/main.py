from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.router import router
from app.telemetry import init_sentry

init_sentry("api")
app = FastAPI(title="Sturdy Workflow API", version="0.1.0")
settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "apikey"],
)
app.include_router(router)


@app.get("/health", tags=["operational"])
async def health_check() -> dict[str, str]:
    return {"status": "ok"}