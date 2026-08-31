"""宽松 JSON 解析 + 抽取净化校验 + Mock 客户端。"""

import asyncio

from app.llm.client import MockLLMClient, parse_json_loose
from app.services.extractor import validate_extraction


def test_parse_json_plain():
    assert parse_json_loose('{"a": 1}') == {"a": 1}


def test_parse_json_fenced():
    assert parse_json_loose('```json\n{"a": 1}\n```') == {"a": 1}


def test_parse_json_trailing_comma():
    assert parse_json_loose('{"entities": [{"x": 1},],}') == {"entities": [{"x": 1}]}


def test_parse_json_with_prose():
    assert parse_json_loose('结果是：{"ok": true} 完毕') == {"ok": True}


def test_parse_json_garbage_raises():
    import pytest

    with pytest.raises(Exception):
        parse_json_loose("完全不是 JSON")


def test_parse_json_empty_raises():
    import pytest

    with pytest.raises(Exception):
        parse_json_loose("")


# ---------- 抽取净化 ----------

def test_validate_drops_unknown_type_and_dangling_relations():
    raw = {
        "entities": [
            {"name": "华董汇", "type": "Community", "description": "d", "aliases": ["华董汇圈子"]},
            {"name": "神秘物", "type": "Unknown", "description": "", "aliases": []},
            {"name": "", "type": "Product", "description": "", "aliases": []},
        ],
        "relations": [
            {"source": "华董汇", "target": "不存在的东西", "type": "属于平台", "description": ""},
            {"source": "华董汇", "target": "华董汇", "type": "自环", "description": ""},
        ],
    }
    result = validate_extraction(raw)
    assert len(result.entities) == 1
    assert result.entities[0].name == "华董汇"
    assert result.entities[0].aliases == ["华董汇圈子"]
    assert result.relations == []  # 悬空 + 自环全部丢弃


def test_validate_merges_duplicate_entities():
    raw = {
        "entities": [
            {"name": "分身", "type": "Feature", "description": "短", "aliases": ["AI分身"]},
            {"name": "分身", "type": "Feature", "description": "这是一个更长的描述", "aliases": ["虚拟形象"]},
        ],
        "relations": [],
    }
    result = validate_extraction(raw)
    assert len(result.entities) == 1
    assert result.entities[0].description == "这是一个更长的描述"
    assert set(result.entities[0].aliases) == {"AI分身", "虚拟形象"}


# ---------- Mock 客户端 ----------

def test_mock_extract_and_embed():
    llm = MockLLMClient()
    raw = asyncio.run(
        llm.chat_json("你是客服知识图谱抽取引擎…", "【文本】华董汇是Ame平台上的高端资源对接社区")
    )
    names = [e["name"] for e in raw["entities"]]
    assert "华董汇" in names and "Ame" in names

    a, b, c = asyncio.run(llm.embed(["华董汇是什么", "Q：华董汇是什么？A：资源岛", "待办提醒"]))
    sim_rel = float(a @ b)
    sim_irr = float(a @ c)
    assert sim_rel > sim_irr, "Mock 向量应保证相关文本相似度更高"


def test_mock_deterministic():
    llm = MockLLMClient()
    v1 = asyncio.run(llm.embed(["确定性测试"]))[0]
    v2 = asyncio.run(llm.embed(["确定性测试"]))[0]
    assert (v1 == v2).all()
