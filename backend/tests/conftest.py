"""测试夹具：临时数据目录 + 独立 SQLite + Mock LLM。

每个用例拿到一个全新的 app（独立数据库与内存态），互不影响。
"""

import sys
import time
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

DOCS_DIR = BACKEND_DIR.parent / "docs"


def _reset_caches() -> None:
    from app.core.config import get_settings
    from app.llm.client import reset_llm

    get_settings.cache_clear()
    reset_llm()


@pytest.fixture()
def app_env(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_DEBUG", "true")
    monkeypatch.setenv("ADMIN_PASSWORD", "")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'data' / 'test.db').as_posix()}")
    monkeypatch.setenv("LLM_MOCK", "true")
    monkeypatch.setenv("AUTO_SEED", "false")
    monkeypatch.setenv("SEED_DOCS_DIR", str(DOCS_DIR))
    monkeypatch.setenv("CORS_ORIGINS", "*")
    _reset_caches()
    yield
    _reset_caches()


@pytest.fixture()
def client(app_env):
    from fastapi.testclient import TestClient

    from app.main import create_app

    app = create_app()
    with TestClient(app) as c:
        yield c


def wait_job(client, job_id: int, timeout_s: float = 30.0) -> dict:
    """轮询摄取任务直至结束。"""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] not in ("pending", "running"):
            return job
        time.sleep(0.05)
    raise TimeoutError(f"任务 {job_id} 超时")


@pytest.fixture()
def ingested(client):
    """已摄取 docs/ 全部真实文档的客户端。"""
    r = client.post("/api/documents/scan").json()
    for jid in r["job_ids"]:
        job = wait_job(client, jid)
        assert job["status"] == "success", job["error"]
    return client


def sse_events(client, payload: dict) -> list[tuple[str, dict]]:
    """发起一次 SSE 对话并收集 (event, data) 序列。"""
    events: list[tuple[str, dict]] = []
    with client.stream("POST", "/api/chat/stream", json=payload) as resp:
        assert resp.status_code == 200
        current = None
        for line in resp.iter_lines():
            if line.startswith("event:"):
                current = line.split(":", 1)[1].strip()
            elif line.startswith("data:") and current:
                import json

                events.append((current, json.loads(line.split(":", 1)[1].strip())))
    return events
