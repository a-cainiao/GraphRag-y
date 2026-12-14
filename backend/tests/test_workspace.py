"""Access control, cross-request consistency, and retrieval safeguards."""
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.db.base import session_factory
from app.db.models import Chunk, Message
from app.llm.client import get_llm
from app.main import create_app
from app.services.chat import stream_chat
from conftest import sse_events


def test_production_session_boundary(app_env, monkeypatch):
    with pytest.raises(ValidationError):
        Settings(app_debug=False, admin_password="")
    monkeypatch.setenv("ADMIN_PASSWORD", "独立测试")
    monkeypatch.setenv("APP_DEBUG", "false")
    get_settings.cache_clear()
    with TestClient(create_app()) as api:
        for path in ["documents", "jobs", "stats/overview", "graph", "admin/settings", "admin/conversations"]:
            r = api.get("/api/" + path)
            assert r.status_code == 401
            assert len(r.headers["x-request-id"]) == 32
        assert api.delete("/api/documents/1").status_code == 401
        assert api.post("/api/documents/scan").status_code == 401
        assert api.post("/api/admin/login", json={"password": "no"}).status_code == 401
        login = api.post("/api/admin/login", json={"password": "独立测试"})
        assert login.status_code == 200 and "HttpOnly" in login.headers["set-cookie"]
        assert api.get("/api/documents").status_code == 200
        assert api.post("/api/documents/scan", headers={"origin": "https://unrelated.invalid"}).status_code == 403
        token = api.cookies["ame_admin"]
        api.post("/api/admin/logout")
        api.cookies.set("ame_admin", token)
        assert not api.get("/api/admin/session").json()["authenticated"]


def test_isolated_visitor_sse_and_history(ingested):
    api = ingested
    events = dict(sse_events(api, {"message": "华董汇是什么"}))
    cid, mid = events["meta"]["conversation_id"], events["meta"]["message_id"]
    path = f"/api/conversations/{cid}"
    assert api.patch(path, json={"title": "资料"}).status_code == 200
    assert api.get("/api/conversations?q=资料").json()[0]["id"] == cid
    assert api.post("/api/feedback", json={"message_id": mid, "rating": 1}).status_code == 200
    history = api.get(path).json()["messages"][-1]
    assert history["content"] == events["done"]["content"] and history["feedback_rating"] == 1
    assert history["references"] == events["references"]["items"]
    assert "retrieval_context" not in history
    refs = history["references"]
    assert api.delete("/api/documents/" + str(refs[0]["document_id"])).is_success
    assert api.get(path).json()["messages"][-1]["references"] == refs
    api.cookies.clear()
    assert api.get("/api/conversations").json() == []
    assert api.get(path).status_code == api.delete(path).status_code == 404
    assert api.patch(path, json={"title": "新标题"}).status_code == 404
    assert api.post("/api/chat/stream", json={"conversation_id": cid, "message": "继续"}).status_code == 404
    assert api.post("/api/feedback", json={"message_id": mid, "rating": -1}).status_code == 404
    trace = api.get(f"/api/admin/conversations/{cid}").json()["messages"][-1]["retrieval_context"]
    assert trace["chunks"] == refs and "generation" in trace["timings_ms"]


def test_settings_are_validated_and_persisted(app_env):
    with TestClient(create_app()) as api:
        path = "/api/admin/settings"
        assert "llm_api_key" not in api.get(path).json()
        assert api.patch(path, json={"llm_api_key": "ignored"}).status_code == 422
        assert api.patch(path, json={"graph_hops": 3}).status_code == 422
        assert api.patch(path, json={"context_max_chunks": 2, "enable_bm25": False}).is_success
        assert api.post(path + "/test").json()["ok"]
    get_settings.cache_clear()
    with TestClient(create_app()) as restarted:
        options = restarted.get(path).json()
        assert options["context_max_chunks"] == 2 and not options["enable_bm25"]


def test_feedback_changes_do_not_double_count(ingested):
    events = dict(sse_events(ingested, {"message": "华董汇是什么"}))
    mid = events["meta"]["message_id"]
    cid = events["meta"]["conversation_id"]
    chunk_id = events["references"]["items"][0]["chunk_id"]
    data = {"message_id": mid, "rating": -1}
    first = ingested.post("/api/feedback", json=data).json()
    other = dict(sse_events(ingested, {"message": "华董汇是什么"}))
    ingested.post("/api/feedback", json={"message_id": other["meta"]["message_id"], "rating": -1})
    ingested.patch(f"/api/admin/feedback/{first['id']}", json={"action": "dismissed"})
    with session_factory()() as db:
        before = db.get(Chunk, chunk_id).neg_count
    ingested.post("/api/feedback", json={**data, "rating": 1})
    with session_factory()() as db:
        assert db.get(Chunk, chunk_id).neg_count == before
    ingested.delete(f"/api/conversations/{cid}")
    with session_factory()() as db:
        assert db.get(Chunk, chunk_id).pos_count == 0


@pytest.mark.asyncio
async def test_stream_cancel(ingested):
    sm = session_factory()
    stream = stream_chat(sm, conversation_id=None, message="如何在华董汇发布资源？", owner="test")
    meta = await anext(stream)
    delta = await anext(stream)
    await stream.aclose()
    with sm() as db:
        row = db.get(Message, meta["data"]["message_id"])
        assert row.status == "cancelled" and row.content == delta["data"]["content"]


def test_failed_generation_does_not_expose_exception(ingested, monkeypatch):
    async def broken(*args):
        yield "部分回答"
        raise ValueError("private diagnostic")

    monkeypatch.setattr(get_llm(), "chat_stream", broken)
    events = dict(sse_events(ingested, {"message": "华董汇是什么"}))
    assert "private" not in events["error"]["message"]
    cid = events["meta"]["conversation_id"]
    history = ingested.get(f"/api/conversations/{cid}").json()["messages"][-1]
    assert history["status"] == "failed" and history["content"] == "部分回答"


def test_retrieval_when_embedding_unavailable(ingested, monkeypatch):
    async def unavailable(*args):
        raise ValueError("model offline")

    monkeypatch.setattr(get_llm(), "embed", unavailable)
    events = dict(sse_events(ingested, {"message": "怎么查看匹配资源？"}))
    refs = events["references"]["items"]
    assert "匹配资源" in refs[0]["heading_path"] and refs[0]["bm25"] > 0
    assert refs[0]["cosine"] is None
