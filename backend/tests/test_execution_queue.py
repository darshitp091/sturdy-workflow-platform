from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app import execution_queue


class FakeConnection:
    def ping(self) -> bool:
        return True


class FakeWorker:
    def __init__(self, queues: list[str]) -> None:
        self.queues = queues

    def queue_names(self) -> list[str]:
        return self.queues


def configure_queue_dependencies(
    monkeypatch: pytest.MonkeyPatch,
    workers: list[FakeWorker],
) -> None:
    connection = FakeConnection()
    monkeypatch.setattr(
        execution_queue,
        "get_settings",
        lambda: SimpleNamespace(redis_url="rediss://redis.example/0", execution_timeout_seconds=60),
    )
    monkeypatch.setattr(execution_queue.Redis, "from_url", lambda *args, **kwargs: connection)
    monkeypatch.setattr(execution_queue.Worker, "all", lambda connection: workers)


def test_execution_queue_requires_a_worker_listening_to_execution_queue(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configure_queue_dependencies(monkeypatch, [FakeWorker([execution_queue.SENTRY_TRIAGE_QUEUE_NAME])])

    with pytest.raises(HTTPException) as error:
        execution_queue.get_execution_queue()

    assert error.value.status_code == 503
    assert error.value.detail == "No execution worker is connected."


def test_execution_queue_accepts_a_worker_listening_to_execution_queue(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configure_queue_dependencies(monkeypatch, [FakeWorker([execution_queue.QUEUE_NAME])])
    monkeypatch.setattr(
        execution_queue,
        "Queue",
        lambda name, **kwargs: (name, kwargs["connection"]),
    )

    queue = execution_queue.get_execution_queue()

    assert queue[0] == execution_queue.QUEUE_NAME