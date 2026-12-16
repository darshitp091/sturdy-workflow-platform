import asyncio
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

import app.router as router
from app.auth import AuthContext

USER_ID = UUID("d01d9d35-4c44-4c89-9d6f-587a90335b0a")
EXECUTION_ID = UUID("799bce22-6e16-46e7-9b43-0c2e891e9b08")
STEP_ID = UUID("ea3d501e-9770-4fc6-a986-139bc726252b")
DB_NODE_ID = UUID("e60420dd-9352-4901-af2d-a798dbf864f7")
NODE_KEY = UUID("f60420dd-9352-4901-af2d-a798dbf864f7")
VERSION_ID = UUID("d8d568c9-fffb-4b2f-87c1-8c4c6d281f7d")
REPLAY_ID = UUID("858b2d8e-1b0d-46eb-853f-a39b06a5de3f")


def member_context() -> AuthContext:
    return AuthContext(access_token="member-token", user={"id": str(USER_ID), "email": "member@example.com"})


def test_failed_supported_step_is_replayed_with_its_recorded_input(monkeypatch: pytest.MonkeyPatch) -> None:
    queued: list[tuple[object, ...]] = []
    supabase_calls: list[tuple[str, dict[str, object]]] = []
    queue = object()

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> object:
        supabase_calls.append((path, kwargs))
        if path == "rest/v1/executions":
            return [{"id": str(EXECUTION_ID), "status": "failed", "workflow_id": str(uuid4()), "workflow_version_id": str(VERSION_ID)}]
        if path == "rest/v1/execution_steps":
            return [{"id": str(STEP_ID), "node_id": str(DB_NODE_ID), "status": "failed", "input": {"record": 7}}]
        if path == "rest/v1/nodes":
            return [{"id": str(DB_NODE_ID), "node_key": str(NODE_KEY), "type": "action.set", "config": {"value": "done"}}]
        if path == "rest/v1/rpc/create_workflow_replay":
            return [{"id": str(REPLAY_ID)}]
        raise AssertionError(f"Unexpected Supabase request: {path}")

    async def fake_threadpool(function, *args, **kwargs):
        return function(*args, **kwargs)

    def fake_enqueue(*args: object) -> None:
        queued.append(args)

    monkeypatch.setattr(router, "get_settings", lambda: SimpleNamespace(redis_url="rediss://queue"))
    monkeypatch.setattr(router, "get_execution_queue", lambda: queue)
    monkeypatch.setattr(router, "run_in_threadpool", fake_threadpool)
    monkeypatch.setattr(router, "supabase_request", fake_supabase_request)
    monkeypatch.setattr(router, "enqueue_execution", fake_enqueue)

    result = asyncio.run(router.replay_execution_step(EXECUTION_ID, STEP_ID, member_context()))

    assert result == {"id": str(REPLAY_ID), "status": "queued", "replayed_execution_id": str(EXECUTION_ID), "replayed_step_id": str(STEP_ID)}
    assert queued == [(queue, REPLAY_ID, NODE_KEY, {"record": 7})]
    assert supabase_calls[-1][0] == "rest/v1/rpc/create_workflow_replay"


def test_replay_rejects_successful_runs_and_unsupported_steps(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    queue = object()

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> object:
        calls.append(path)
        if path == "rest/v1/executions":
            return [{"id": str(EXECUTION_ID), "status": "succeeded", "workflow_version_id": str(VERSION_ID)}]
        raise AssertionError(f"Unexpected request for a successful execution: {path}")

    async def fake_threadpool(function, *args, **kwargs):
        return function(*args, **kwargs)

    monkeypatch.setattr(router, "get_settings", lambda: SimpleNamespace(redis_url="rediss://queue"))
    monkeypatch.setattr(router, "get_execution_queue", lambda: queue)
    monkeypatch.setattr(router, "run_in_threadpool", fake_threadpool)
    monkeypatch.setattr(router, "supabase_request", fake_supabase_request)

    with pytest.raises(HTTPException) as successful_run:
        asyncio.run(router.replay_execution_step(EXECUTION_ID, STEP_ID, member_context()))
    assert successful_run.value.status_code == 409
    assert calls == ["rest/v1/executions"]