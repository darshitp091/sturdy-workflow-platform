from uuid import UUID

from fastapi import HTTPException
from redis import Redis
from redis.exceptions import RedisError
from rq import Queue, Worker
from rq.exceptions import DuplicateJobError

from app.config import get_settings

QUEUE_NAME = "workflow-executions"
SENTRY_TRIAGE_QUEUE_NAME = "sentry-triage"


def get_execution_queue() -> Queue:
    settings = get_settings()
    if not settings.redis_url:
        raise HTTPException(status_code=503, detail="The execution queue is not configured.")

    try:
        connection = Redis.from_url(settings.redis_url, socket_connect_timeout=3, socket_timeout=3)
        connection.ping()
        workers = Worker.all(connection=connection)
        if not any(QUEUE_NAME in worker.queue_names() for worker in workers):
            raise HTTPException(status_code=503, detail="No execution worker is connected.")
    except (RedisError, ValueError) as error:
        raise HTTPException(status_code=503, detail="The execution queue is unavailable.") from error
    return Queue(QUEUE_NAME, connection=connection, default_timeout=settings.execution_timeout_seconds + 30)


def enqueue_execution(
    queue: Queue,
    execution_id: UUID,
    replay_node_id: UUID | None = None,
    replay_input: object = None,
) -> None:
    settings = get_settings()
    job_args: list[object] = [str(execution_id)]
    if replay_node_id is not None:
        job_args.extend([str(replay_node_id), replay_input])
    queue.enqueue(
        "app.execution_worker.run_execution",
        *job_args,
        job_id=str(execution_id),
        job_timeout=settings.execution_timeout_seconds + 20,
        result_ttl=3600,
        failure_ttl=86400,
    )


def get_sentry_triage_queue() -> Queue:
    settings = get_settings()
    if not settings.redis_url:
        raise HTTPException(status_code=503, detail="Sentry triage queue is not configured.")
    try:
        connection = Redis.from_url(settings.redis_url, socket_connect_timeout=3, socket_timeout=3)
        connection.ping()
        if not any(SENTRY_TRIAGE_QUEUE_NAME in worker.queue_names() for worker in Worker.all(connection=connection)):
            raise HTTPException(status_code=503, detail="No Sentry triage worker is connected.")
    except (RedisError, ValueError) as error:
        raise HTTPException(status_code=503, detail="Sentry triage queue is unavailable.") from error
    return Queue(SENTRY_TRIAGE_QUEUE_NAME, connection=connection, default_timeout=300)


def enqueue_sentry_triage(queue: Queue, project_id: str, event_id: str) -> None:
    try:
        queue.enqueue(
            "app.remediation_worker.process_sentry_event",
            project_id,
            event_id,
            job_id=f"sentry-{project_id}-{event_id}",
            job_timeout=300,
            result_ttl=3600,
            failure_ttl=86400,
        )
    except DuplicateJobError:
        return