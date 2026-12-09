from uuid import UUID

from fastapi import HTTPException
from redis import Redis
from redis.exceptions import RedisError
from rq import Queue, Worker

from app.config import get_settings

QUEUE_NAME = "workflow-executions"


def get_execution_queue() -> Queue:
    settings = get_settings()
    if not settings.redis_url:
        raise HTTPException(status_code=503, detail="The execution queue is not configured.")

    try:
        connection = Redis.from_url(settings.redis_url, socket_connect_timeout=3, socket_timeout=3)
        connection.ping()
        if not Worker.all(connection=connection):
            raise HTTPException(status_code=503, detail="No execution worker is connected.")
    except (RedisError, ValueError) as error:
        raise HTTPException(status_code=503, detail="The execution queue is unavailable.") from error
    return Queue(QUEUE_NAME, connection=connection, default_timeout=settings.execution_timeout_seconds + 30)


def enqueue_execution(queue: Queue, execution_id: UUID) -> None:
    settings = get_settings()
    queue.enqueue(
        "app.execution_worker.run_execution",
        str(execution_id),
        job_id=str(execution_id),
        job_timeout=settings.execution_timeout_seconds + 20,
        result_ttl=3600,
        failure_ttl=86400,
    )