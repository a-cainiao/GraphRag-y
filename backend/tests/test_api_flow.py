"""API 集成测试：文档/任务/对话 SSE/反馈/管理闭环（全部 Mock 模式）。"""

from conftest import sse_events, wait_job


def test_health(ingested):
    r = ingested.get("/api/health").json()
    assert r["status"] == "ok"
    assert r["llm_mock"] is True
    assert r["db"]["documents"] == 3
    assert r["graph_nodes"] >= 10
    assert r["vectors"] >= 30


def test_upload_duplicate_409(client):
    # 先上传一个内容
    content = "测试文档内容".encode("utf-8")
    r1 = client.post(
        "/api/documents", files={"file": ("a.md", content, "text/markdown")}
    )
    assert r1.status_code == 201
    job = wait_job(client, r1.json()["job_id"])
    assert job["status"] in ("success", "partial")

    # 相同内容再传 → 409
    r2 = client.post("/api/documents", files={"file": ("b.md", content, "text/markdown")})
    assert r2.status_code == 409


def test_scan_skips_existing(ingested):
    r = ingested.post("/api/documents/scan").json()
    assert r["created"] == 0
    assert r["skipped"] == 3


def test_reingest_idempotent(ingested):
    h1 = ingested.get("/api/health").json()
    for doc in ingested.get("/api/documents").json():
        r = ingested.post(f"/api/documents/{doc['id']}/reingest").json()
        job = wait_job(ingested, r["job_id"])
        assert job["status"] == "success"
    h2 = ingested.get("/api/health").json()
    assert h1["graph_nodes"] == h2["graph_nodes"]
    assert h1["vectors"] == h2["vectors"]


def test_chat_sse_event_sequence(ingested):
    events = sse_events(ingested, {"message": "华董汇是什么"})
    names = [e for e, _ in events]
    assert names[0] == "meta"
    assert names[-1] == "done"
    assert "delta" in names and "references" in names

    meta = dict(events)["meta"]
    assert meta["conversation_id"] > 0
    assert any(e["name"] == "华董汇" for e in meta["matched_entities"])
    assert meta["low_confidence"] is False

    refs = dict(events)["references"]["items"]
    assert refs, "应有引用来源"
    assert any(r["document_title"] == "华董汇介绍与答疑话术" for r in refs)


def test_chat_low_confidence(ingested):
    events = sse_events(ingested, {"message": "明天天气怎么样适合穿什么"})
    meta = dict(events)["meta"]
    assert meta["low_confidence"] is True
    refs = dict(events)["references"]["items"]
    assert refs == []
    deltas = "".join(d["content"] for name, d in events if name == "delta")
    assert "暂时没有" in deltas


def test_chat_multiround_same_conversation(ingested):
    e1 = sse_events(ingested, {"message": "漫游是什么"})
    conv_id = dict(e1)["meta"]["conversation_id"]
    e2 = sse_events(ingested, {"message": "它有什么玩法？", "conversation_id": conv_id})
    assert dict(e2)["meta"]["conversation_id"] == conv_id
    detail = ingested.get(f"/api/conversations/{conv_id}").json()
    assert len(detail["messages"]) == 4  # 两轮问答


def test_feedback_weight_loop(ingested):
    events = sse_events(ingested, {"message": "漫游是什么功能"})
    meta = dict(events)["meta"]
    message_id = meta["message_id"]

    r = ingested.post("/api/feedback", json={"message_id": message_id, "rating": -1, "reason": "no_answer"}).json()
    assert r["chunk_weights_updated"], "点踩应更新命中 chunk 权重"
    for change in r["chunk_weights_updated"]:
        assert change["new"] <= 1.0
        assert change["new"] < (change["old"] or 1.0)

    # 重复点踩 = 替换，不叠加
    r2 = ingested.post("/api/feedback", json={"message_id": message_id, "rating": -1}).json()
    changes2 = r2["chunk_weights_updated"]
    for c1, c2 in zip(r["chunk_weights_updated"], changes2):
        assert abs(c1["new"] - c2["new"]) < 1e-6

    # 管理台审查 dismissed → 回滚
    fb = ingested.get("/api/admin/feedback?status=pending").json()
    assert fb["total"] == 1
    reviewed = ingested.patch(
        f"/api/admin/feedback/{fb['items'][0]['id']}", json={"action": "dismissed"}
    ).json()
    assert reviewed["status"] == "dismissed"

    # recompute 幂等
    a = ingested.post("/api/admin/feedback/recompute").json()
    b = ingested.post("/api/admin/feedback/recompute").json()
    assert b["changed"] == 0

    # 缺口分析包含该差评
    gaps = ingested.get("/api/stats/gaps").json()["items"]
    assert any(g["type"] == "negative" and "漫游" in g["question"] for g in gaps)


def test_manual_doc_closed_loop(ingested):
    """补录知识 → 摄取 → 复问命中补录文档。"""
    before = ingested.get("/api/health").json()["db"]["documents"]
    r = ingested.post(
        "/api/admin/documents",
        json={"question": "怎么修改绑定的手机号？", "answer": "在设置-账号安全中点击更换手机号，按提示验证即可。"},
    ).json()
    job = wait_job(ingested, r["job_id"])
    assert job["status"] == "success"

    after = ingested.get("/api/health").json()["db"]["documents"]
    assert after == before + 1

    # 向量检索能命中补录内容
    from app.storage import runtime

    hits = runtime.get_vector().count
    assert hits > 0

    events = sse_events(ingested, {"message": "怎么修改绑定的手机号"})
    refs = dict(events)["references"]["items"]
    assert refs, "补录后应能命中"
    assert any("人工补录" in r["document_title"] for r in refs)


def test_graph_endpoints(ingested):
    g = ingested.get("/api/graph?q=华董汇").json()
    assert g["nodes"] and g["edges"]
    assert any(n["name"] == "华董汇" for n in g["nodes"])

    entities = ingested.get("/api/graph/entities?search=华董汇").json()
    assert entities["total"] >= 1
    eid = entities["items"][0]["id"]
    detail = ingested.get(f"/api/graph/entities/{eid}").json()
    assert detail["chunks"], "实体应关联知识 chunk"
    assert detail["neighbors"]


def test_delete_document_cleans_orphans(ingested):
    docs = ingested.get("/api/documents").json()
    target = next(d for d in docs if d["source_type"] == "scan")
    r = ingested.delete(f"/api/documents/{target['id']}").json()
    assert r["deleted"] == target["id"]
    h = ingested.get("/api/health").json()
    assert h["db"]["documents"] == 2


def test_stats_overview(ingested):
    r = ingested.get("/api/stats/overview").json()
    assert r["documents"] == 3
    assert r["entities"] > 0
    assert r["feedback"]["up"] == 0 and r["feedback"]["down"] == 0
    assert r["top_entities"][0]["name"]  # 分身/华董汇 等高频实体
