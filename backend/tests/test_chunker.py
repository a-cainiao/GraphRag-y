"""分块器：对三份真实文档的锚点断言 + 通用行为。"""

from pathlib import Path

from app.services.chunker import RawChunk, doc_title_from_text, parse_markdown

DOCS = Path(__file__).resolve().parents[2] / "docs"


def _parse(filename: str) -> tuple[str, list[RawChunk]]:
    text = (DOCS / filename).read_text(encoding="utf-8")
    title = doc_title_from_text(text, filename)
    return title, parse_markdown(text, doc_title=title)


def test_real_docs_qa_anchors():
    """锚点：三份文档的 Q&A 对数量 11 / 14 / 8。"""
    for filename, expected in [
        ("aquan.md", 11),
        ("avatar_capabilities.md", 14),
        ("huadong_board.md", 8),
    ]:
        _, chunks = _parse(filename)
        qa = [c for c in chunks if c.chunk_type == "qa"]
        assert len(qa) == expected, f"{filename}: 期望 {expected} 个 QA 块，实际 {len(qa)}"
        for c in qa:
            assert c.content.startswith("Q"), "QA 块必须以 Q 行开头"
            assert "A：" in c.content or "A:" in c.content, "QA 块必须包含答案"


def test_qa_blocks_never_split():
    """QA 对完整保留（问题与答案在同一块内）。"""
    _, chunks = _parse("huadong_board.md")
    qa = [c for c in chunks if c.chunk_type == "qa"]
    first = qa[0]
    assert "Q：华董汇" in first.content and "A：" in first.content


def test_heading_path_hierarchy():
    """标题层级路径：多级编号标题进入 heading_path。"""
    _, chunks = _parse("aquan.md")
    paths = [c.heading_path for c in chunks]
    assert any("核心功能" in p and "AI 专属分身" in p for p in paths), paths
    # 有序列表（新手快速上手流程下的 1. 2. 3.）不应被误判为标题
    assert not any("手机号一键注册" in p for p in paths), paths


def test_term_chunks():
    """术语表条目独立成块。"""
    _, chunks = _parse("aquan.md")
    terms = [c for c in chunks if c.chunk_type == "term"]
    assert len(terms) == 4
    assert any(c.content.startswith("分身：") for c in terms)
    assert any("A2A社交" in c.content for c in terms)


def test_no_duplicate_title_chunk():
    """文档首行标题不应重复成 intro 块。"""
    for filename in ("aquan.md", "avatar_capabilities.md", "huadong_board.md"):
        title, chunks = _parse(filename)
        intros = [c for c in chunks if c.chunk_type == "intro"]
        assert all(c.content.strip() != title for c in intros)


def test_oversize_split_with_overlap():
    body = "\n\n".join(f"段落{i}：" + "内容" * 60 for i in range(10))
    chunks = parse_markdown("# 标题\n\n" + body, doc_title="t", max_chars=300, overlap=50)
    assert len(chunks) > 1
    for c in chunks:
        assert len(c.content) <= 300 or "\n\n" not in c.content


def test_doc_title_fallback():
    assert doc_title_from_text("\n\n", "file.md") == "file.md"
    assert doc_title_from_text("# 主标题\n正文", "file.md") == "主标题"
