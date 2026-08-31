"""结构感知分块（纯函数，零 IO）。

针对当前中文客服知识库的文档特征设计：
- Q&A 话术对优先级最高、绝不切碎（^Q： 起，至下一个 Q 或标题止）
- 标题识别两级启发式：ATX（#）与中文编号（1. / 2.1），
  编号行需通过「长度 ≤30 字、无句读标点、多级编号或非连续整数列表成员」校验，
  用于区分 aquan §3 下「1. 手机号一键注册…」这类有序列表
- 标题含 名词/术语/概念/释义 的 section：`- X：Y`（X≤15 字）逐条独立成 term 块
- 普通 section 超长时按空行边界切分并带 overlap
"""

import re
from dataclasses import dataclass

ATX_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
NUMBERED_RE = re.compile(r"^(\d{1,2}(?:\.\d{1,2})*)[.、\s]\s*(\S.*?)\s*$")
Q_RE = re.compile(r"^Q[：:]\s*(.+?)\s*$")
TERM_TITLE_RE = re.compile(r"名词|术语|概念|释义")
TERM_ITEM_RE = re.compile(r"^[-*•]\s*(.+?)\s*$")
# 标题中不允许的句读标点（允许逗号：兼容「2.2 快捷指令（关键词直达，最快）」）
SENTENCE_BREAK = set("。；！？→：:")

_MAX_TITLE_LEN = 30
_TERM_KEY_MAX = 15


@dataclass
class RawChunk:
    chunk_type: str  # section | qa | term | intro
    heading_path: str
    content: str


def _leading_int(number: str) -> int | None:
    """'2.1' → 2；'3' → 3。"""
    head = number.split(".")[0]
    return int(head) if head.isdigit() else None


def _mark_list_members(lines: list[str]) -> set[int]:
    """识别连续整数有序列表成员（针对单级编号行）。

    规则：行号 n 的前/后最近非空行若为编号行且整数部分等于 n-1 / n+1，
    则该行是列表成员（而非标题）。
    """
    numbered: dict[int, int] = {}  # 行号 -> 整数部分
    for i, line in enumerate(lines):
        m = NUMBERED_RE.match(line)
        if m and "." not in m.group(1):
            n = _leading_int(m.group(1))
            if n is not None:
                numbered[i] = n

    def nearest_numbered(i: int, direction: int) -> int | None:
        j = i + direction
        while 0 <= j < len(lines):
            if lines[j].strip():
                return numbered.get(j)
            j += direction
        return None

    members: set[int] = set()
    for i, n in numbered.items():
        prev_n = nearest_numbered(i, -1)
        next_n = nearest_numbered(i, +1)
        if (prev_n is not None and prev_n == n - 1) or (next_n is not None and next_n == n + 1):
            members.add(i)
    return members


def _is_numbered_heading(line: str, list_members: set[int], idx: int) -> tuple[int, str] | None:
    """中文编号行是否为标题；返回 (层级, 标题文字) 或 None。"""
    m = NUMBERED_RE.match(line)
    if not m:
        return None
    number, title = m.group(1), m.group(2)
    if not title or len(title) > _MAX_TITLE_LEN:
        return None
    if any(ch in SENTENCE_BREAK for ch in title):
        return None
    multi_level = "." in number
    if not multi_level and idx in list_members:
        return None  # 连续整数列表成员
    return (number.count(".") + 1, title)


def _split_oversize(body: str, max_chars: int, overlap: int) -> list[str]:
    """超长正文按空行边界打包；单个超长段落硬切并带 overlap。"""
    body = body.strip()
    if len(body) <= max_chars:
        return [body] if body else []
    step = max(max_chars - overlap, 1)
    pieces: list[str] = []
    cur = ""
    for para in re.split(r"\n\s*\n", body):
        if not para.strip():
            continue
        if len(para) > max_chars:
            if cur:
                pieces.append(cur)
                cur = ""
            start = 0
            while start < len(para):
                pieces.append(para[start : start + max_chars])
                start += step
            continue
        if cur and len(cur) + len(para) + 2 > max_chars:
            pieces.append(cur)
            cur = para
        else:
            cur = f"{cur}\n\n{para}" if cur else para
    if cur:
        pieces.append(cur)
    return pieces


def parse_markdown(
    text: str,
    *,
    doc_title: str = "",
    max_chars: int = 800,
    overlap: int = 100,
) -> list[RawChunk]:
    """解析 markdown 文本为结构化块序列。"""
    lines = text.splitlines()
    list_members = _mark_list_members(lines)

    # ---------- 1. 标题行识别 ----------
    headings: list[tuple[int, int, str]] = []  # (行号, 层级, 标题)
    for i, line in enumerate(lines):
        atx = ATX_RE.match(line)
        if atx:
            headings.append((i, len(atx.group(1)), atx.group(2)))
            continue
        h = _is_numbered_heading(line, list_members, i)
        if h:
            headings.append((i, h[0], h[1]))

    # ---------- 2. 切 section，维护标题层级栈 ----------
    chunks: list[RawChunk] = []
    boundaries = [(h[0], h[1], h[2]) for h in headings]

    def heading_path_of(stack: list[tuple[int, str]]) -> str:
        return " > ".join(t for _, t in stack)

    stack: list[tuple[int, str]] = []

    def emit_intro_or_section(body_lines: list[str], path: str, kind: str = "section") -> None:
        body = "\n".join(body_lines).strip()
        if not body:
            return
        for piece in _split_oversize(body, max_chars, overlap):
            chunks.append(RawChunk(chunk_type=kind, heading_path=path, content=piece))

    # 首个标题前的内容 → intro（挂 doc_title）；文档首行即标题时跳过，避免重复成块
    # （仅当首行之后还有内容时才跳过，防止单行文档被吞掉）
    first_h = boundaries[0][0] if boundaries else len(lines)
    intro_lines = lines[:first_h]
    if doc_title:
        for i, line in enumerate(intro_lines):
            if line.strip():
                rest_has_content = any(l.strip() for l in intro_lines[i + 1 :])
                # 标题行：其后有内容、或文档存在正式标题（boundaries）时可跳过；
                # 单行纯文本文档则保留为唯一 intro 块
                if line.strip() == doc_title and (rest_has_content or boundaries):
                    intro_lines = intro_lines[i + 1 :]
                break
    emit_intro_or_section(intro_lines, doc_title, kind="intro")

    for bi, (start, level, title) in enumerate(boundaries):
        end = boundaries[bi + 1][0] if bi + 1 < len(boundaries) else len(lines)
        while stack and stack[-1][0] >= level:
            stack.pop()
        stack.append((level, title))
        path = heading_path_of(stack)
        body_lines = [line for line in lines[start + 1 : end]]

        # ---------- 3. 术语 section：`- X：Y` 逐条成块 ----------
        if TERM_TITLE_RE.search(title):
            rest: list[str] = []
            for line in body_lines:
                m = TERM_ITEM_RE.match(line)
                if m:
                    item = m.group(1)
                    key = re.split(r"[：:]", item, maxsplit=1)[0]
                    if key and len(key) <= _TERM_KEY_MAX and ("：" in item or ":" in item):
                        chunks.append(RawChunk(chunk_type="term", heading_path=path, content=item))
                        continue
                rest.append(line)
            emit_intro_or_section(rest, path)
            continue

        # ---------- 4. Q&A 对：Q 行起至下一个 Q 行止，绝不切碎 ----------
        q_idx = [i for i, line in enumerate(body_lines) if Q_RE.match(line)]
        if q_idx:
            emit_intro_or_section(body_lines[: q_idx[0]], path)
            for k, qi in enumerate(q_idx):
                qend = q_idx[k + 1] if k + 1 < len(q_idx) else len(body_lines)
                block = "\n".join(body_lines[qi:qend]).strip()
                if block:
                    chunks.append(RawChunk(chunk_type="qa", heading_path=path, content=block))
            continue

        emit_intro_or_section(body_lines, path)

    return chunks


def doc_title_from_text(text: str, fallback: str = "") -> str:
    """文档标题：首个非空行（若非标题行）；否则回退 fallback（通常是文件名）。"""
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        if ATX_RE.match(s) or NUMBERED_RE.match(s):
            return s.lstrip("#").strip() or fallback
        return s
    return fallback
