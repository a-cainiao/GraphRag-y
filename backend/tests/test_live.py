"""接真实 LLM 的端到端测试：pytest -m live（默认跳过）。

前置：.env 配置好 LLM_BASE_URL / LLM_API_KEY / LLM_*_MODEL，且 LLM_MOCK=false。
"""

import pytest

from conftest import sse_events, wait_job

pytestmark = pytest.mark.live

PRESET_QUESTIONS = [
    ("Ame 是什么？", None),
    ("华董汇怎么发帖？", "华董汇"),
    ("分身会不会乱发消息？", None),
    ("测试人格是什么？", None),
    ("什么是漫游社交？", "漫游"),
]


@pytest.fixture()
def live_client(app_env, monkeypatch):
    monkeypatch.setenv("LLM_MOCK", "false")
    from app.core.config import get_settings
    from app.llm.client import reset_llm

    get_settings.cache_clear()
    reset_llm()
    settings = get_settings()
    if not settings.llm_api_key or settings.llm_api_key == "sk-xxx":
        pytest.skip("未配置真实 LLM_API_KEY")

    from fastapi.testclient import TestClient

    from app.main import create_app

    app = create_app()
    with TestClient(app) as c:
        r = c.post("/api/documents/scan").json()
        for jid in r["job_ids"]:
            wait_job(c, jid)
        yield c


def test_live_ingestion_quality(live_client):
    """真实抽取：实体数/关系数应显著高于 Mock，且跨文档归并。"""
    h = live_client.get("/api/health").json()
    assert h["db"]["entities"] >= 15, "真实抽取实体数量不足"
    assert h["db"]["relations"] >= 5, "真实抽取关系数量不足"
    assert h["graph_nodes"] == h["db"]["entities"]


@pytest.mark.parametrize("question,expect_doc", PRESET_QUESTIONS)
def test_live_qa_with_references(live_client, question, expect_doc):
    """预置问题均应给出带引用的回答。"""
    events = sse_events(live_client, {"message": question})
    names = [e for e, _ in events]
    assert names[0] == "meta" and names[-1] == "done", names

    meta = dict(events)["meta"]
    assert meta["low_confidence"] is False, f"「{question}」不应低置信"

    refs = dict(events)["references"]["items"]
    assert refs, f"「{question}」应有引用"

    deltas = "".join(d["content"] for name, d in events if name == "delta")
    assert len(deltas) > 20, "回答过短"
    if expect_doc:
        assert any(expect_doc in r["document_title"] or expect_doc in r["heading_path"] for r in refs), [
            r["document_title"] for r in refs
        ]


def test_live_rewrite(live_client):
    """多轮改写：追问应被改写为独立问题。"""
    e1 = sse_events(live_client, {"message": "华董汇是什么"})
    conv = dict(e1)["meta"]["conversation_id"]
    e2 = sse_events(live_client, {"message": "那怎么在里面发帖？", "conversation_id": conv})
    rewritten = dict(e2)["meta"]["rewritten_query"]
    assert "华董汇" in rewritten, f"改写未补全指代：{rewritten}"
